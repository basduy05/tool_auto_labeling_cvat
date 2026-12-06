"""Explain existing audit results through Cohere Chat without forwarding dataset files."""

import json
import os
import re
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

import requests
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

COHERE_CHAT_URL = "https://api.cohere.com/v2/chat"
COHERE_MODEL = "command-a-03-2025"
COHERE_REASONING_MODEL = "command-a-reasoning-08-2025"
KEY_FILE = Path(__file__).resolve().parents[1] / "m31" / "cohere_api_key.local"
SUMMARY_FIELDS = (
    "n_images", "total_boxes", "zero_box_images", "unsupported_boxes", "route_counts",
    "decision_counts", "total_expected_edit_burden", "calibrated_images", "quality_gate",
    "qa_budget_pct", "qa_queue_size", "corrupt_images_count", "duplicate_groups_count",
    "per_category_summary",
)
QA_FIELDS = (
    "rank", "route", "quality_score", "expected_edit_burden", "interval",
    "n_boxes", "risk_score", "risk_reasons",
)
ROUTE_DEFINITIONS = {
    "Full-assisted": "Nhãn đạt ngưỡng tin cậy Conformal cao, có thể tự động giữ và đẩy nhanh nghiệm thu.",
    "Hybrid-assisted": "Có một số box biên hoặc lớp rủi ro cần người gán nhãn rà nhanh trước khi duyệt.",
    "Manual": "Rủi ro cao, thiếu confidence hoặc sai lệch lớn; cần kỹ thuật viên kiểm tra và sửa thủ công toàn frame.",
}
SYSTEM_PROMPT = """
Bạn giải thích kết quả kiểm định gán nhãn của AutoCVAT M31 bằng tiếng Việt rõ ràng, chính xác tuyệt đối theo số liệu thực có trong dữ liệu audit.
Khi có job_id, focused_frame hoặc box_details: gọi chính xác Job ID, số Frame, Object ID (#id), nhãn (label), confidence, p_tp, kích thước (W×H px), hành động đề xuất (Giữ / Rà soát / Sửa-Xóa) và lý do cụ thể cho từng box có vấn đề.
Luôn giải thích rõ luồng xử lý hiện tại trong 3 luồng (Full-assisted, Hybrid-assisted, Manual) và nêu hướng xử lý cụ thể từng bước.
Phân biệt rõ số liệu quan sát với giả thuyết; không bịa số liệu hoặc file không có trong dữ liệu.
Box ở đây là nhãn dự đoán hoặc pre-label. Zero-box nghĩa là chưa có box (cảnh trống hoặc bỏ sót).
Các tín hiệu audit dùng để ưu tiên rà soát, không đo precision/recall trên ground truth.
Trình bày mạch lạc, dùng tiêu đề ngắn và gạch đầu dòng rõ ràng.
""".strip()


class ChatTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=3600)


class AuditQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=1200)
    qa_rank: int | None = Field(default=None, ge=1)
    frame: int | None = Field(default=None, ge=0)
    history: list[ChatTurn] = Field(default_factory=list, max_length=6)


class ExplainPassRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pass_type: Literal["overview", "frames"] = "overview"
    frames: list[int] = Field(default_factory=list, max_length=12)
    detail_mode: Literal["detailed", "concise"] = "detailed"


def _environment_key() -> str:
    return os.getenv("COHERE_API_KEY", "").strip()


def _stored_key() -> str:
    try:
        return KEY_FILE.read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        return ""


def cohere_key_status() -> dict:
    source = "environment" if _environment_key() else ("local" if _stored_key() else "none")
    return {"configured": source != "none", "source": source}


def update_cohere_key(value: str | None) -> dict:
    if _environment_key():
        raise HTTPException(409, "Server đang dùng COHERE_API_KEY từ môi trường.")
    temp_path = None
    try:
        if value is None:
            KEY_FILE.unlink(missing_ok=True)
        else:
            key = value.strip()
            if not (key and len(key) <= 512 and all(33 <= ord(char) <= 126 for char in key)):
                raise HTTPException(422, "Nhập khóa Cohere hợp lệ, tối đa 512 ký tự và không có khoảng trắng.")
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=KEY_FILE.parent, prefix="cohere-key-", suffix=".local", delete=False,
            ) as stream:
                temp_path = Path(stream.name)
                stream.write(key + "\n")
            temp_path.replace(KEY_FILE)
    except OSError:
        raise HTTPException(500, "Không thể cập nhật khóa Cohere trên máy.") from None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return cohere_key_status()


def _compact_box_details(raw_boxes: list[dict] | None, limit: int = 30) -> list[dict]:
    if not raw_boxes:
        return []
    status_pri = {"problem": 0, "unverified": 1, "ok": 2}
    action_pri = {"drop_candidate": 0, "review": 1, "keep": 2}
    ordered = sorted(
        raw_boxes,
        key=lambda b: (
            status_pri.get(str(b.get("box_status") or "unverified"), 1),
            action_pri.get(str(b.get("action") or "review"), 1),
            float(b.get("p_tp") if b.get("p_tp") is not None else 0.5),
        ),
    )
    out = []
    for b in ordered[:limit]:
        out.append({
            "object_id": b.get("object_id") or b.get("box_id"),
            "label": b.get("label"),
            "confidence": b.get("confidence"),
            "confidence_missing": bool(b.get("confidence_missing")),
            "p_tp": b.get("p_tp"),
            "size_px": [b.get("width_px"), b.get("height_px")],
            "area_pct": b.get("area_pct"),
            "box_status": b.get("box_status") or ("ok" if b.get("action") == "keep" else "problem"),
            "has_actual_error": bool(b.get("has_actual_error", b.get("box_status") == "problem")),
            "action": b.get("action"),
            "recommendation": b.get("recommendation"),
            "is_safety_critical": bool(b.get("is_safety_critical")),
            "in_supported_scope": b.get("in_supported_scope", True),
            "issue_reasons": b.get("issue_reasons") or [],
        })
    return out


def _call_cohere_chat(
    api_key: str,
    messages: list[dict],
    *,
    max_tokens: int = 1800,
    prefer_reasoning: bool = True,
    temperature: float = 0.2,
) -> tuple[str, str]:
    models = [COHERE_REASONING_MODEL, COHERE_MODEL] if prefer_reasoning else [COHERE_MODEL]
    last_response = None
    used_model = models[0]
    for idx, model_name in enumerate(models):
        used_model = model_name
        payload = {
            "model": model_name,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        try:
            response = requests.post(
                COHERE_CHAT_URL,
                json=payload,
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=(5, 60),
                allow_redirects=False,
            )
        except requests.Timeout:
            raise HTTPException(504, "Cohere phản hồi quá chậm. Hãy thử lại.") from None
        except requests.RequestException:
            raise HTTPException(502, "Không kết nối được Cohere.") from None

        last_response = response
        if response.status_code in (400, 404) and idx < len(models) - 1:
            continue
        break

    assert last_response is not None
    if last_response.status_code in (401, 403, 498):
        raise HTTPException(502, "Cohere từ chối khóa API. Kiểm tra quyền truy cập của khóa.")
    if last_response.status_code == 429:
        raise HTTPException(429, "Cohere đã đạt giới hạn sử dụng. Hãy chờ rồi thử lại.")
    if last_response.status_code != 200:
        raise HTTPException(502, f"Cohere trả về lỗi HTTP {last_response.status_code}.")

    try:
        blocks = last_response.json()["message"]["content"]
        answer = "\n".join(
            block["text"] for block in blocks if isinstance(block, dict) and block.get("type") == "text"
        ).strip()
    except (KeyError, AttributeError, TypeError, ValueError):
        raise HTTPException(502, "Cohere trả về phản hồi không hợp lệ.") from None
    if not answer:
        raise HTTPException(502, "Cohere chưa trả về câu trả lời.")
    return answer, used_model


def explain_audit(
    audit_bundle: dict,
    question: AuditQuestion,
    *,
    frame_report: dict | None = None,
    job_id: str | None = None,
) -> str:
    api_key = _environment_key() or _stored_key()
    if not api_key:
        raise HTTPException(503, "Hãy lưu khóa Cohere trong Cài đặt của M31 Hub.")

    roles = [turn.role for turn in question.history]
    if roles != ["user", "assistant"] * (len(roles) // 2):
        raise HTTPException(422, "Lịch sử phải gồm các cặp câu hỏi và câu trả lời.")

    summary = audit_bundle["summary"]
    context = {key: summary[key] for key in SUMMARY_FIELDS if key in summary}
    effective_job = job_id or (frame_report.get("job_id") if frame_report else None)
    if effective_job:
        context["job_id"] = str(effective_job)
    context["route_definitions"] = ROUTE_DEFINITIONS
    context["qa_reason_counts"] = dict(Counter(
        cause.split("=", 1)[0] for item in audit_bundle["items"] for cause in item.risk_reasons
    ))
    if question.qa_rank is not None:
        row = next((row for row in audit_bundle["qa_queue"] if row["rank"] == question.qa_rank), None)
        if row is None:
            raise HTTPException(404, "Không tìm thấy mục QA này trong kết quả audit.")
        context["focused_qa_item"] = {key: row[key] for key in QA_FIELDS if key in row}
    if frame_report is not None:
        focused = {
            key: frame_report[key] for key in (*QA_FIELDS, "frame", "job_id", "geometry_flags", "box_decisions", "image_size")
            if key in frame_report and frame_report[key] is not None
        }
        if frame_report.get("box_details"):
            focused["box_details"] = _compact_box_details(frame_report["box_details"], limit=30)
        context["focused_frame"] = focused

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT + "\nDữ liệu audit: " + json.dumps(context, ensure_ascii=False)},
        *(turn.model_dump() for turn in question.history),
        {"role": "user", "content": question.question},
    ]
    answer, _ = _call_cohere_chat(api_key, messages, max_tokens=1800, prefer_reasoning=True)
    return answer


def explain_audit_pass(
    audit_bundle: dict,
    *,
    job_id: str | None = None,
    frame_reports: list[dict] | None = None,
    pass_type: str = "overview",
    detail_mode: str = "detailed",
) -> dict:
    """Execute one incremental Cohere reasoning pass ('overview' or chunk of 'frames') for real-time progress."""
    api_key = _environment_key() or _stored_key()
    if not api_key:
        raise HTTPException(503, "Hãy lưu khóa Cohere trong Cài đặt của M31 Hub.")

    summary = audit_bundle["summary"]
    is_concise = str(detail_mode or "detailed").lower() == "concise"

    if pass_type == "overview":
        base_context = {key: summary[key] for key in SUMMARY_FIELDS if key in summary}
        if job_id:
            base_context["job_id"] = str(job_id)
        base_context["route_definitions"] = ROUTE_DEFINITIONS
        base_context["qa_reason_counts"] = dict(Counter(
            cause.split("=", 1)[0] for item in audit_bundle["items"] for cause in item.risk_reasons
        ))
        if is_concise:
            overview_prompt = (
                f"Tóm tắt NGẮN GỌN, SÚC TÍCH Job #{job_id or 'active'} (tối đa 5 gạch đầu dòng):\n"
                "1. Gate & chất lượng tổng thể + tỷ lệ 3 luồng (Full-assisted / Hybrid-assisted / Manual).\n"
                "2. Category & lỗi chính thực sự cần chú ý.\n"
                "3. 2 việc cần làm ngay trên CVAT."
            )
            overview_text, model_used = _call_cohere_chat(
                api_key,
                [
                    {"role": "system", "content": SYSTEM_PROMPT + "\nDữ liệu audit: " + json.dumps(base_context, ensure_ascii=False)},
                    {"role": "user", "content": overview_prompt},
                ],
                max_tokens=700,
                prefer_reasoning=False,
            )
        else:
            overview_prompt = (
                f"Phân tích CHI TIẾT NHẤT Job #{job_id or 'active'} dựa trên số liệu thực tế:\n"
                "1. Vấn đề cốt lõi của toàn Job & chất lượng từng Category.\n"
                "2. Giải thích rõ 3 luồng xử lý (Full-assisted, Hybrid-assisted, Manual) với số lượng & tỷ lệ thực tế của Job.\n"
                "3. Phác đồ hành động 3 bước ưu tiên cho Annotator/Reviewer.\n"
                "Trình bày sạch đẹp bằng tiêu đề ngắn và gạch đầu dòng."
            )
            overview_text, model_used = _call_cohere_chat(
                api_key,
                [
                    {"role": "system", "content": SYSTEM_PROMPT + "\nDữ liệu audit: " + json.dumps(base_context, ensure_ascii=False)},
                    {"role": "user", "content": overview_prompt},
                ],
                max_tokens=2400,
                prefer_reasoning=True,
            )
        return {
            "overview": overview_text,
            "frame_explanations": {},
            "model_used": model_used,
            "detail_mode": "concise" if is_concise else "detailed",
        }

    # Chunk of flagged frames
    chunk = list(frame_reports or [])
    if not chunk:
        return {"overview": None, "frame_explanations": {}, "model_used": COHERE_MODEL, "detail_mode": detail_mode}

    chunk_payload = []
    for rep in chunk:
        chunk_payload.append({
            "job_id": str(job_id or rep.get("job_id") or ""),
            "frame": rep.get("frame"),
            "route": rep.get("route"),
            "quality_score": rep.get("quality_score"),
            "risk_score": rep.get("risk_score"),
            "expected_edit_burden": rep.get("expected_edit_burden"),
            "interval": rep.get("interval"),
            "n_boxes": rep.get("n_boxes"),
            "image_size": rep.get("image_size"),
            "risk_reasons": rep.get("risk_reasons"),
            "box_decisions": rep.get("box_decisions"),
            "box_details": _compact_box_details(rep.get("box_details"), limit=20),
        })
    chunk_frames = [rep.get("frame") for rep in chunk]
    if is_concise:
        chunk_prompt = (
            f"Giải thích NGẮN GỌN các frame {chunk_frames} của Job #{job_id or 'active'} (mỗi frame 2-3 dòng).\n"
            "Mở đầu mỗi frame bằng dòng riêng: === FRAME <số_frame> ===\n"
            "Chỉ nêu Object ID (box_status='problem') cần sửa/xóa, phân biệt rõ với các box hợp lệ hình học (chỉ thiếu confidence gốc)."
        )
        max_tok = 1100
        use_reasoning = False
    else:
        chunk_prompt = (
            f"Giải thích CHI TIẾT TỪNG FRAME và TỪNG OBJECT có lỗi thực sự (box_status='problem') trong nhóm frame {chunk_frames} của Job #{job_id or 'active'}.\n"
            "BẮT BUỘC mở đầu mỗi frame đúng định dạng dòng riêng: === FRAME <số_frame> ===\n"
            "Lưu ý quan trọng: nếu box có box_status='unverified' (chỉ thiếu confidence gốc CVAT, hình học bình thường), KHÔNG coi là box bị sai.\n"
            "Trong mỗi frame nêu rõ:\n"
            "- Luồng xử lý trong 3 luồng (Full-assisted / Hybrid-assisted / Manual) & lý do.\n"
            "- Chi tiết các Object (#object_id, label, size W×H px, p_tp) có lỗi thực sự và đề xuất cụ thể.\n"
            "- Hướng thao tác xử lý nhanh trên CVAT."
        )
        max_tok = 2600
        use_reasoning = True

    chunk_text, model_used = _call_cohere_chat(
        api_key,
        [
            {
                "role": "system",
                "content": SYSTEM_PROMPT + "\nDữ liệu batch frames: " + json.dumps(
                    {"job_id": job_id, "route_definitions": ROUTE_DEFINITIONS, "frames": chunk_payload},
                    ensure_ascii=False,
                ),
            },
            {"role": "user", "content": chunk_prompt},
        ],
        max_tokens=max_tok,
        prefer_reasoning=use_reasoning,
    )

    frame_explanations: dict[int, str] = {}
    matches = list(re.finditer(r"===\s*FRAME\s+(\d+)\s*===", chunk_text, flags=re.IGNORECASE))
    if matches:
        for idx_m, m in enumerate(matches):
            fnum = int(m.group(1))
            sec_start = m.end()
            sec_end = matches[idx_m + 1].start() if idx_m + 1 < len(matches) else len(chunk_text)
            sec_body = chunk_text[sec_start:sec_end].strip()
            if sec_body:
                frame_explanations[fnum] = sec_body
    else:
        for rep in chunk:
            fnum = rep.get("frame")
            if isinstance(fnum, int):
                frame_explanations[fnum] = chunk_text

    return {
        "overview": None,
        "frame_explanations": frame_explanations,
        "model_used": model_used,
        "detail_mode": "concise" if is_concise else "detailed",
    }


def explain_audit_multipass(
    audit_bundle: dict,
    *,
    job_id: str | None = None,
    frame_reports: list[dict] | None = None,
    chunk_size: int = 6,
    max_chunks: int = 5,
    detail_mode: str = "detailed",
) -> dict:
    """Run multi-pass Cohere reasoning synthesis across Job Overview + every flagged frame/object."""
    ov_res = explain_audit_pass(
        audit_bundle, job_id=job_id, pass_type="overview", detail_mode=detail_mode,
    )
    overview = ov_res["overview"] or ""
    model_used = ov_res["model_used"]
    passes = 1
    frame_explanations: dict[int, str] = {}
    flagged = list(frame_reports or [])
    if not flagged or str(detail_mode).lower() == "concise":
        return {
            "overview": overview,
            "frame_explanations": frame_explanations,
            "passes": passes,
            "total_flagged": len(flagged),
            "model_used": model_used,
            "detail_mode": detail_mode,
        }

    capped = flagged[: max(1, chunk_size) * max(1, max_chunks)]
    truncated_notice = ""
    if len(flagged) > len(capped):
        truncated_notice = f"\n\nLưu ý: Đã phân tích sâu {len(capped)}/{len(flagged)} frame rủi ro cao nhất; các frame còn lại xem chi tiết theo từng box trên canvas."

    for start in range(0, len(capped), max(1, chunk_size)):
        chunk = capped[start : start + max(1, chunk_size)]
        try:
            res = explain_audit_pass(
                audit_bundle,
                job_id=job_id,
                frame_reports=chunk,
                pass_type="frames",
                detail_mode=detail_mode,
            )
            model_used = res["model_used"]
            frame_explanations.update(res["frame_explanations"])
            passes += 1
        except HTTPException as exc:
            if exc.status_code == 429:
                truncated_notice += "\n\nLưu ý: Đạt giới hạn tần suất Cohere (429) sau khi hoàn tất một phần frame; có thể bấm giải thích thêm từng frame khi mở popup."
                break
            raise

    return {
        "overview": overview + truncated_notice,
        "frame_explanations": frame_explanations,
        "passes": passes,
        "total_flagged": len(flagged),
        "model_used": model_used,
        "detail_mode": detail_mode,
    }

