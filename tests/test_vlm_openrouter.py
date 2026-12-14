"""Qwen3.8-Flash through OpenRouter. Every HTTP exchange here is synthetic. No request leaves the machine."""

import asyncio
import io
import json
import logging
import sqlite3
import threading

import httpx
import pytest
from test_prelabel_roles import roles  # noqa: F401
from test_vlm_qwencloud import CLASSES, GOOD, LABELLED, PARTIAL, answer, obj, run_jobs
from test_vlm_qwencloud import score as score_with
from test_vlm_review import setup  # noqa: F401

from autocvat.services import ace_dataset as ds
from autocvat.services import vlm_client as vc
from autocvat.services import vlm_cloud
from autocvat.services import vlm_openrouter as orr
from autocvat.services import vlm_regions as regions
from autocvat.services import vlm_qwencloud as qc
from autocvat.services.scoring_diagnostics import safe_text
from autocvat.services.scoring_queue import ScoringQueue

NAME = "openrouter_38_flash"
KEY = "sk-or-v1-fixture-secret"
URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "qwen/qwen3.8-flash"
SLUG = "featherless/fp8"


def endpoint(tag=SLUG, **extra):
    return {
        "model_id": MODEL,
        "tag": tag,
        "context_length": 262144,
        "max_completion_tokens": 32768,
        "pricing": {"prompt": "0.00000015", "completion": "0.0000005", "input_cache_read": "0.00000003", "discount": 0},
        "supported_parameters": ["reasoning", "max_tokens", "temperature"],
        "safety_retention": False,
        **extra,
    }


def reply(content, *, finish="stop", usage=(2000, 1000), cost=0.0007, status=200, reasoning=0):
    text = content if isinstance(content, str) else json.dumps(content)
    body = {
        "model": MODEL,
        "provider": "Featherless",
        "choices": [{"finish_reason": finish, "message": {"content": text}}],
    }
    if usage:
        body["usage"] = {
            "prompt_tokens": usage[0],
            "completion_tokens": usage[1],
            "total_tokens": sum(usage),
            "completion_tokens_details": {"reasoning_tokens": reasoning},
        }
        if cost is not None:
            body["usage"]["cost"] = cost
    return httpx.Response(status, json=body)


def refusal(status, message="", http=None, **metadata):
    return httpx.Response(
        http or status, json={"error": {"code": status, "message": message, "metadata": metadata}}
    )


@pytest.fixture
def cloud(setup, monkeypatch):  # noqa: F811 - pytest fixture
    """The isolated Studio from test_vlm_review, with OpenRouter answering through a mock transport."""
    s = setup
    s.sent, s.lookups = [], []
    s.reply = lambda: reply(GOOD)
    s.endpoints = [endpoint("alibaba"), endpoint()]
    s.private = [endpoint()]
    s.inputs = ["text", "image"]

    def handler(request):
        if request.method == "GET":
            s.lookups.append(request)
            if request.url.path.endswith("/endpoints/zdr"):
                return httpx.Response(200, json={"data": s.private})
            return httpx.Response(
                200, json={"data": {"architecture": {"input_modalities": s.inputs}, "endpoints": s.endpoints}}
            )
        s.sent.append(request)
        result = s.reply()
        if isinstance(result, Exception):
            raise result
        return result

    http = httpx.Client(transport=httpx.MockTransport(handler), trust_env=False, follow_redirects=False)
    monkeypatch.setattr(vlm_cloud, "client", lambda: http)
    monkeypatch.setenv(orr.KEY_ENV, KEY)
    orr._ROUTES.clear()
    yield s
    orr._ROUTES.clear()


def score(s, source="annotation", **kw):
    return score_with(s, source, **{"vlm_profile": NAME, **kw})


def set_profile(s, **values):
    s.cfg["profiles"][NAME].update(values)
    ds._write(s.path, s.cfg)


def code_of(result):
    return result["stages"]["scoring"]["code"]


# Configuration and key


def test_profile_is_separate_from_the_old_one_and_not_the_default(cloud):
    st = vc.status(cloud.root, NAME)
    assert st["ready"] and st["provider"] == "openrouter" and st["model"] == MODEL
    assert st["provider_slug"] == SLUG and st["zdr_required"] and st["requires_external_consent"]
    assert st["provider_label"] == "OpenRouter" and st["key_configured"] and st["missing_source"] == "qwen"
    assert vc.status(cloud.root, "web_8b")["error_code"] == "VLM_PROFILE_INVALID"
    assert cloud.cfg["active_profile"] == "local_4b" and vc.is_cloud("openrouter") and "openrouter" not in vc.URL
    assert not cloud.sent and not cloud.lookups  # Opening the settings contacts nobody


def test_each_cloud_key_only_affects_its_own_evaluator(cloud, monkeypatch):
    s = cloud
    monkeypatch.delenv(orr.KEY_ENV)
    monkeypatch.setenv(qc.KEY_ENV, "fixture")
    st = vc.status(s.root, NAME)
    assert not st["ready"] and st["error_code"] == "VLM_KEY_MISSING" and "OPENROUTER_API_KEY" in st["error"]
    assert vc.status(s.root, "qwencloud_38_flash")["ready"]
    with pytest.raises(ds.AR.ReviewError):
        score(s)
    assert not s.sent and not s.lookups
    assert ds.process_item(s.root, s.did, s.iid, "annotation", scoring_method="annotation")["decision"]
    assert score(s, vlm_profile="local_4b", external_consent=False)["outcome"] == "VLM_OK"


@pytest.mark.parametrize(
    "change",
    [
        {"max_retries": 1},
        {"enable_thinking": True},
        {"require_zdr": False},
        {"data_collection": "allow"},
        {"provider_slug": ""},
        {"provider_slug": "a b"},
        {"provider_ignore": "alibaba"},
        {"provider_ignore": ["alibaba/us-east-1"]},
        {"require_zdr": 0, "data_collection": "allow"},
        {"json_mode": "whatever"},
        {"model": "openai/gpt"},
        {"budget_usd": 0},
        {"stream": True},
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
    s.reply = lambda: refusal(401, "bad " + KEY)
    failed = score(s)
    s.reply = lambda: reply(GOOD)
    done = score(s)
    assert s.sent[0].headers["authorization"] == "Bearer " + KEY
    assert all("authorization" not in r.headers for r in s.lookups)
    assert KEY not in s.sent[0].content.decode()
    seen = str(failed) + str(done) + str(vc.status(s.root, NAME)) + caplog.text
    assert KEY not in seen and "Bearer" not in seen
    assert not [p for p in s.root.rglob("*") if p.is_file() and KEY.encode() in p.read_bytes()]
    assert KEY not in safe_text(f"lỗi {KEY} OPENROUTER_API_KEY={KEY}", 300)


# The request


def test_one_pinned_private_request_without_a_json_mode(cloud):
    s = cloud
    r = score(s)
    assert r["outcome"] == "VLM_OK" and len(s.sent) == 1 and str(s.sent[0].url) == URL
    body = json.loads(s.sent[0].content)
    assert body["model"] == MODEL and body["max_tokens"] == 8192 and body["temperature"] == 0
    assert body["stream"] is False and body["reasoning"] == {"enabled": False}
    assert "response_format" not in body and "models" not in body
    assert body["provider"] == {
        "only": [SLUG],
        "allow_fallbacks": False,
        "require_parameters": True,
        "data_collection": "deny",
        "zdr": True,
    }
    system, user = body["messages"]
    assert "Reply with one JSON object and nothing else" in system["content"]
    assert all(name in system["content"] for name in CLASSES)
    text, image = user["content"]
    assert json.loads(text["text"].split(": ", 1)[1])["labels"] == [[1, "car", *LABELLED]]
    assert image["image_url"]["url"].startswith("data:image/jpeg;base64,")
    sent = s.sent[0].content.decode()
    assert "one.png" not in sent and str(s.root) not in sent
    assert s.requests == []  # Ollama untouched
    assert r["assessment"]["vlm"]["provider_slug"] == SLUG and r["compute"]["provider"] == "Featherless"


def test_json_object_mode_is_sent_only_when_the_endpoint_supports_it(cloud):
    s = cloud
    set_profile(s, json_mode="json_object")
    with pytest.raises(ds.AR.ReviewError, match="response_format") as stopped:
        score(s)
    assert stopped.value.code == "VLM_ROUTE_UNAVAILABLE" and not s.sent
    s.endpoints[1]["supported_parameters"].append("response_format")
    assert score(s)["outcome"] == "VLM_OK"
    assert json.loads(s.sent[0].content)["response_format"] == {"type": "json_object"}


def test_json_inside_a_sentence_or_fence_is_read_without_another_call(cloud):
    cloud.reply = lambda: reply("Kết quả:\n```json\n" + json.dumps(GOOD) + "\n```")
    assert score(cloud)["outcome"] == "VLM_OK" and len(cloud.sent) == 1


# The endpoint that keeps data is a separate, openly labelled choice

KEEPS = "openrouter_38_flash_alibaba"
GRID = [3, 2]
NO_LABELS = {"keep": [], "issues": []}


def answer_regions(found=(), keep=(1,), skip=(), size=(1000, 1000), **complete):
    """A reply where found maps a region number to rows."""
    found = dict(found)
    entries = [
        {"region": n, "objects": found.get(n, []), "complete": complete.get(f"r{n}", True)}
        for n in range(1, 7)
        if n not in skip
    ]
    return {"large": [["car", *LABELLED, 1]], "regions": entries, "keep": list(keep), "issues": []}


@pytest.fixture
def alibaba(cloud):
    prices = {
        "prompt": "0.00000015",
        "completion": "0.00000047",
        "input_cache_read": "0.000000016",
        "input_cache_write": "0.0000002",
        "discount": 0,
    }
    params = ["reasoning", "max_tokens", "temperature", "response_format"]
    facts = dict(pricing=prices, supported_parameters=params, supports_implicit_caching=False)
    cloud.endpoints = [endpoint("alibaba/us-east-1", **facts), endpoint("alibaba", **facts), endpoint()]
    cloud.reply = lambda: reply(answer_regions())
    return cloud


def test_endpoint_that_keeps_data_says_so_and_is_pinned(alibaba):
    s = alibaba
    st = vc.status(s.root, KEEPS)
    assert st["ready"] and st["zdr_required"] is False and st["requires_external_consent"]
    assert vc.status(s.root, NAME)["zdr_required"] is True
    assert st["run"] != vc.status(s.root, NAME)["run"]
    r = score(s, vlm_profile=KEEPS)
    assert r["outcome"] == "VLM_OK" and len(s.sent) == 1
    body = json.loads(s.sent[0].content)
    assert body["provider"] == {
        "only": ["alibaba"],
        "ignore": ["alibaba/us-east-1"],
        "allow_fallbacks": False,
        "require_parameters": True,
        "data_collection": "allow",
    }
    content = body["messages"][1]["content"]
    assert [c["type"] for c in content] == ["text", "image_url"] * 7  # Photo and six regions, one request
    assert content[2]["text"].startswith("Region 1 (trên trái)")
    assert body["response_format"] == {"type": "json_object"} and body["reasoning"] == {"enabled": False}
    assert r["assessment"]["vlm"]["provider_slug"] == "alibaba"


def test_endpoint_that_keeps_data_still_needs_consent(alibaba):
    with pytest.raises(ds.AR.ReviewError):
        score(alibaba, vlm_profile=KEEPS, external_consent=False)
    assert not alibaba.sent


@pytest.mark.parametrize("what", ["new region", "gone", "dearer", "cache may apply"])
def test_endpoint_that_keeps_data_is_still_checked(alibaba, what):
    s = alibaba
    if what == "new region":
        s.endpoints.append(endpoint("alibaba/eu"))
    elif what == "gone":
        s.endpoints.pop(1)
    elif what == "dearer":
        s.endpoints[1]["pricing"]["completion"] = "0.000001"
    else:
        s.endpoints[1]["supports_implicit_caching"] = True
    with pytest.raises(ds.AR.ReviewError, match="Chưa gửi ảnh"):
        score(s, vlm_profile=KEEPS)
    assert not s.sent


def check_regions(raw, originals=(), size=(1200, 800)):
    return regions.validate(raw, list(originals), CLASSES, *size, GRID)


def local(number, xy, size=(1200, 800)):
    """Whole photo pixels to the grid of one region."""
    x1, y1, x2, y2 = regions.plan(size, GRID)[number - 1]["box"]
    return [round(1000 * (v - o) / d) for v, o, d in zip(xy, (x1, y1) * 2, (x2 - x1, y2 - y1) * 2)]


def empty(**more):
    return {**answer_regions(keep=()), "large": [], **more}


def test_regions_cover_the_photo_and_are_enlarged():
    places = regions.plan((1024, 683), GRID)
    assert [p["name"] for p in places][:3] == ["trên trái", "trên giữa", "trên phải"] and len(places) == 6
    for x in range(0, 1024, 31):
        for y in range(0, 683, 31):
            assert any(a <= x < c and b <= y < d for a, b, c, d in (p["box"] for p in places))
    assert max(p["box"][2] for p in places) == 1024 and max(p["box"][3] for p in places) == 683
    assert all(p["size"][0] >= 2 * (p["box"][2] - p["box"][0]) for p in places)
    big = regions.plan((4000, 3000), GRID)
    assert all(p["size"] == (p["box"][2] - p["box"][0], p["box"][3] - p["box"][1]) for p in big)


def test_region_boxes_return_to_photo_positions():
    out = check_regions(empty(regions=[{"region": 6, "objects": [["pedestrian", *local(6, [900, 600, 930, 690]), 1]]}]))
    (found,) = out["missing"]
    assert found["class_name"] == "pedestrian" and found["xyxy"] == pytest.approx([900, 600, 930, 690], abs=1)


def test_object_seen_in_two_regions_counts_once():
    person = [385, 100, 415, 190]  # In the overlap of the first two regions
    car = [300, 220, 520, 340]  # Crosses the border, so both regions show a piece or the whole
    raw = answer_regions(
        {
            1: [["pedestrian", *local(1, person), 1], ["car", *local(1, [300, 220, 448, 340]), 1]],
            2: [["pedestrian", *local(2, person), 1], ["car", *local(2, [352, 220, 520, 340]), 1]],
        },
        keep=(),
    )
    raw["large"] = [["car", 250, 275, 433, 425, 1]]
    out = check_regions(raw)
    assert sorted(m["class_name"] for m in out["missing"]) == ["car", "pedestrian"]
    assert out["missing"][0]["xyxy"][2] > 500  # The whole car won over its pieces
    assert out["single_pass"]["matched_or_duplicate"] == 3


def test_two_people_side_by_side_stay_two():
    rows = [["pedestrian", *local(1, [x, 100, x + 30, 190]), 1] for x in (100, 112)]
    assert len(check_regions(empty(regions=[{"region": 1, "objects": rows}]))["missing"]) == 2


def test_piece_of_a_labelled_car_is_not_missing():
    label = {"box_id": "a", "class_name": "car", "xyxy": [300, 220, 700, 340]}
    raw = answer_regions({1: [["car", *local(1, [300, 220, 448, 340]), 1]]}, keep=(1,))
    raw["large"] = []
    assert not check_regions(raw, [label])["missing"]


def test_skipped_and_unfinished_regions_are_named():
    raw = answer_regions({2: [["car", 100, 100, 200, 200, 1]]}, keep=(), skip=(1,), r3=False)
    raw["regions"].append({"region": 4, "objects": [], "complete": True})  # A second answer for region 4
    raw["regions"].append({"region": 9, "objects": [], "complete": True})
    info = check_regions(raw)["single_pass"]
    assert [r["status"] for r in info["regions"]] == ["unscanned", "ok", "incomplete", "unscanned", "ok", "ok"]
    assert info["incomplete"] and info["regions"][1]["objects"] == 1


def test_invented_rows_inside_a_region_are_dropped():
    rows = [["car", x, 400, x + 40, 460, 1] for x in range(0, 600, 40)]
    info = check_regions(empty(regions=[{"region": 5, "objects": rows}]))["single_pass"]
    assert info["repeated"] == 15 and info["regions"][4]["status"] == "incomplete"


def test_whole_photo_positions_given_for_a_region_are_caught():
    labels = [{"box_id": str(n), "class_name": "car", "xyxy": [60 * n, 100, 60 * n + 50, 140]} for n in range(1, 7)]
    wrong = [["car", *[round(1000 * v / s) for v, s in zip(b["xyxy"], (1200, 800) * 2)], 1] for b in labels]
    raw = empty(regions=[{"region": 1, "objects": wrong}], keep=list(range(1, 7)))
    assert "coordinate_mismatch" in check_regions(raw, labels)["errors"]


@pytest.mark.parametrize("raw", [[], {}, {**NO_LABELS}, {**NO_LABELS, "regions": {}}, {**NO_LABELS, "regions": [], "large": 1}])
def test_bad_region_envelope_is_refused(raw):
    with pytest.raises(ValueError):
        check_regions(raw)


def test_bad_region_rows_are_dropped_alone():
    good = [["car", x, 100, x + 20, 140, 1] for x in range(0, 900, 45)]
    bad = [["boat", 1, 1, 9, 9, 1], "car"]
    out = check_regions(empty(regions=[{"region": 1, "objects": good + bad}]))
    assert len(out["missing"]) == 20 and out["single_pass"]["invalid"] == 2 and not out["errors"]


@pytest.mark.parametrize("grid", [[1, 1], [4, 2], [3, 3], [3], "3x2", [3, 2.0], [True, 2]])
def test_bad_grid_is_refused(alibaba, grid):
    alibaba.cfg["profiles"][KEEPS]["regions"] = grid
    ds._write(alibaba.path, alibaba.cfg)
    assert vc.status(alibaba.root, KEEPS)["error_code"] == "VLM_DISABLED"


def test_region_images_are_part_of_the_cost_limit(alibaba):
    cfg = vc.config(alibaba.root, KEEPS)
    plain = {k: v for k, v in cfg.items() if k != "regions"}
    more = orr.ceiling(cfg, (1024, 683), "x") - orr.ceiling(plain, (1024, 683), "x")
    assert more > 6 * 900 * 0.15 / 1e6
    r = score(alibaba, vlm_profile=KEEPS)
    assert "Qwen chưa liệt kê hết" not in r["stages"]["scoring"]["message"]
    alibaba.cfg["classes"].reverse()  # Any change of the question avoids the saved answer
    ds._write(alibaba.path, alibaba.cfg)
    alibaba.reply = lambda: reply(answer_regions(skip=(2,)))
    r = score(alibaba, vlm_profile=KEEPS)
    assert r["outcome"] == "VLM_OK" and "Qwen chưa liệt kê hết" in r["stages"]["scoring"]["message"]


def test_private_choice_never_moves_to_the_endpoint_that_keeps_data(alibaba):
    s = alibaba
    s.private.clear()
    with pytest.raises(ds.AR.ReviewError, match="Zero Data Retention"):
        score(s)
    assert not s.sent
    assert score(s, vlm_profile=KEEPS)["outcome"] == "VLM_OK"


def test_both_openrouter_choices_share_one_budget(alibaba):
    s = alibaba
    score(s, vlm_profile=KEEPS)
    assert vc.status(s.root, NAME)["budget_used_usd"] == vc.status(s.root, KEEPS)["budget_used_usd"] > 0


# The route is checked before the image leaves


def broken(s, what):
    if what == "not listed":
        s.endpoints.pop()
    elif what == "no zdr":
        s.private.clear()
    elif what == "safety retention":
        s.private[0]["safety_retention"] = True
    elif what == "retention unknown":
        s.private[0].pop("safety_retention")
    elif what == "zdr for another model":
        s.private[0]["model_id"] = "qwen/other"
    elif what == "no image":
        s.inputs.remove("image")
    elif what == "no reasoning switch":
        s.endpoints[1]["supported_parameters"].remove("reasoning")
    elif what == "short output":
        s.endpoints[1]["max_completion_tokens"] = 4096
    elif what == "dearer":
        s.endpoints[1]["pricing"]["completion"] = "0.000001"
    elif what == "image fee":
        s.endpoints[1]["pricing"]["image"] = "0.001"
    elif what == "second match":
        s.endpoints.append(endpoint(SLUG + "/us"))


@pytest.mark.parametrize(
    "what",
    [
        "not listed",
        "no zdr",
        "safety retention",
        "retention unknown",
        "zdr for another model",
        "no image",
        "no reasoning switch",
        "short output",
        "dearer",
        "image fee",
        "second match",
    ],
)
def test_image_stays_here_when_the_route_is_unfit(cloud, what):
    s = cloud
    broken(s, what)
    with pytest.raises(ds.AR.ReviewError, match="Chưa gửi ảnh") as stopped:
        score(s)
    assert stopped.value.code == "VLM_ROUTE_UNAVAILABLE" and not s.sent
    assert orr.LEDGER.spent(s.root) == (0, 0)


def test_image_stays_here_when_the_catalog_cannot_be_read(cloud, monkeypatch):
    s = cloud
    s.endpoints = None
    r = score(s)
    assert code_of(r) == "VLM_NETWORK" and not s.sent and r["decision"]["route"] is None


def test_route_is_checked_once_per_job_not_per_image(cloud, monkeypatch):
    first, second = run_jobs(cloud, monkeypatch, 3, lambda n: reply(GOOD), profile=NAME)
    assert first["status"] == "completed" and len(cloud.sent) == 3 and len(cloud.lookups) == 2
    assert first["usage"]["cost_usd"] == pytest.approx(0.0021)
    assert first["usage"]["estimated_cost_usd"] == pytest.approx(3 * 0.0008)
    assert "usage" not in second and vc.status(cloud.root, NAME)["route_checked_at"]


@pytest.mark.parametrize("consent", [False, None, "yes"])
def test_nothing_leaves_without_consent(cloud, consent):
    with pytest.raises(ds.AR.ReviewError) as stopped:
        score(cloud, external_consent=consent)
    assert stopped.value.code == "VLM_CONSENT_REQUIRED" and not cloud.sent and not cloud.lookups


# Failures: one request, a clear reason, no verdicts


@pytest.mark.parametrize(
    "answer_,code,held",
    [
        (lambda: refusal(400), "VLM_REQUEST_REJECTED", 0),
        (lambda: refusal(401), "VLM_KEY_INVALID", 0),
        (lambda: refusal(402), "VLM_BILLING", 0),
        (lambda: refusal(402, limit_source="openrouter_in_flight_budget"), "VLM_RATE_LIMITED", 0),
        (lambda: refusal(403, limit_source="openrouter_key_limit"), "VLM_QUOTA_EXHAUSTED", 0),
        (lambda: refusal(403, reasons=["x"], flagged_input="y"), "VLM_IMAGE_REJECTED", 0),
        (lambda: refusal(403), "VLM_ACCESS_DENIED", 0),
        (lambda: refusal(404, "No endpoints found matching your data policy"), "VLM_ENDPOINT", 0),
        (lambda: refusal(408), "VLM_TIMEOUT", 1),
        (lambda: refusal(429), "VLM_RATE_LIMITED", 0),
        (lambda: refusal(500), "VLM_UNAVAILABLE", 1),
        (lambda: refusal(502), "VLM_UNAVAILABLE", 1),
        (lambda: refusal(503), "VLM_ENDPOINT", 0),
        (lambda: httpx.Response(503, text="gateway"), "VLM_ENDPOINT", 1),
        (lambda: refusal(502, http=200), "VLM_UNAVAILABLE", 1),
        (
            lambda: httpx.Response(200, json={"choices": [{"error": {"code": 429, "message": "x"}}]}),
            "VLM_RATE_LIMITED",
            1,
        ),
        (lambda: httpx.ReadTimeout("x"), "VLM_TIMEOUT", 1),
        (lambda: httpx.ReadError("x"), "VLM_NETWORK", 1),
        (lambda: httpx.ConnectError("x"), "VLM_NETWORK", 0),
    ],
)
def test_errors_never_retry_and_unknown_costs_stay_held(cloud, answer_, code, held):
    s = cloud
    s.reply = answer_
    r = score(s)
    assert len(s.sent) == 1 and code_of(r) == code and not s.requests and not s.calls
    assert {b["verdict"] for b in r["decision"]["boxes"]} == {"UNCERTAIN"}
    assert r["decision"]["route"] is None and r["decision"]["image"]["quality_score"] is None
    assert orr.LEDGER.spent(s.root)[1] == held
    if held:
        with pytest.raises(ds.AR.ReviewError) as blocked:
            score(s)
        assert blocked.value.code == "VLM_COST_UNKNOWN" and len(s.sent) == 1


def test_busy_endpoint_is_named_and_its_wait_is_shown_not_followed(cloud):
    s = cloud

    def busy():
        response = refusal(429, "private-echo", provider_name="Featherless")
        response.headers["Retry-After"] = "42"
        return response

    s.reply = busy
    message = score(s)["stages"]["scoring"]["message"]
    assert "quá tải" in message and "42 giây" in message and "private-echo" not in message
    assert len(s.sent) == 1 and orr.LEDGER.spent(s.root) == (0, 0)


def test_slow_trickle_cannot_outlast_the_timeout(cloud, monkeypatch):
    s = cloud
    ticks = iter(range(0, 10_000, 70))
    monkeypatch.setattr(vlm_cloud.time, "monotonic", lambda: next(ticks))

    def drip():
        for _ in range(50):
            yield b" "

    s.reply = lambda: httpx.Response(200, content=drip())
    r = score(s)
    assert code_of(r) == "VLM_TIMEOUT" and len(s.sent) == 1 and orr.LEDGER.spent(s.root)[1] == 1


@pytest.mark.parametrize(
    "content,finish,code",
    [
        ("not json", "stop", "VLM_INVALID_RESPONSE"),
        ("", "stop", "VLM_INVALID_RESPONSE"),
        ('{"objects":[{', "stop", "VLM_INVALID_RESPONSE"),
        ({"keep": [1]}, "stop", "VLM_INVALID_RESPONSE"),
        (GOOD, "length", "VLM_TRUNCATED"),
        (GOOD, "error", "VLM_INVALID_RESPONSE"),
    ],
)
def test_bad_content_fails_once_and_still_records_the_charge(cloud, content, finish, code):
    s = cloud
    s.reply = lambda: reply(content, finish=finish)
    r = score(s)
    assert len(s.sent) == 1 and code_of(r) == code and r["decision"]["route"] is None
    assert orr.LEDGER.spent(s.root) == (pytest.approx(0.0007), 0)


def test_partial_reply_gets_no_score_or_full_route(cloud):
    cloud.reply = lambda: reply(PARTIAL)
    r = score(cloud)
    assert r["decision"]["image"]["quality_score"] is None and r["decision"]["route"] != "Full"


# Cost


def test_reported_and_estimated_cost_are_separate(cloud):
    s = cloud
    s.reply = lambda: reply(GOOD, cost=0.0009, reasoning=250)
    compute = score(s)["compute"]
    assert compute["cost_usd"] == 0.0009 and compute["estimated_cost_usd"] == pytest.approx(0.0008)
    assert compute["total_tokens"] == 3000 and compute["reasoning_tokens"] == 250
    assert orr.LEDGER.spent(s.root) == (pytest.approx(0.0009), 0)
    again = score(s)
    assert again["cache_hit"] and len(s.sent) == 1
    assert orr.LEDGER.spent(s.root)[0] == pytest.approx(0.0009)


def test_zero_cost_is_a_valid_charge(cloud):
    cloud.reply = lambda: reply(GOOD, cost=0)
    assert score(cloud)["compute"]["cost_usd"] == 0 and orr.LEDGER.spent(cloud.root) == (0, 0)


@pytest.mark.parametrize("cost", [None, -1, "0.1", True])
def test_missing_cost_is_unknown_even_with_tokens(cloud, cost):
    s = cloud
    s.reply = lambda: reply(GOOD, cost=cost)
    r = score(s)
    assert r["outcome"] == "VLM_OK" and r["compute"]["cost_unknown"] and "cost_usd" not in r["compute"]
    used, pending = orr.LEDGER.spent(s.root)
    assert pending == 1 and used > 0.0008 and not vc.status(s.root, NAME)["ready"]


def test_budgets_are_per_provider_and_include_older_openrouter_charges(cloud, monkeypatch):
    s = cloud
    path = vlm_cloud.data_root(s.root) / "vlm_budget.sqlite3"
    qc.LEDGER.settle(s.root, qc.LEDGER.reserve(s.root, {"budget_usd": 9, "run": "x"}, 5), 5)
    assert orr.LEDGER.spent(s.root) == (0, 0)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE charges (id INTEGER PRIMARY KEY, created REAL, amount INTEGER, pending INTEGER)")
        db.execute("INSERT INTO charges VALUES (1,0,995000000,0)")
    db.close()
    assert orr.LEDGER.spent(s.root)[0] == pytest.approx(0.995)
    with pytest.raises(ds.AR.ReviewError) as stopped:
        score(s)
    assert stopped.value.code == "VLM_BUDGET_EXHAUSTED" and not s.sent


def test_budget_tool_needs_a_provider_to_settle(cloud, monkeypatch):
    from tools import vlm_budget

    s = cloud
    s.reply = lambda: httpx.ReadTimeout("x")
    score(s)
    monkeypatch.setattr(vlm_budget, "ROOT", s.root)
    monkeypatch.setattr(vlm_budget.sys, "stdout", io.TextIOWrapper(io.BytesIO()))
    monkeypatch.setattr(vlm_budget.sys, "argv", ["tool", "--usd", "0.001"])
    with pytest.raises(SystemExit):
        vlm_budget.main()
    monkeypatch.setattr(vlm_budget.sys, "argv", ["tool", "--provider", "openrouter", "--usd", "0.001"])
    vlm_budget.main()
    assert orr.LEDGER.spent(s.root) == (0.001, 0) and len(s.sent) == 1


# Duplicates, sessions and originals


def test_the_same_image_is_never_sent_twice_at_once(cloud):
    s = cloud
    inner = []

    def again():
        try:
            score(s)
        except ds.AR.ReviewError as error:
            inner.append(error.code)
        return reply(GOOD)

    s.reply = again
    assert score(s)["outcome"] == "VLM_OK"
    assert inner == ["VLM_BUSY"] and len(s.sent) == 1


def test_a_second_click_does_not_queue_the_same_images(cloud, monkeypatch):
    s = cloud
    answered = threading.Event()

    def wait():
        assert answered.wait(10)
        return reply(GOOD)

    s.reply = wait
    user = {"id": "demo", "kind": "user"}
    options = dict(source="annotation", scoring_method="vlm", vlm_profile=NAME, external_consent=True)

    async def exercise():
        queue = ScoringQueue(s.root, asyncio.to_thread)
        monkeypatch.setattr(queue, "_write", lambda *args: None)
        both = await asyncio.gather(
            *(queue.submit(user, s.did, None, options) for _ in range(2)), return_exceptions=True
        )
        answered.set()
        for task in list(queue.tasks.values()):
            await task
        return both, len(queue.jobs)

    both, jobs = asyncio.run(exercise())
    assert [b.code for b in both if isinstance(b, Exception)] == ["VLM_BUSY"]
    assert jobs == 1 and len(s.sent) == 1


def test_cloud_results_stay_apart_and_labels_are_untouched(cloud, monkeypatch):
    s = cloud
    monkeypatch.setenv(qc.KEY_ENV, "fixture")
    before = {p: p.read_bytes() for p in s.root.rglob("*.xml")}
    s.reply = lambda: reply(answer([obj("car", LABELLED), obj("rider", [600, 600, 650, 700])], keep=[1]))
    mine = score(s)
    s.reply = lambda: httpx.Response(
        200,
        json={
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(GOOD)}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        },
    )
    other = score(s, vlm_profile="qwencloud_38_flash")
    assert len(s.sent) == 2 and mine["vlm_run"] != other["vlm_run"] and mine["result_id"] != other["result_id"]
    assert len(mine["missing_candidates"]) == 1 and not other["missing_candidates"]
    assert before == {p: p.read_bytes() for p in s.root.rglob("*.xml")}
    assert "cost_usd" not in other["compute"]  # QwenCloud reports no money
    assert not s.calls
