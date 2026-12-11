"""Change notifications and connected presence for the single-process Space."""
import asyncio
import json
import time
from threading import Lock


_lock = Lock()
_listeners = {}
_online = {}


def publish(*topics):
    with _lock:
        subscribers = list(_listeners.values())
    for loop, wake, pending, allowed in subscribers:
        changes = allowed.intersection(topics)
        if changes:
            try:
                loop.call_soon_threadsafe(_enqueue, wake, pending, changes)
            except RuntimeError:  # Server event loop has already stopped.
                pass


def _enqueue(wake, pending, changes):
    pending.update(changes)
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
    listener = object()
    with _lock:
        _listeners[listener] = (asyncio.get_running_loop(), wake, pending, set(topics))
    _presence(identity, 1, metadata)
    try:
        yield 'retry: 4000\nevent: ready\ndata: {}\n\n'
        while True:
            try:
                await asyncio.wait_for(wake.wait(), timeout=20)
            except asyncio.TimeoutError:
                yield ': keepalive\n\n'
                continue
            await asyncio.sleep(.75)
            payload = sorted(aliases.get(topic, topic) for topic in pending)
            pending.clear()
            wake.clear()
            yield 'data: ' + json.dumps(payload) + '\n\n'
    finally:
        with _lock:
            _listeners.pop(listener, None)
        _presence(identity, -1, None)
