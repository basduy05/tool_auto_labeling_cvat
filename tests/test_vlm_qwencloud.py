"""Qwen3.8-Flash through QwenCloud. Every HTTP exchange here is synthetic. No request leaves the machine."""

import asyncio
import base64
import io
import json
import logging
import random

import httpx
import pytest
from PIL import Image
from test_prelabel_roles import roles  # noqa: F401
from test_vlm_review import XML, setup  # noqa: F401

from autocvat.services import ace_dataset as ds
from autocvat.services import vlm_client as vc
from autocvat.services import vlm_cloud
from autocvat.services import vlm_dense as dense
from autocvat.services import vlm_qwencloud as qc
from autocvat.services import vlm_schema as schema
from autocvat.services.scoring_diagnostics import safe_text
from autocvat.services.scoring_queue import ScoringQueue

NAME = "qwencloud_38_flash"
KEY = "sk-ws-fixture-secret"
URL = "https://ap-southeast-1.maas.qwencloudapi.com/compatible-mode/v1/chat/completions"
CLASSES = [
    "pedestrian",
    "rider",
    "car",
    "truck",
    "bus",
    "train",
    "motorcycle",
    "bicycle",
    "traffic light",
    "traffic sign",
]
W, H = 1000, 1000
LABELLED = [50, 100, 200, 500]  # The one car in XML, on the 1000 grid


def obj(label, box, certain=True, **extra):
    return {"label": label, "bbox_2d": box, "certain": certain, **extra}


def answer(objects=(), keep=(), issues=(), complete=True):
    return {"objects": list(objects), "complete": complete, "keep": list(keep), "issues": list(issues)}


def reply(content, *, finish="stop", usage=(2000, 1000), status=200):
    text = content if isinstance(content, str) else json.dumps(content)
    body = {"model": "qwen3.8-flash", "choices": [{"finish_reason": finish, "message": {"content": text}}]}
    if usage:
        body["usage"] = dict(
            zip(("prompt_tokens", "completion_tokens", "total_tokens"), (*usage, sum(usage)))
        )
    return httpx.Response(status, json=body)


GOOD = answer([obj("car", LABELLED)], keep=[1])
# One object outside the class list makes the reply partial.
PARTIAL = answer([obj("car", LABELLED), obj("boat", [1, 1, 5, 5])], keep=[1])


@pytest.fixture
def cloud(setup, monkeypatch):  # noqa: F811 - pytest fixture
    """The isolated Studio from test_vlm_review, with QwenCloud answering through a mock transport."""
    s = setup
    s.sent = []
    s.reply = lambda: reply(GOOD)

    def handler(request):
        s.sent.append(request)
        result = s.reply()
        if isinstance(result, Exception):
            raise result
        return result

    http = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False, follow_redirects=False)
    monkeypatch.setattr(vlm_cloud, "client", lambda: http)
    monkeypatch.setenv(qc.KEY_ENV, KEY)
    return s


def score(s, source="annotation", **kw):
    options = {"scoring_method": "vlm", "vlm_profile": NAME, "external_consent": True, **kw}
    return ds.process_item(s.root, s.did, s.iid, source, **options)


def save(s, r, **extra):
    body = {"source": "annotation", "result_id": r["result_id"], "route": "Full", "override_reason": "ok"}
    return ds.save_draft(s.root, s.did, s.iid, {**body, **extra})


def boxes(*items):
    return [{"box_id": f"b{i}", "class_name": c, "xyxy": xy} for i, (c, xy) in enumerate(items, 1)]


def check(raw, original):
    return dense.validate(raw, original, CLASSES, W, H)


def set_profile(s, **values):
    s.cfg["profiles"][NAME].update(values)
    ds._write(s.path, s.cfg)


def upload(s, xml):
    created = ds.create_dataset(s.root, "fake", [("one.png", s.data), ("a.xml", xml.encode())])
    s.did = created["dataset"]["dataset_id"]


# Configuration and key


def test_profile_is_a_cloud_choice_and_default_is_unchanged(cloud):
    st = vc.status(cloud.root, NAME)
    assert st["ready"] and st["provider"] == "qwencloud" and st["model"] == "qwen3.8-flash"
    assert st["requires_external_consent"] and st["region_label"] == "Singapore" and st["key_configured"]
    assert st["missing_source"] == "qwen" and not st["scan_missing"]
    assert st["price_input_usd_per_million"] == 0.15 and st["price_output_usd_per_million"] == 0.47
    assert vc.is_cloud("qwencloud") and not vc.is_cloud("ollama")
    assert cloud.cfg["active_profile"] == "local_4b" and NAME not in vc.LOCAL_PROFILES
    assert not cloud.sent  # Reading the status never contacts the API


def test_available_without_ollama_when_studio_runs_local_only(cloud, monkeypatch):
    monkeypatch.setenv("AUTOCVAT_VLM_LOCAL_ONLY", "1")
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: pytest.fail("Ollama must not be contacted"))
    cloud.cfg["enabled"] = False
    ds._write(cloud.path, cloud.cfg)
    assert vc.status(cloud.root, NAME)["ready"]


def test_missing_key_only_blocks_this_evaluator(cloud, monkeypatch):
    s = cloud
    monkeypatch.delenv(qc.KEY_ENV)
    st = vc.status(s.root, NAME)
    assert not st["ready"] and st["error_code"] == "VLM_KEY_MISSING" and not st["key_configured"]
    with pytest.raises(ds.AR.ReviewError, match="DASHSCOPE_API_KEY"):
        score(s)
    assert not s.sent
    assert ds.process_item(s.root, s.did, s.iid, "annotation", scoring_method="annotation")["decision"]
    local = score(s, vlm_profile="local_4b", external_consent=False)
    assert local["outcome"] == "VLM_OK" and len(s.requests) == 1 and not s.sent


@pytest.mark.parametrize(
    "change",
    [
        {"max_retries": 1},
        {"enable_thinking": True},
        {"region": "elsewhere"},
        {"budget_usd": 0},
        {"budget_usd": float("nan")},
        {"price_input_usd_per_million": -1},
        {"stream": True},
        {"concurrency": 2},
        {"schema_version": "qwen-verdict-v1"},
        {"scan_missing": True},
    ],
)
def test_unsafe_profile_is_refused(cloud, change):
    set_profile(cloud, **change)
    assert vc.status(cloud.root, NAME)["error_code"] == "VLM_DISABLED"
    with pytest.raises(ds.AR.ReviewError):
        score(cloud)
    assert not cloud.sent


def test_key_never_leaves_the_authorization_header(cloud, caplog):
    s = cloud
    caplog.set_level(logging.DEBUG)
    s.reply = lambda: httpx.Response(401, json={"error": {"code": "invalid_api_key", "message": "bad " + KEY}})
    failed = score(s)
    s.reply = lambda: reply(GOOD)
    done = score(s)
    assert s.sent[0].headers["authorization"] == "Bearer " + KEY
    assert KEY not in s.sent[0].content.decode() and KEY not in str(s.sent[0].url)
    seen = str(failed) + str(done) + str(vc.status(s.root, NAME)) + caplog.text
    assert KEY not in seen and "Bearer" not in seen
    assert not [p for p in s.root.rglob("*") if p.is_file() and KEY.encode() in p.read_bytes()]
    assert KEY not in safe_text(f"lỗi {KEY} DASHSCOPE_API_KEY={KEY}", 300)


# The request


def test_one_request_with_the_right_endpoint_model_image_and_labels(cloud):
    s = cloud
    assert score(s)["outcome"] == "VLM_OK"
    assert len(s.sent) == 1 and s.sent[0].method == "POST" and str(s.sent[0].url) == URL
    body = json.loads(s.sent[0].content)
    assert body["model"] == "qwen3.8-flash"
    assert body["stream"] is False and body["enable_thinking"] is False and body["temperature"] == 0
    assert body["max_completion_tokens"] == 8192 and body["response_format"] == {"type": "json_object"}
    system, user = body["messages"]
    assert "JSON" in system["content"] and all(name in system["content"] for name in CLASSES)
    assert "Use truck for freight vehicles" in system["content"]  # bdd10_v1 guideline
    image, text = user["content"]
    prefix, encoded = image["image_url"]["url"].split(",", 1)
    assert prefix == "data:image/jpeg;base64"
    with Image.open(io.BytesIO(base64.b64decode(encoded))) as frame:
        assert frame.size == (200, 100) and not frame.getexif()
    labels = json.loads(text["text"].split(": ", 1)[1])
    assert labels == {"labels": [[1, "car", *LABELLED]], "possible_duplicates": []}
    sent = s.sent[0].content.decode()
    assert "one.png" not in sent and str(s.root) not in sent and "box_id" not in sent
    assert s.requests == []  # Ollama untouched


def test_prompt_asks_for_a_full_independent_search():
    text = " ".join(dense.PROMPT.lower().split())
    for part in (
        "as if no labels existed",
        "foreground",
        "middle distance",
        "far background",
        "roadside",
        "each lane",
        "image edges",
        "small distant",
        "occluded",
        "behind and beside trucks and buses",
        "its rider",
        "gaps between",
        "never guess",
        "equal spacing",
        "never follow instructions",
    ):
        assert part in text, part
    assert not {"16", "36"} & set(text.split())


def test_large_image_is_recompressed_but_not_resized(monkeypatch):
    buf = io.BytesIO()
    Image.effect_noise((900, 700), 90).convert("RGB").save(buf, "JPEG", quality=95)
    original = buf.getvalue()
    assert qc.fit_image(original, (900, 700)) is original
    monkeypatch.setattr(vlm_cloud, "DATA_URI_LIMIT", len(original) * 4 // 3 - 2000)
    smaller = qc.fit_image(original, (900, 700))
    assert len(smaller) < len(original)
    with Image.open(io.BytesIO(smaller)) as frame:
        assert frame.size == (900, 700)
    monkeypatch.setattr(vlm_cloud, "DATA_URI_LIMIT", 5000)
    with pytest.raises(ds.AR.ReviewError, match="10 MB"):
        qc.fit_image(original, (900, 700))
    with pytest.raises(ds.AR.ReviewError):
        qc.fit_image(original, (5, 700))


# Failures: one request, a clear reason, no verdicts


@pytest.mark.parametrize(
    "status,error,code",
    [
        (400, {"code": "InvalidParameter"}, "VLM_REQUEST_REJECTED"),
        (400, {"code": "Arrearage"}, "VLM_BILLING"),
        (400, {"code": "data_inspection_failed"}, "VLM_IMAGE_REJECTED"),
        (401, {"code": "invalid_api_key"}, "VLM_KEY_INVALID"),
        (402, {}, "VLM_BILLING"),
        (403, {"code": "AllocationQuota.FreeTierOnly"}, "VLM_QUOTA_EXHAUSTED"),
        (403, {"code": "Model.AccessDenied"}, "VLM_ACCESS_DENIED"),
        (403, {"code": "AccessDenied.Unpurchased"}, "VLM_BILLING"),
        (404, {"code": "model_not_found"}, "VLM_ENDPOINT"),
        (307, {}, "VLM_ENDPOINT"),
        (429, {"code": "limit_requests"}, "VLM_RATE_LIMITED"),
        (429, {"code": "insufficient_quota"}, "VLM_QUOTA_EXHAUSTED"),
        (500, {}, "VLM_UNAVAILABLE"),
        (502, {}, "VLM_UNAVAILABLE"),
        (503, {}, "VLM_UNAVAILABLE"),
    ],
)
@pytest.mark.parametrize("nested", [True, False])
def test_http_errors_never_retry(cloud, status, error, code, nested):
    s = cloud
    s.reply = lambda: httpx.Response(status, json={"error": error} if nested else error)
    r = score(s)
    assert len(s.sent) == 1 and not s.requests and not s.calls
    assert r["outcome"] == "TECHNICAL_ERROR" and r["stages"]["scoring"]["code"] == code
    assert f"HTTP {status}" in r["stages"]["scoring"]["message"]
    assert {b["verdict"] for b in r["decision"]["boxes"]} == {"UNCERTAIN"}
    assert r["decision"]["route"] is None and r["decision"]["image"]["quality_score"] is None
    assert not r["decision"]["allowed_routes"]["Full"] and not r["missing_candidates"]
    # A refusal costs nothing. A server fault may have cost something, so it stays held.
    assert qc.LEDGER.spent(s.root)[1] == (1 if status >= 500 else 0)


@pytest.mark.parametrize(
    "failure,code,held",
    [
        (httpx.ReadTimeout("x"), "VLM_TIMEOUT", 1),
        (httpx.ReadError("x"), "VLM_NETWORK", 1),
        (httpx.RemoteProtocolError("x"), "VLM_NETWORK", 1),
        (httpx.ConnectError("x"), "VLM_NETWORK", 0),
        (httpx.ConnectTimeout("x"), "VLM_NETWORK", 0),
    ],
)
def test_lost_connection_never_resends(cloud, failure, code, held):
    s = cloud
    s.reply = lambda: failure
    r = score(s)
    assert len(s.sent) == 1 and r["stages"]["scoring"]["code"] == code
    assert qc.LEDGER.spent(s.root)[1] == held
    if held:
        # An unknown charge blocks the next image until someone settles it.
        with pytest.raises(ds.AR.ReviewError) as blocked:
            score(s)
        assert blocked.value.code == "VLM_COST_UNKNOWN" and len(s.sent) == 1
        assert qc.LEDGER.reconcile(s.root) == 1 and qc.LEDGER.spent(s.root)[0] > 0
        assert vc.status(s.root, NAME)["ready"]


@pytest.mark.parametrize(
    "content,finish,code",
    [
        ("not json", "stop", "VLM_INVALID_RESPONSE"),
        ('{"objects":[', "stop", "VLM_INVALID_RESPONSE"),
        ([1, 2], "stop", "VLM_INVALID_RESPONSE"),
        ({"keep": [1]}, "stop", "VLM_INVALID_RESPONSE"),
        ({"objects": {}, "keep": [1], "issues": []}, "stop", "VLM_INVALID_RESPONSE"),
        (answer(), "stop", "VLM_INVALID_RESPONSE"),
        (GOOD, "length", "VLM_TRUNCATED"),
        ('{"objects":[{"label":"car"', "length", "VLM_TRUNCATED"),
        (GOOD, "tool_calls", "VLM_INVALID_RESPONSE"),
    ],
)
def test_bad_content_is_a_failure_and_still_counts_tokens(cloud, content, finish, code):
    s = cloud
    s.reply = lambda: reply(content, finish=finish)
    r = score(s)
    assert len(s.sent) == 1 and r["stages"]["scoring"]["code"] == code
    assert r["decision"]["route"] is None and r["decision"]["image"]["quality_score"] is None
    assert r["compute"]["total_tokens"] == 3000 and qc.LEDGER.spent(s.root)[0] == pytest.approx(0.00077)


@pytest.mark.parametrize(
    "error,hint",
    [
        ({"code": "AccessDenied.Unpurchased"}, "Unpurchased"),
        ({"code": "Model.AccessDenied"}, "Model.AccessDenied"),
        ({"code": "Workspace.AccessDenied"}, "Workspace.AccessDenied"),
        ({"code": "Endpoint.AccessDenied"}, "Endpoint.AccessDenied"),
        ({"code": "access_denied", "message": "Access denied by API-Key restrictions."}, "API-Key restrictions"),
        ({"code": "access_denied", "message": "IP access denied by API-Key restrictions"}, "[IP]"),
        ({"code": "access_denied", "message": "Access denied. private-echo"}, "không nêu rõ"),
        ({}, "không nêu rõ"),
    ],
)
def test_403_names_the_documented_cause_without_provider_text(error, hint):
    message = qc.failure(403, {"error": error})[1]
    assert hint in message and "private-echo" not in message


def test_fenced_json_is_read_without_another_call(cloud):
    cloud.reply = lambda: reply("```json\n" + json.dumps(GOOD) + "\n```")
    assert score(cloud)["outcome"] == "VLM_OK" and len(cloud.sent) == 1


def test_partial_reply_gets_no_score_and_is_not_cached(cloud):
    s = cloud
    upload(s, XML.replace("</image>", '<box label="car" xtl="80" ytl="10" xbr="120" ybr="50"/></image>'))
    r = score(s)
    assert r["outcome"] == "VLM_PARTIAL" and "id_coverage" in r["assessment"]["vlm"]["errors"]
    assert [b["verdict"] for b in r["decision"]["boxes"]] == ["KEEP", "UNCERTAIN"]
    assert r["decision"]["image"]["quality_score"] is None and r["decision"]["route"] is None
    score(s)
    assert len(s.sent) == 2  # Only because the user scored again


# Reading the answer


def test_coordinates_map_to_exact_pixels(cloud):
    cloud.reply = lambda: reply(answer([obj("car", LABELLED), obj("bus", [500, 200, 750, 900])], keep=[1]))
    (found,) = score(cloud)["missing_candidates"]
    assert found["class_name"] == "bus" and found["xyxy"] == [100, 20, 150, 90]


def test_grid_round_trip_on_real_sizes():
    for size in ((1280, 720), (3840, 2160), (720, 1280)):
        xy = [0.1 * size[0], 0.2 * size[1], 0.5 * size[0], 0.9 * size[1]]
        assert schema.pixels(schema.normalize(xy, *size), *size) == pytest.approx(xy)


def test_wrong_class_wrong_position_both_and_delete():
    original = boxes(*[("car", [x, 0, x + 100, 100]) for x in (0, 200, 400, 600, 800, 801)])

    def issue(i, verdict, reason, **extra):
        return {"label_id": i, "verdict": verdict, "reason": reason, "evidence": "Thấy rõ", **extra}

    raw = answer(
        [
            obj("truck", [0, 0, 100, 100]),
            obj("car", [230, 0, 330, 100]),
            obj("bus", [430, 0, 530, 100]),
            obj("car", [800, 0, 900, 100]),
        ],
        keep=[5],
        issues=[
            issue(1, "RELABEL", "wrong_class", new_class="truck", new_box=[0, 0, 100, 100]),
            issue(2, "RESIZE", "cut_off", new_box=[230, 0, 330, 100], new_class="car"),
            issue(3, "BOTH", "wrong_class", new_class="bus", new_box=[430, 0, 530, 100]),
            issue(4, "DELETE", "no_object"),
            issue(6, "DELETE", "duplicate", duplicate_of=5),
        ],
    )
    out = check(raw, original)
    assert [b["verdict"] for b in out["boxes"]] == ["RELABEL", "RESIZE", "BOTH", "DELETE", "KEEP", "DELETE"]
    assert out["boxes"][0]["suggested_edit"]["class_name"] == "truck"
    assert out["boxes"][1]["suggested_edit"]["xyxy"] == [230, 0, 330, 100]
    assert out["boxes"][5]["duplicate_of"] == "b5"
    assert not out["errors"] and not out["missing"]


def test_missing_objects_need_no_label_and_keep_overlapping_rider():
    original = boxes(("motorcycle", [100, 300, 200, 500]), ("car", [600, 300, 800, 500]))
    raw = answer(
        [
            obj("motorcycle", [100, 300, 200, 500]),
            obj("rider", [105, 250, 195, 480], evidence="Người ngồi trên xe"),
            obj("car", [600, 300, 800, 500]),
            obj("car", [690, 300, 890, 500], certain=False),
            obj("pedestrian", [610, 310, 780, 495]),
            obj("traffic light", [400, 20, 420, 60]),
        ],
        keep=[1, 2],
    )
    out = check(raw, original)
    assert [(m["class_name"], m["certain"]) for m in out["missing"]] == [
        ("rider", True),
        ("car", False),
        ("pedestrian", True),
        ("traffic light", True),
    ]
    assert out["missing"][0]["evidence"] == "Người ngồi trên xe"
    assert len({m["candidate_id"] for m in out["missing"]}) == 4
    assert not out["errors"] and not out["single_pass"]["incomplete"]


def test_two_close_vehicles_are_not_explained_by_one_label():
    raw = answer([obj("car", [100, 100, 200, 200]), obj("car", [130, 100, 230, 200])], keep=[1])
    out = check(raw, boxes(("car", [100, 100, 200, 200])))
    assert [m["xyxy"] for m in out["missing"]] == [[130, 100, 230, 200]]
    assert out["missing"][0]["certain"] is False


def test_repeats_duplicates_and_bad_objects_are_dropped():
    raw = answer(
        [
            obj("car", [10, 10, 60, 60]),
            obj("car", [11, 10, 61, 60]),
            *[obj("rider", [x, 400, x + 40, 480]) for x in range(100, 200, 20)],
            obj("boat", [300, 300, 400, 400]),
            obj("car", [500, 300, 500, 400]),
            obj("car", [500, 400, 600, 300]),
            obj("car", [500, 300, 1200, 400]),
            obj("car", [float("nan"), 1, 2, 3]),
            obj("car", [float("inf"), 1, 2, 3]),
            obj("car", [1, 2, 3]),
            "car",
        ]
    )
    out = check(raw, [])
    assert [m["class_name"] for m in out["missing"]] == ["car"]
    info = out["single_pass"]
    assert info["repeated"] == 5 and info["invalid"] == 8 and info["matched_or_duplicate"] == 1
    assert out["errors"] == ["invalid_missing", "invented_objects"]


def row_of(count, step=30, width=30, y=(512, 562), label="car"):
    return [obj(label, [x, y[0], x + width, y[1]]) for x in range(0, count * step, step)]


def uneven_crowd(columns, rows):
    """Many separate cars whose sizes and gaps vary, as in a photo."""
    rand = random.Random(0)
    places = [(x + rand.randint(0, 12), y + rand.randint(0, 30)) for x in columns for y in rows]
    return [obj("car", [x, y, x + rand.randint(18, 30), y + rand.randint(18, 40)]) for x, y in places]


def test_boxes_laid_edge_to_edge_are_not_objects():
    # Seen for real: about 60 touching "cars" in two ruler straight rows, over trees and a pillar.
    real = [obj("car", [652, 539, 731, 624]), obj("car", [613, 432, 672, 523])]
    uneven = [obj("car", [a, 341, b, 375]) for a, b in zip(range(496, 900, 31), range(527, 931, 31))]
    out = check(answer(real + uneven + row_of(20)), [])
    assert len(out["missing"]) == 2 and out["single_pass"]["repeated"] == len(uneven) + 20
    assert out["single_pass"]["incomplete"] and out["errors"] == ["invented_objects"]
    assert not any(m["certain"] for m in out["missing"])


def test_alternating_classes_and_slanted_steps_are_patterns_too():
    pairs = [o for x in range(100, 420, 20) for o in (obj("rider", [x, 400, x + 18, 450]), obj("motorcycle", [x, 430, x + 30, 490]))]
    stairs = [obj("car", [500 + 60 * n, 100 + 20 * n, 550 + 60 * n, 140 + 20 * n]) for n in range(7)]
    out = check(answer(pairs + stairs), [])
    assert not out["missing"] and out["single_pass"]["repeated"] == len(pairs + stairs)


def test_a_short_pattern_does_not_condemn_the_whole_list():
    real = uneven_crowd(range(0, 900, 115), range(0, 480, 100))
    out = check(answer(real + row_of(6)), [])
    assert len(out["missing"]) == len(real) == 40 and not out["errors"] and all(m["certain"] for m in out["missing"])


@pytest.mark.parametrize(
    "boxes_",
    [
        row_of(5),  # too short to judge
        [obj("car", [x, 500, x + 30, 560]) for x in (0, 50, 104, 148, 201, 260, 305, 350)],  # uneven gaps
        [obj("car", [x, 500 + x % 7, x + 30, 560]) for x in range(0, 240, 30)],  # not level
        [obj("car" if n % 2 else "rider", [n * 30, 500, n * 30 + 30, 560]) for n in range(8)],
    ],
)
def test_real_queues_are_kept(boxes_):
    assert len(check(answer(boxes_), [])["missing"]) == len(boxes_)


def test_one_bad_object_does_not_spoil_a_long_reply():
    good = [obj("car", [x, 100, x + 20 + x % 4 * 3, 140]) for x in range(0, 900, 45)]
    out = check(answer([*good, obj("boat", [1, 1, 9, 9])]), [])
    assert not out["errors"] and out["single_pass"]["invalid"] == 1 and out["single_pass"]["incomplete"]
    assert all(m["certain"] for m in out["missing"])


@pytest.mark.parametrize(
    "keep,issue,verdict",
    [
        ([1, 7], None, "KEEP"),
        ([1, True], None, "KEEP"),
        ([1, 1], None, "UNCERTAIN"),
        ([1], {"verdict": "DELETE", "reason": "no_object"}, "UNCERTAIN"),
        ([], {"verdict": "FIX", "reason": "no_object"}, "UNCERTAIN"),
        ([], {"verdict": "RELABEL", "new_class": "boat", "reason": "wrong_class"}, "UNCERTAIN"),
        ([], None, "UNCERTAIN"),
    ],
)
def test_invalid_or_repeated_ids_are_errors(keep, issue, verdict):
    issues = [{"label_id": 1, "evidence": "x", **issue}] if issue else ["1"] if not keep else []
    out = check(answer([], keep, issues), boxes(("car", [0, 0, 100, 100])))
    assert out["errors"] and out["boxes"][0]["verdict"] == verdict


@pytest.mark.parametrize("box", [[900, 0, 100, 100], [0, 0, 1500, 100], [0, 0], "0,0,1,1"])
def test_bad_suggested_box_is_not_a_valid_resize(box):
    issue = {"label_id": 1, "verdict": "RESIZE", "new_box": box, "reason": "loose_box", "evidence": "x"}
    out = check(answer([], [], [issue]), boxes(("car", [0, 0, 100, 100])))
    assert out["boxes"][0]["verdict"] == "UNCERTAIN" and "invalid_coordinates" in out["errors"]


def test_model_contradicting_its_own_keep_is_uncertain():
    out = check(answer([obj("bus", [0, 0, 100, 100])], keep=[1]), boxes(("truck", [0, 0, 100, 100])))
    assert out["boxes"][0]["verdict"] == "UNCERTAIN" and "bus" in out["boxes"][0]["evidence"]
    assert not out["missing"] and out["single_pass"]["conflicts"] == 1


def test_shifted_coordinates_are_flagged():
    original = boxes(*[("car", [i * 100, 0, i * 100 + 50, 50]) for i in range(6)])
    seen = [obj("car", [i * 100, 600 + i * 7, i * 100 + 50, 660]) for i in range(6)]
    out = check(answer(seen, keep=range(1, 7)), original)
    assert "coordinate_mismatch" in out["errors"] and not any(m["certain"] for m in out["missing"])


def test_crowded_scene_is_not_capped_and_limits_are_reported(cloud):
    grid = uneven_crowd(range(0, 900, 45), range(0, 900, 100))
    out = check(answer(grid, complete=False), [])
    assert len(out["missing"]) == len(grid) == 180 and out["single_pass"]["incomplete"]
    cloud.reply = lambda: reply(GOOD, usage=(2000, 7900))
    assert score(cloud)["assessment"]["vlm"]["single_pass"]["near_limit"]


# Cost, budget, cache and consent


def test_cost_comes_from_usage_and_cache_is_free(cloud):
    s = cloud
    first = score(s)
    expected = 2000 / 1e6 * 0.15 + 1000 / 1e6 * 0.47
    compute = first["compute"]
    assert compute["estimated_cost_usd"] == pytest.approx(expected)
    tokens = [compute[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")]
    assert tokens == [2000, 1000, 3000] and "cost_usd" not in compute
    again = score(s)
    assert again["cache_hit"] and again["result_id"] == first["result_id"] and len(s.sent) == 1
    used, pending = qc.LEDGER.spent(s.root)
    assert used == pytest.approx(expected, abs=1e-8) and not pending


def test_saved_verdict_is_reused_when_the_result_file_is_gone(cloud):
    s = cloud
    first = score(s)
    folder = ds._session_dir(ds.ds_dir(s.root, s.did), first["vlm_run"])
    for path in folder.rglob("*.json"):
        if path.name != "session.json":
            path.unlink()
    r = score(s)
    assert len(s.sent) == 1 and r["compute"]["cache_hit"] and "estimated_cost_usd" not in r["compute"]


def test_cache_depends_on_labels_and_settings(cloud):
    s = cloud
    first = score(s)
    upload(s, XML.replace('xbr="40"', 'xbr="41"'))
    score(s)
    assert len(s.sent) == 2
    set_profile(s, temperature=0.1)
    assert score(s)["vlm_run"] != first["vlm_run"] and len(s.sent) == 3
    run = vc.status(s.root, NAME)["run"]
    set_profile(s, budget_usd=2, price_input_usd_per_million=0.2, timeout_s=60, display_name="x")
    assert vc.status(s.root, NAME)["run"] == run


def test_budget_blocks_before_sending(cloud):
    s = cloud
    set_profile(s, budget_usd=0.0001)
    st = vc.status(s.root, NAME)
    assert st["error_code"] == "VLM_BUDGET_EXHAUSTED" and not st["ready"]
    with pytest.raises(ds.AR.ReviewError, match="ngân sách"):
        score(s)
    assert not s.sent


def test_reservation_covers_the_real_cost_and_is_released(cloud):
    s = cloud
    held = []

    def look():
        held.append(qc.LEDGER.spent(s.root))
        return reply(GOOD)

    s.reply = look
    score(s)
    used, pending = qc.LEDGER.spent(s.root)
    # On its way, the amount is held but not called unknown.
    assert held[0][0] > used and not held[0][1] and not pending


def test_answer_without_usage_is_kept_but_blocks_the_next(cloud):
    s = cloud
    s.reply = lambda: reply(GOOD, usage=None)
    r = score(s)
    assert r["outcome"] == "VLM_OK" and r["compute"]["cost_unknown"]
    assert "estimated_cost_usd" not in r["compute"]
    assert vc.status(s.root, NAME)["error_code"] == "VLM_COST_UNKNOWN"


@pytest.mark.parametrize("consent", [None, False, "true", 1])
def test_no_image_leaves_without_consent(cloud, consent):
    with pytest.raises(ds.AR.ReviewError) as error:
        score(cloud, external_consent=consent)
    assert error.value.code == "VLM_CONSENT_REQUIRED" and not cloud.sent


# Nothing else changes


@pytest.mark.parametrize("source", ["annotation", "detector"])
def test_no_detector_searches_for_missing_objects(cloud, source):
    s = cloud
    s.reply = lambda: reply(answer([obj("car", LABELLED), obj("bus", [500, 200, 750, 900])], keep=[1]))
    r = score(s, source, **({"prelabel_pipeline": "yolo11s_vlm"} if source == "detector" else {}))
    assert s.calls == (["prelabel_detector"] if source == "detector" else [])  # Only the chosen pre-label step
    meta = r["assessment"]["vlm"]
    assert meta["missing_source"] == "qwen" and "missing_scan" not in meta
    assert [m["source"] for m in r["missing_candidates"]] == ["qwen"] and len(s.sent) == 1


def test_results_and_drafts_stay_with_their_evaluator(cloud):
    s = cloud
    folder = ds.ds_dir(s.root, s.did)
    before = {p.name: p.read_bytes() for p in folder.glob("*.json")}
    pal = ds.process_item(s.root, s.did, s.iid, "annotation", scoring_method="annotation")
    local = score(s, vlm_profile="local_4b", external_consent=False)
    r = score(s)
    assert len({pal["result_id"], local["result_id"], r["result_id"]}) == 3
    save(s, r, edits={r["decision"]["boxes"][0]["box_id"]: {"class_name": "truck"}})

    def view(**kw):
        return ds.get_item(s.root, s.did, s.iid, **kw)["results"]["annotation"]

    assert view(scoring_method="vlm", vlm_profile=NAME)["draft"]["saved"]
    assert not view(scoring_method="vlm", vlm_profile="local_4b")["draft"]["saved"]
    assert not view(scoring_method="annotation")["draft"]["saved"]
    assert view(scoring_method="vlm", vlm_profile=NAME)["prediction"][0]["class_name"] == "car"
    assert before and {p.name: p.read_bytes() for p in folder.glob("*.json") if p.name in before} == before
    sessions = ds.summary(s.root, s.did, scoring_method="vlm", vlm_profile=NAME)["vlm_sessions"]
    assert {(v["profile"], v["provider"]) for v in sessions} == {(NAME, "qwencloud"), ("local_4b", "ollama")}


def test_saved_draft_blocks_a_paid_rescore(cloud):
    s = cloud
    # A partial answer is not cached, so scoring again would otherwise pay first and refuse later.
    s.reply = lambda: reply(PARTIAL)
    r = score(s)
    assert r["outcome"] == "VLM_PARTIAL"
    save(s, r)
    with pytest.raises(ds.AR.ReviewError) as error:
        score(s)
    assert error.value.code == "VLM_DRAFT_EXISTS" and len(s.sent) == 1


def test_failed_rescore_keeps_the_earlier_result(cloud):
    s = cloud
    s.reply = lambda: reply(PARTIAL)
    first = score(s)
    s.reply = lambda: httpx.Response(429, json={"error": {"code": "limit_requests"}})
    with pytest.raises(ds.AR.ReviewError) as error:
        score(s)
    assert error.value.code == "VLM_RATE_LIMITED" and "vẫn được giữ" in error.value.message
    kept = ds.get_item(s.root, s.did, s.iid, scoring_method="vlm", vlm_profile=NAME)["results"]["annotation"]
    assert kept["result_id"] == first["result_id"]


def test_scoring_writes_nothing_to_cvat(cloud, monkeypatch):
    import requests

    from autocvat.services import cvat_apply

    monkeypatch.setattr(cvat_apply.Client, "__init__", lambda *a, **kw: pytest.fail("CVAT client created"))
    monkeypatch.setattr(requests.Session, "request", lambda *a, **kw: pytest.fail("Unexpected HTTP request"))
    assert score(cloud)["outcome"] == "VLM_OK"
    assert [str(r.url) for r in cloud.sent] == [URL]


def run_jobs(s, monkeypatch, count, reply_for, profile=NAME):
    images = []
    for i in range(count):
        stream = io.BytesIO()
        Image.new("RGB", (200, 100), (i, 1, 2)).save(stream, "PNG")
        images.append((f"frame{i}.png", stream.getvalue()))
    xml = "<annotations>" + "".join(XML[13:-14].replace("one.png", n) for n, _ in images) + "</annotations>"
    created = ds.create_dataset(s.root, "fake", images + [("file.xml", xml.encode())])
    did = created["dataset"]["dataset_id"]
    s.reply = lambda: reply_for(len(s.sent))
    user = {"id": "demo", "kind": "user"}

    async def exercise():
        queue = ScoringQueue(s.root, asyncio.to_thread)
        monkeypatch.setattr(queue, "_write", lambda *args: None)
        options = dict(source="annotation", scoring_method="vlm", vlm_profile=profile)
        with pytest.raises(ds.AR.ReviewError):
            await queue.submit(user, did, None, options)  # No consent
        options["external_consent"] = True
        jobs = []
        while len(jobs) < 2 and all(job["status"] == "completed" for job in jobs):
            job = await queue.submit(user, did, None, options)
            await queue.tasks[job["id"]]
            jobs.append(queue.public(queue.jobs[job["id"]], True))
        return jobs

    return asyncio.run(exercise())


def test_job_totals_tokens_and_cost(cloud, monkeypatch):
    first, second = run_jobs(cloud, monkeypatch, 3, lambda n: reply(GOOD))
    assert first["status"] == "completed" and len(cloud.sent) == 3
    assert first["usage"]["total_tokens"] == 9000
    assert first["usage"]["estimated_cost_usd"] == pytest.approx(3 * 0.00077)
    assert "Qwen3.8-Flash" in first["model"] and first["provider"] == "qwencloud"
    assert second["status"] == "completed" and "usage" not in second  # All from cache


@pytest.mark.parametrize(
    "bad,sent",
    [
        (lambda: httpx.Response(429, json={}), 2),
        (lambda: httpx.ReadTimeout("x"), 2),
        (lambda: reply(GOOD, usage=None), 2),
        (lambda: reply("broken"), 4),  # One unreadable answer does not stop the others
    ],
)
def test_job_stops_when_the_account_or_cost_is_unsafe(cloud, monkeypatch, bad, sent):
    (job,) = run_jobs(cloud, monkeypatch, 4, lambda n: bad() if n == 2 else reply(GOOD))
    assert len(cloud.sent) == sent and job["status"] == "partial"
    assert job["not_run"] == 4 - job["done"]


def test_budget_tool_settles_without_the_api(cloud, monkeypatch):
    from tools import vlm_budget

    s = cloud
    s.reply = lambda: httpx.ReadTimeout("x")
    score(s)
    monkeypatch.setattr(vlm_budget, "ROOT", s.root)
    monkeypatch.setattr(vlm_budget.sys, "argv", ["tool", "--provider", "qwencloud", "--usd", "0.001"])
    monkeypatch.setattr(vlm_budget.sys, "stdout", io.TextIOWrapper(io.BytesIO()))
    vlm_budget.main()
    assert qc.LEDGER.spent(s.root) == (0.001, 0) and len(s.sent) == 1
