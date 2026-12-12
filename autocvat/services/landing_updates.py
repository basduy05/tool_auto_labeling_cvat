"""Change notifications and connected presence for the single-process Space."""
import asyncio
import hashlib
import json
import time
from threading import Lock


_lock = Lock()
_listeners = {}
_online = {}


def publish(*topics):
    with _lock:
        subscribers = list(_listeners.values())
    for loop, wake, pending, allowed, _ in subscribers:
        changes = allowed.intersection(topics)
        if changes:
            try:
                loop.call_soon_threadsafe(_enqueue, wake, pending, changes)
            except RuntimeError:  # Server event loop has already stopped.
                pass


def _enqueue(wake, pending, changes):
    pending.update(changes)
    wake.set()


def compute_topic(session):
    return "compute:" + hashlib.sha256(session.encode()).hexdigest()


def session_topic(session):
    return "session:" + hashlib.sha256(session.encode()).hexdigest()


def publish_compute(topics, progress):
    _publish_event(topics, "compute", progress["run"], progress)


def publish_login(session, notice):
    _publish_event({session_topic(session)}, "login_notice", notice["id"], notice)


def _publish_event(topics, event, event_id, data):
    with _lock:
        subscribers = list(_listeners.values())
    for loop, wake, _, allowed, events in subscribers:
        if not allowed.isdisjoint(topics):
            try:
                loop.call_soon_threadsafe(_enqueue_event, wake, events, event, event_id, data)
            except RuntimeError:
                pass


def _enqueue_event(wake, events, event, event_id, data):
    events[event, event_id] = data
    wake.set()


def online(kind, records, now):
    with _lock:
        active = [(uid, since, meta) for (group, uid), (_, since, meta) in _online.items() if group == kind]
    result = dict(records) if isinstance(records, dict) else {}
    for uid, since, meta in active:
        result[uid] = {"last": now, "ts": now, "since": since, **meta}
    return result


def _presence(identity, delta, metadata):
    if identity is None:
        return
    with _lock:
        count, since, previous = _online.get(identity, (0, time.time(), {}))
        if count + delta > 0:
            _online[identity] = (count + delta, since, metadata or previous)
        else:
            _online.pop(identity, None)
    if count == 0 or count + delta == 0:
        publish("landing_presence" if identity[0] == "landing" else "presence")


async def stream(topics, identity=None, aliases=None, metadata=None):
    aliases = aliases or {}
    wake = asyncio.Event()
    pending = set()
    events = {}
    listener = object()
    loop = asyncio.get_running_loop()
    deliver_changes_at = None
    with _lock:
        _listeners[listener] = (loop, wake, pending, set(topics), events)
    _presence(identity, 1, metadata)
    try:
        yield 'retry: 4000\nevent: ready\ndata: {}\n\n'
        while True:
            timeout = 20 if deliver_changes_at is None else deliver_changes_at - loop.time()
            try:
                if timeout > 0:
                    await asyncio.wait_for(wake.wait(), timeout=timeout)
            except asyncio.TimeoutError:
                if not pending and not events:
                    yield ': keepalive\n\n'
            wake.clear()
            buffered = list(events.items())
            events.clear()
            for (event_name, _), data in buffered:
                yield 'event: ' + event_name + '\ndata: ' + json.dumps(data) + '\n\n'
            if any(aliases.get(topic) == "session_revoked" for topic in pending):
                yield 'data: ["session_revoked"]\n\n'
                return
            if pending and deliver_changes_at is None:
                deliver_changes_at = loop.time() + .75
            if deliver_changes_at is not None and loop.time() >= deliver_changes_at:
                payload = sorted(aliases.get(topic, topic) for topic in pending)
                pending.clear()
                deliver_changes_at = None
                yield 'data: ' + json.dumps(payload) + '\n\n'
    finally:
        with _lock:
            _listeners.pop(listener, None)
        _presence(identity, -1, None)
