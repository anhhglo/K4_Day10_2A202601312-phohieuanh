"""Markdown reporting cho pipeline Day 10.

Module nay chi lam MOT viec: bien cac payload JSON (source summary, metrics,
data quality, freshness) thanh markdown de doc, roi ghi ra dia bang
`core.utils.write_text`.

Nguyen tac thiet ke:

* **Defensive tuyet doi** — moi truy cap dict deu dung `.get()` kem default.
  Thieu key thi in ``n/a`` chu KHONG raise. Report la buoc cuoi cua pipeline,
  no khong duoc phep lam sap nhung gi da tinh xong.
* **Khong side effect ngoai file** — khong print, khong return gia tri.
* **Ket luan suy ra tu so lieu** — moi cau nhan xet deu duoc tinh tu tham so
  truyen vao, khong hard-code.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Sequence

from core.utils import now_utc, write_text

# --------------------------------------------------------------------------- #
# Hang so
# --------------------------------------------------------------------------- #

NA = "n/a"

#: Sai khac duoi nguong nay coi nhu bang nhau tuyet doi (nhieu float).
EXACT_TOL = 1e-9

#: Sai khac duoi nguong nay coi nhu "phuc hoi ve gan bang baseline".
NEAR_TOL = 5e-3

#: Nguong canh bao cho retrieval_hit_rate.
HIT_RATE_WARN = 0.8

#: (key, nhan hien thi, so chu so thap phan, thang do, dien giai ngan)
METRIC_SPECS: tuple[tuple[str, str, int, str, str], ...] = (
    (
        "samples",
        "samples",
        0,
        "count",
        "Số câu hỏi trong test set được chấm điểm.",
    ),
    (
        "retrieval_hit_rate",
        "retrieval_hit_rate",
        4,
        "0 → 1",
        "Tỉ lệ câu hỏi mà top-k retrieval lấy đúng tài liệu ground truth.",
    ),
    (
        "mean_token_f1",
        "mean_token_f1",
        4,
        "0 → 1",
        "Độ trùng khớp giữa câu trả lời và ground truth, tính F1 trên tập token.",
    ),
    (
        "judge_accuracy",
        "judge_accuracy",
        4,
        "0 → 1",
        "Tỉ lệ câu trả lời được LLM judge chấm là đúng về bản chất.",
    ),
    (
        "mean_judge_score",
        "mean_judge_score",
        4,
        "1 → 5",
        "Điểm trung bình LLM judge chấm cho từng câu trả lời.",
    ),
)

#: Cac metric dung de ket luan chat luong (bo `samples` vi no la kich thuoc mau).
QUALITY_METRIC_KEYS: tuple[str, ...] = (
    "retrieval_hit_rate",
    "mean_token_f1",
    "judge_accuracy",
    "mean_judge_score",
)


# --------------------------------------------------------------------------- #
# Helper: ep kieu & format an toan
# --------------------------------------------------------------------------- #


def _as_dict(value: Any) -> dict[str, Any]:
    """Tra ve dict an toan; moi kieu khac -> dict rong."""
    return value if isinstance(value, dict) else {}


def _as_float(value: Any) -> float | None:
    """Ep ve float; None / bool / chuoi khong parse duoc / NaN / inf -> None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value.strip())
        except (TypeError, ValueError):
            return None
    else:
        return None
    if number != number:  # NaN
        return None
    if number in (float("inf"), float("-inf")):
        return None
    return number


def _fmt_num(value: Any, digits: int = 4) -> str:
    """Format so voi `digits` chu so thap phan; khong parse duoc -> ``n/a``."""
    number = _as_float(value)
    if number is None:
        return NA
    return f"{number:.{digits}f}"


def _fmt_int(value: Any) -> str:
    """Format so nguyen; khong parse duoc -> ``n/a``."""
    number = _as_float(value)
    if number is None:
        return NA
    return str(int(round(number)))


def _fmt_text(value: Any) -> str:
    """Format text tu do; None / rong -> ``n/a``."""
    if value is None:
        return NA
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple, set)):
        items = [_fmt_text(item) for item in value]
        return ", ".join(item for item in items if item != NA) or NA
    text = str(value).strip()
    return text or NA


def _cell(value: Any) -> str:
    """Chuan hoa mot o markdown: escape `|`, bo ky tu xuong dong."""
    text = value if isinstance(value, str) else _fmt_text(value)
    text = text.replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()
    return text or NA


def _pass_fail(value: Any) -> str:
    """Bool -> ``PASS`` / ``FAIL``; khong xac dinh -> ``n/a``."""
    if value is True:
        return "PASS"
    if value is False:
        return "FAIL"
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "pass", "passed", "ok", "success"}:
            return "PASS"
        if lowered in {"false", "fail", "failed", "error"}:
            return "FAIL"
    return NA


def _md_table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    """Dung bang markdown chuan GitHub tu headers + rows."""
    width = len(headers)
    lines = [
        "| " + " | ".join(_cell(header) for header in headers) + " |",
        "| " + " | ".join(["---"] * width) + " |",
    ]
    for row in rows:
        cells = [_cell(cell) for cell in row][:width]
        cells += [NA] * (width - len(cells))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _format_delta(current: Any, baseline: Any, digits: int = 4) -> str:
    """Delta co dau + phan tram thay doi (khi baseline khac 0)."""
    current_value = _as_float(current)
    baseline_value = _as_float(baseline)
    if current_value is None or baseline_value is None:
        return NA
    diff = current_value - baseline_value
    text = f"{diff:+.{digits}f}"
    if abs(baseline_value) > EXACT_TOL:
        text += f" ({diff / abs(baseline_value) * 100:+.2f}%)"
    else:
        text += " (baseline = 0)"
    return text


def _timestamp() -> str:
    """Thoi diem sinh report, UTC, dang doc duoc."""
    try:
        return now_utc().strftime("%Y-%m-%d %H:%M:%S UTC")
    except Exception:  # pragma: no cover - now_utc chi phu thuoc stdlib
        return NA


def _checks_by_name(quality: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Map ``ten check -> payload check`` tu quality report."""
    checks = _as_dict(quality).get("checks")
    if not isinstance(checks, list):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for item in checks:
        if not isinstance(item, dict):
            continue
        name = item.get("check")
        if name is None:
            continue
        result[str(name)] = item
    return result


def _failed_check_names(quality: dict[str, Any]) -> list[str]:
    """Danh sach check FAIL; uu tien field `failed_checks`, fallback quet `checks`."""
    failed = _as_dict(quality).get("failed_checks")
    if isinstance(failed, list) and failed:
        return [str(item) for item in failed]
    return [name for name, check in _checks_by_name(quality).items() if check.get("success") is False]


def _bullets(lines: Sequence[str]) -> str:
    """Render list gach dau dong; rong -> cau mac dinh."""
    if not lines:
        return "- Không đủ dữ liệu để đưa ra nhận xét tự động."
    return "\n".join(f"- {line}" for line in lines)


def _code_list(names: Iterable[str]) -> str:
    """Noi danh sach ten check thanh chuoi inline-code, cach nhau dau phay."""
    return ", ".join(f"`{name}`" for name in names)


# --------------------------------------------------------------------------- #
# Phase 1 — cac khoi markdown
# --------------------------------------------------------------------------- #


def _format_source_table(source_summary: dict[str, Any]) -> str:
    """Bang mo ta nguon du lieu + cau hinh chay."""
    source = _as_dict(source_summary)
    rows = [
        ("source_api", _fmt_text(source.get("source_api")), "API được gọi để lấy dữ liệu thô."),
        ("query", _fmt_text(source.get("query")), "Truy vấn tìm kiếm gửi lên source API."),
        ("filter", _fmt_text(source.get("filter")), "Bộ lọc phía server (ngày xuất bản, có abstract...)."),
        ("raw_records", _fmt_int(source.get("raw_records")), "Số record thô nhận về trước khi clean."),
        ("clean_rows", _fmt_int(source.get("clean_rows")), "Số dòng còn lại sau cleaning."),
        (
            "dropped_rows",
            _fmt_int(source.get("dropped_rows")),
            "Số dòng bị loại (thiếu field / abstract quá ngắn / trùng lặp).",
        ),
        ("collection", _fmt_text(source.get("collection")), "Tên collection vector store của baseline."),
        ("embedding_model", _fmt_text(source.get("embedding_model")), "Model sinh embedding cho retrieval."),
        ("llm_provider", _fmt_text(source.get("llm_provider")), "Provider LLM dùng cho QA và judge."),
        ("llm_model", _fmt_text(source.get("llm_model")), "Model LLM cụ thể."),
        ("test_set_size", _fmt_int(source.get("test_set_size")), "Số sample trong test set đánh giá."),
    ]
    table = _md_table(["Trường", "Giá trị", "Ý nghĩa"], rows)
    generated_at = source.get("generated_at")
    if generated_at is not None:
        table += f"\n\n> Source summary được sinh lúc `{_fmt_text(generated_at)}`."
    return table


def _drop_ratio_note(source_summary: dict[str, Any]) -> str | None:
    """Câu nhận xét về tỉ lệ dữ liệu bị loại khi clean."""
    source = _as_dict(source_summary)
    raw = _as_float(source.get("raw_records"))
    dropped = _as_float(source.get("dropped_rows"))
    if raw is None or dropped is None or raw <= 0:
        return None
    ratio = dropped / raw
    verdict = (
        "tỉ lệ này cao, nên soi lại rule cleaning xem có đang vứt nhầm dữ liệu tốt không"
        if ratio >= 0.5
        else "tỉ lệ này ở mức chấp nhận được với một nguồn metadata công khai"
    )
    return f"Cleaning loại {_fmt_int(dropped)}/{_fmt_int(raw)} record ({ratio * 100:.1f}%) — {verdict}."


def _format_metric_table(metrics: dict[str, Any]) -> str:
    """Bảng metric baseline kèm cột diễn giải."""
    payload = _as_dict(metrics)
    rows = [
        (f"`{label}`", _fmt_num(payload.get(key), digits), scale, meaning)
        for key, label, digits, scale, meaning in METRIC_SPECS
    ]
    return _md_table(["Chỉ số", "Giá trị", "Thang đo", "Diễn giải"], rows)


def _format_ragas_section(metrics: dict[str, Any]) -> str:
    """Trạng thái Ragas: kết quả thật, `skipped`, hoặc `error`."""
    ragas = _as_dict(metrics).get("ragas")
    if ragas is None:
        return "Không có trường `ragas` trong metrics summary (n/a)."
    if not isinstance(ragas, dict):
        return f"Giá trị `ragas` không phải dict: `{_fmt_text(ragas)}`."
    if not ragas:
        return "Trường `ragas` rỗng — không có kết quả nào được ghi lại."
    if "skipped" in ragas:
        return f"**Ragas: SKIPPED** — {_fmt_text(ragas.get('skipped'))}"
    if "error" in ragas:
        return f"**Ragas: ERROR** — {_fmt_text(ragas.get('error'))}"
    rows = [(f"`{key}`", _fmt_num(value)) for key, value in ragas.items()]
    return "**Ragas: ĐÃ CHẠY**\n\n" + _md_table(["Ragas metric", "Giá trị"], rows)


def _format_quality_overview(quality: dict[str, Any]) -> str:
    """Dòng tóm tắt tổng thể của quality report."""
    payload = _as_dict(quality)
    failed = _failed_check_names(payload)
    if failed:
        failed_cell = _code_list(failed)
    elif _checks_by_name(payload):
        failed_cell = "không có"
    else:
        failed_cell = NA
    rows = [
        ("report_name", _fmt_text(payload.get("report_name"))),
        ("generated_at", _fmt_text(payload.get("generated_at"))),
        ("total_rows", _fmt_int(payload.get("total_rows"))),
        ("passed_checks", _fmt_int(payload.get("passed_checks"))),
        ("failed_checks", failed_cell),
        ("success_rate", _fmt_num(payload.get("success_rate"))),
        ("success", _pass_fail(payload.get("success"))),
    ]
    return _md_table(["Trường", "Giá trị"], rows)


def _format_quality_table(quality: dict[str, Any]) -> str:
    """Bảng chi tiết từng data quality check."""
    payload = _as_dict(quality)
    checks = payload.get("checks")
    if not isinstance(checks, list) or not checks:
        return "Không có check nào trong quality report (n/a)."
    rows = []
    for item in checks:
        check = _as_dict(item)
        rows.append(
            (
                f"`{_fmt_text(check.get('check'))}`",
                _pass_fail(check.get("success")),
                _fmt_text(check.get("observed")),
                _fmt_text(check.get("expected")),
                _fmt_text(check.get("details")),
            )
        )
    return _md_table(["Check", "Kết quả", "Observed", "Expected", "Chi tiết"], rows)


def _format_freshness_section(freshness: dict[str, Any]) -> str:
    """Bảng freshness + ghi chú cách đọc `age_days` âm."""
    payload = _as_dict(freshness)
    rows = [
        ("latest_published", _fmt_text(payload.get("latest_published")), "Ngày xuất bản mới nhất trong dataset."),
        ("oldest_published", _fmt_text(payload.get("oldest_published")), "Ngày xuất bản cũ nhất trong dataset."),
        ("max_age_days", _fmt_int(payload.get("max_age_days")), "Tuổi lớn nhất (ngày) so với thời điểm chạy."),
        ("min_age_days", _fmt_int(payload.get("min_age_days")), "Tuổi nhỏ nhất; ÂM = ngày xuất bản nằm ở tương lai."),
        ("median_age_days", _fmt_int(payload.get("median_age_days")), "Tuổi trung vị của dataset."),
        ("stale_rows", _fmt_int(payload.get("stale_rows")), "Số dòng có `age_days` vượt ngưỡng."),
        ("stale_ratio", _fmt_num(payload.get("stale_ratio")), "Tỉ lệ dòng stale trên tổng số dòng."),
        (
            "freshness_threshold_days",
            _fmt_int(payload.get("freshness_threshold_days")),
            "Ngưỡng tuổi tối đa cho phép (ngày).",
        ),
        ("total_rows", _fmt_int(payload.get("total_rows")), "Tổng số dòng được đo."),
        ("is_fresh", _pass_fail(payload.get("is_fresh")), "`true` khi không còn dòng nào stale."),
        ("status", _fmt_text(payload.get("status")), "Nhãn trạng thái cuối cùng: `fresh` / `stale`."),
    ]
    note = (
        "> **Đọc `age_days` cho đúng:** `age_days = run_date - published`. Giá trị **âm** nghĩa là ngày "
        "xuất bản nằm ở **tương lai** so với thời điểm chạy pipeline — đây là đặc thù metadata Crossref "
        "(nhiều bài được gắn ngày issue của số báo sắp phát hành), không phải lỗi tính toán. Ta không "
        "`abs()` và không clamp giá trị này; dòng có `age_days` âm vẫn được tính là **fresh**, vì chỉ "
        "`age_days > threshold` mới bị coi là stale."
    )
    return _md_table(["Trường", "Giá trị", "Ý nghĩa"], rows) + "\n\n" + note


def _phase1_observations(
    source_summary: dict[str, Any],
    metrics: dict[str, Any],
    quality: dict[str, Any],
    freshness: dict[str, Any],
) -> list[str]:
    """Sinh nhận xét baseline hoàn toàn từ số liệu thật."""
    notes: list[str] = []
    metrics_payload = _as_dict(metrics)
    quality_payload = _as_dict(quality)
    freshness_payload = _as_dict(freshness)

    drop_note = _drop_ratio_note(source_summary)
    if drop_note:
        notes.append(drop_note)

    samples = _as_float(metrics_payload.get("samples"))
    if samples is None:
        notes.append(
            "Không đọc được `samples` — chưa rõ test set có bao nhiêu câu, nên mọi kết luận bên dưới đều yếu."
        )
    elif samples <= 0:
        notes.append("`samples` = 0 — không có câu hỏi nào được chấm, metrics bên trên không có ý nghĩa.")
    elif samples < 10:
        notes.append(
            f"Test set chỉ có {_fmt_int(samples)} sample — mỗi câu sai kéo metric xuống "
            f"{100 / samples:.1f} điểm phần trăm, nên đọc metric như tín hiệu định hướng chứ không phải "
            "kết luận thống kê."
        )
    else:
        notes.append(
            f"Test set có {_fmt_int(samples)} sample; mỗi câu chiếm {100 / samples:.1f}% trong mọi tỉ lệ bên trên."
        )

    hit_rate = _as_float(metrics_payload.get("retrieval_hit_rate"))
    if hit_rate is None:
        notes.append("Thiếu `retrieval_hit_rate` — không đánh giá được tầng retrieval.")
    elif hit_rate < 0.5:
        notes.append(
            f"**CẢNH BÁO NẶNG:** `retrieval_hit_rate` = {hit_rate:.4f}, dưới 0.50. Quá nửa số câu hỏi không "
            "lấy về đúng tài liệu ground truth — vấn đề nằm ở tầng retrieval (embedding / top_k / nội dung "
            "`text_for_embedding`), sửa prompt LLM sẽ không cứu được."
        )
    elif hit_rate < HIT_RATE_WARN:
        notes.append(
            f"**CẢNH BÁO:** `retrieval_hit_rate` = {hit_rate:.4f} < ngưỡng {HIT_RATE_WARN:.2f}. Nên thử tăng "
            "`top_k` hoặc xem lại `text_for_embedding` trước khi chấp nhận kết quả này làm baseline."
        )
    elif hit_rate < 0.95:
        notes.append(
            f"`retrieval_hit_rate` = {hit_rate:.4f} — đạt ngưỡng {HIT_RATE_WARN:.2f} nhưng chưa tuyệt đối; "
            "phần thiếu đang là trần nhân tạo cho mọi metric phía sau."
        )
    else:
        notes.append(
            f"`retrieval_hit_rate` = {hit_rate:.4f} — tầng retrieval gần như không còn là điểm nghẽn."
        )

    token_f1 = _as_float(metrics_payload.get("mean_token_f1"))
    if token_f1 is not None:
        if token_f1 < 0.3:
            notes.append(
                f"`mean_token_f1` = {token_f1:.4f} rất thấp. Trước khi kết luận model trả lời sai, hãy kiểm tra "
                "độ dài câu trả lời: token F1 phạt nặng câu trả lời dài dòng dù nội dung đúng."
            )
        elif token_f1 < 0.6:
            notes.append(
                f"`mean_token_f1` = {token_f1:.4f} — trùng khớp từ vựng ở mức trung bình, thường do cách diễn "
                "đạt khác ground truth chứ không hẳn do sai nội dung."
            )
        else:
            notes.append(f"`mean_token_f1` = {token_f1:.4f} — câu trả lời bám sát từ vựng của ground truth.")

    judge_accuracy = _as_float(metrics_payload.get("judge_accuracy"))
    judge_score = _as_float(metrics_payload.get("mean_judge_score"))
    if judge_accuracy is not None and hit_rate is not None:
        gap = judge_accuracy - hit_rate
        if gap > 0.1:
            notes.append(
                f"`judge_accuracy` ({judge_accuracy:.4f}) cao hơn `retrieval_hit_rate` ({hit_rate:.4f}) "
                f"{gap:+.4f} — có câu trả lời đúng dù retrieval trượt đúng doc; kiểm tra xem judge có dễ dãi "
                "hoặc câu hỏi có thể trả lời bằng kiến thức chung không."
            )
        elif gap < -0.1:
            notes.append(
                f"`judge_accuracy` ({judge_accuracy:.4f}) thấp hơn `retrieval_hit_rate` ({hit_rate:.4f}) "
                f"{gap:+.4f} — retrieval lấy đúng doc nhưng bước trả lời làm hỏng; lỗi nằm ở generation/extraction."
            )
        else:
            notes.append(
                f"`judge_accuracy` ({judge_accuracy:.4f}) bám sát `retrieval_hit_rate` ({hit_rate:.4f}) — "
                "chất lượng đầu ra đang bị chi phối trực tiếp bởi chất lượng retrieval."
            )
    elif judge_accuracy is not None:
        notes.append(f"`judge_accuracy` = {judge_accuracy:.4f}.")

    if judge_score is not None and judge_score < 3.0:
        notes.append(
            f"`mean_judge_score` = {judge_score:.4f}/5 — dưới mức trung bình, judge đang đánh giá phần lớn "
            "câu trả lời là không đạt."
        )

    ragas = _as_dict(metrics_payload.get("ragas"))
    if "skipped" in ragas:
        notes.append(
            "Ragas bị bỏ qua trong lần chạy này, nên chưa có góc nhìn faithfulness / context precision."
        )
    elif "error" in ragas:
        notes.append(f"Ragas chạy lỗi: {_fmt_text(ragas.get('error'))} — coi như chưa có số liệu Ragas.")

    failed = _failed_check_names(quality_payload)
    total_rows = _fmt_int(quality_payload.get("total_rows"))
    if not _checks_by_name(quality_payload) and not failed:
        notes.append("Không đọc được danh sách check từ quality report (n/a).")
    elif failed:
        notes.append(
            "**Data quality FAIL** ở check: "
            + _code_list(failed)
            + ". Baseline này đang mang sẵn lỗi dữ liệu, mọi so sánh về sau phải nhớ điều đó."
        )
    else:
        notes.append(
            f"Toàn bộ data quality check PASS trên {total_rows} dòng — dataset đủ điều kiện làm baseline."
        )

    stale_rows = _as_float(freshness_payload.get("stale_rows"))
    threshold = freshness_payload.get("freshness_threshold_days")
    if stale_rows is None:
        notes.append("Thiếu `stale_rows` — chưa kết luận được về freshness.")
    elif stale_rows > 0:
        notes.append(
            f"Freshness: {_fmt_int(stale_rows)} dòng vượt ngưỡng {_fmt_text(threshold)} ngày "
            f"(status = `{_fmt_text(freshness_payload.get('status'))}`). Cần xem lại bộ lọc `from-pub-date` của source."
        )
    else:
        notes.append(
            f"Freshness: không dòng nào vượt ngưỡng {_fmt_text(threshold)} ngày "
            f"(status = `{_fmt_text(freshness_payload.get('status'))}`)."
        )

    min_age = _as_float(freshness_payload.get("min_age_days"))
    if min_age is not None and min_age < 0:
        notes.append(
            f"`min_age_days` = {_fmt_int(min_age)} (âm) — dataset chứa bài có ngày xuất bản ở tương lai. Đây là "
            "đặc thù metadata Crossref, không phải bug; ta giữ nguyên giá trị âm để check freshness vẫn đúng hướng."
        )

    return notes


# --------------------------------------------------------------------------- #
# Corruption report — cac khoi markdown
# --------------------------------------------------------------------------- #


def _format_comparison_table(
    baseline_metrics: dict[str, Any],
    corrupted_metrics: dict[str, Any],
    repaired_metrics: dict[str, Any],
) -> str:
    """Bảng 3 cột baseline / corrupted / repaired + 2 cột delta."""
    baseline = _as_dict(baseline_metrics)
    corrupted = _as_dict(corrupted_metrics)
    repaired = _as_dict(repaired_metrics)
    rows = []
    for key, label, digits, _scale, _meaning in METRIC_SPECS:
        rows.append(
            (
                f"`{label}`",
                _fmt_num(baseline.get(key), digits),
                _fmt_num(corrupted.get(key), digits),
                _fmt_num(repaired.get(key), digits),
                _format_delta(corrupted.get(key), baseline.get(key), digits),
                _format_delta(repaired.get(key), baseline.get(key), digits),
            )
        )
    return _md_table(
        [
            "Metric",
            "Baseline",
            "Corrupted",
            "Repaired",
            "Δ corrupted − baseline",
            "Δ repaired − baseline",
        ],
        rows,
    )


def _format_quality_comparison(
    corrupted_quality: dict[str, Any],
    repaired_quality: dict[str, Any],
) -> str:
    """Bảng so sánh từng check giữa corrupted và repaired."""
    corrupted_checks = _checks_by_name(corrupted_quality)
    repaired_checks = _checks_by_name(repaired_quality)
    names = list(corrupted_checks) + [name for name in repaired_checks if name not in corrupted_checks]
    if not names:
        return "Không có check nào trong cả hai quality report (n/a)."

    rows = []
    for name in names:
        corrupted_check = _as_dict(corrupted_checks.get(name))
        repaired_check = _as_dict(repaired_checks.get(name))
        corrupted_ok = corrupted_check.get("success")
        repaired_ok = repaired_check.get("success")
        if corrupted_ok is False and repaired_ok is True:
            verdict = "Gãy khi corrupt → repair phục hồi"
        elif corrupted_ok is False and repaired_ok is False:
            verdict = "Gãy khi corrupt → repair CHƯA phục hồi"
        elif corrupted_ok is True and repaired_ok is False:
            verdict = "Chỉ gãy ở repaired — bất thường, cần điều tra"
        elif corrupted_ok is True and repaired_ok is True:
            verdict = "Ổn ở cả hai phase"
        else:
            verdict = NA
        rows.append(
            (
                f"`{name}`",
                _pass_fail(corrupted_ok),
                _fmt_text(corrupted_check.get("observed")),
                _pass_fail(repaired_ok),
                _fmt_text(repaired_check.get("observed")),
                verdict,
            )
        )
    table = _md_table(
        ["Check", "Corrupted", "Observed (corrupted)", "Repaired", "Observed (repaired)", "Nhận xét"],
        rows,
    )
    corrupted = _as_dict(corrupted_quality)
    repaired = _as_dict(repaired_quality)
    summary = _md_table(
        ["Tổng quan", "Corrupted", "Repaired"],
        [
            ("total_rows", _fmt_int(corrupted.get("total_rows")), _fmt_int(repaired.get("total_rows"))),
            ("passed_checks", _fmt_int(corrupted.get("passed_checks")), _fmt_int(repaired.get("passed_checks"))),
            ("success_rate", _fmt_num(corrupted.get("success_rate")), _fmt_num(repaired.get("success_rate"))),
            ("success", _pass_fail(corrupted.get("success")), _pass_fail(repaired.get("success"))),
        ],
    )
    return table + "\n\n" + summary


def _format_freshness_comparison(
    corrupted_freshness: dict[str, Any],
    repaired_freshness: dict[str, Any],
) -> str:
    """Bảng so sánh freshness corrupted vs repaired."""
    corrupted = _as_dict(corrupted_freshness)
    repaired = _as_dict(repaired_freshness)
    fields: tuple[tuple[str, str], ...] = (
        ("total_rows", "int"),
        ("latest_published", "text"),
        ("oldest_published", "text"),
        ("max_age_days", "int"),
        ("min_age_days", "int"),
        ("stale_rows", "int"),
        ("stale_ratio", "num"),
        ("freshness_threshold_days", "int"),
        ("is_fresh", "flag"),
        ("status", "text"),
    )
    formatters = {"int": _fmt_int, "num": _fmt_num, "text": _fmt_text, "flag": _pass_fail}
    rows = [
        (f"`{field}`", formatters[kind](corrupted.get(field)), formatters[kind](repaired.get(field)))
        for field, kind in fields
    ]
    return _md_table(["Trường", "Corrupted", "Repaired"], rows)


def _metric_movement(
    baseline_metrics: dict[str, Any],
    other_metrics: dict[str, Any],
) -> dict[str, tuple[float, float, float]]:
    """Trả về ``{metric: (baseline, other, delta)}`` cho metric đọc được ở cả hai bên."""
    baseline = _as_dict(baseline_metrics)
    other = _as_dict(other_metrics)
    movement: dict[str, tuple[float, float, float]] = {}
    for key in QUALITY_METRIC_KEYS:
        baseline_value = _as_float(baseline.get(key))
        other_value = _as_float(other.get(key))
        if baseline_value is None or other_value is None:
            continue
        movement[key] = (baseline_value, other_value, other_value - baseline_value)
    return movement


def _corruption_observations(
    baseline_metrics: dict[str, Any],
    corrupted_metrics: dict[str, Any],
    repaired_metrics: dict[str, Any],
    corrupted_quality: dict[str, Any],
    repaired_quality: dict[str, Any],
    corrupted_freshness: dict[str, Any],
    repaired_freshness: dict[str, Any],
) -> list[str]:
    """Diễn giải kết quả corrupt / repair bằng số thật."""
    notes: list[str] = []
    total_tracked = len(QUALITY_METRIC_KEYS)

    # --- 1. Ba lan chay co so sanh duoc voi nhau khong? -------------------- #
    baseline_samples = _as_float(_as_dict(baseline_metrics).get("samples"))
    corrupted_samples = _as_float(_as_dict(corrupted_metrics).get("samples"))
    repaired_samples = _as_float(_as_dict(repaired_metrics).get("samples"))
    if None not in (baseline_samples, corrupted_samples, repaired_samples):
        if baseline_samples == corrupted_samples == repaired_samples:
            notes.append(
                f"Cả ba lần chạy đều chấm đúng {_fmt_int(baseline_samples)} sample trên cùng một test set — "
                "mọi chênh lệch bên dưới là do dữ liệu, không phải do đổi bộ câu hỏi."
            )
        else:
            notes.append(
                "**Cảnh báo so sánh:** số sample khác nhau giữa các phase (baseline "
                f"{_fmt_int(baseline_samples)}, corrupted {_fmt_int(corrupted_samples)}, repaired "
                f"{_fmt_int(repaired_samples)}) — delta bên dưới không còn là so sánh công bằng."
            )
    else:
        notes.append(
            "Không đọc đủ trường `samples` của cả ba phase — chưa khẳng định được các lần chạy là so sánh được."
        )

    # --- 2. Corruption co lam giam chat luong khong? ----------------------- #
    corrupted_movement = _metric_movement(baseline_metrics, corrupted_metrics)
    if not corrupted_movement:
        notes.append(
            "Không đọc được metric nào ở cả baseline lẫn corrupted — không kết luận được về tác động của corruption."
        )
    else:
        dropped = {key: value for key, value in corrupted_movement.items() if value[2] < -EXACT_TOL}
        improved = {key: value for key, value in corrupted_movement.items() if value[2] > EXACT_TOL}
        if dropped:
            worst_key = min(dropped, key=lambda key: dropped[key][2])
            worst_base, worst_value, worst_delta = dropped[worst_key]
            worst_pct = f" ({worst_delta / abs(worst_base) * 100:+.2f}%)" if abs(worst_base) > EXACT_TOL else ""
            detail = ", ".join(
                f"`{key}` {value[0]:.4f} → {value[1]:.4f} ({value[2]:+.4f})" for key, value in dropped.items()
            )
            notes.append(
                f"**Corruption CÓ làm giảm chất lượng:** {len(dropped)}/{len(corrupted_movement)} metric so sánh "
                f"được đi xuống — {detail}."
            )
            notes.append(
                f"Metric chịu thiệt nặng nhất là `{worst_key}`: {worst_base:.4f} → {worst_value:.4f}, tức "
                f"{worst_delta:+.4f}{worst_pct}."
            )
        else:
            notes.append(
                "**Corruption KHÔNG làm giảm metric nào** trong bộ đo hiện tại. Điều đó không có nghĩa dữ liệu vẫn "
                "sạch — hãy đối chiếu với bảng data quality bên dưới: lỗi dữ liệu có thể đã xảy ra nhưng test set "
                "chưa chạm trúng nó."
            )
        if improved:
            detail = ", ".join(f"`{key}` ({value[2]:+.4f})" for key, value in improved.items())
            notes.append(
                f"Có metric TĂNG sau khi corrupt: {detail}. Metric tăng khi dữ liệu xấu đi gần như luôn là dấu hiệu "
                "test set quá dễ hoặc metric đo nhầm thứ — đáng đánh dấu, không đáng ăn mừng."
            )
        if len(corrupted_movement) < total_tracked:
            missing = [key for key in QUALITY_METRIC_KEYS if key not in corrupted_movement]
            notes.append(
                f"Chỉ {len(corrupted_movement)}/{total_tracked} metric so sánh được baseline ↔ corrupted; thiếu số "
                "liệu ở: " + _code_list(missing) + "."
            )

    # --- 3. Repair co keo ve baseline khong? ------------------------------- #
    repaired_movement = _metric_movement(baseline_metrics, repaired_metrics)
    if not repaired_movement:
        notes.append("Không đọc được metric nào ở cả baseline lẫn repaired — chưa đánh giá được hiệu quả repair.")
    else:
        comparable = len(repaired_movement)
        exact = {key for key, value in repaired_movement.items() if abs(value[2]) <= EXACT_TOL}
        near = {key for key, value in repaired_movement.items() if EXACT_TOL < abs(value[2]) <= NEAR_TOL}
        far = {key for key, value in repaired_movement.items() if abs(value[2]) > NEAR_TOL}
        if len(exact) == comparable:
            notes.append(
                f"**Repair phục hồi TUYỆT ĐỐI:** cả {len(exact)}/{comparable} metric so sánh được đều trùng baseline "
                f"trong sai số {EXACT_TOL:g}. Đúng như kỳ vọng, vì repair dựng lại dataset từ raw records chứ không "
                "vá tay lên bản corrupted."
            )
        elif not far:
            detail = ", ".join(f"`{key}` ({repaired_movement[key][2]:+.4f})" for key in sorted(near))
            notes.append(
                f"**Repair phục hồi gần như hoàn toàn:** {len(exact)}/{comparable} metric trùng tuyệt đối, "
                f"{len(near)} metric lệch dưới ngưỡng {NEAR_TOL:g} — {detail}. Phần lệch này đến từ tính không xác "
                "định của LLM judge, không phải từ dữ liệu."
            )
        else:
            detail = ", ".join(
                f"`{key}` {repaired_movement[key][0]:.4f} → {repaired_movement[key][1]:.4f} "
                f"({repaired_movement[key][2]:+.4f})"
                for key in sorted(far)
            )
            notes.append(
                f"**Repair CHƯA về được baseline:** {len(far)}/{comparable} metric còn lệch quá {NEAR_TOL:g} — "
                f"{detail}. Cần kiểm tra bước rebuild: raw records có còn đầy đủ không, index repaired có bị trộn "
                "với collection cũ không."
            )

    # --- 4. Data quality: check nao gay, co cuu duoc khong? ---------------- #
    corrupted_checks = _checks_by_name(corrupted_quality)
    repaired_checks = _checks_by_name(repaired_quality)
    corrupted_failed = [name for name, check in corrupted_checks.items() if check.get("success") is False]
    if not corrupted_checks:
        notes.append("Không đọc được quality report của phase corrupted (n/a).")
    elif not corrupted_failed:
        notes.append(
            "Data quality: không check nào FAIL sau khi corrupt — bộ check hiện tại chưa đủ nhạy với kiểu lỗi đã "
            "tiêm vào, nên bổ sung check (ví dụ tỉ lệ summary rỗng, độ dài title tối thiểu)."
        )
    else:
        not_recovered = [
            name for name in corrupted_failed if _as_dict(repaired_checks.get(name)).get("success") is not True
        ]
        recovered = [name for name in corrupted_failed if name not in not_recovered]
        notes.append(
            f"Data quality: corruption làm gãy {len(corrupted_failed)}/{len(corrupted_checks)} check — "
            + _code_list(corrupted_failed)
            + "."
        )
        if recovered and not not_recovered:
            notes.append(
                f"Repair kéo lại được TẤT CẢ {len(recovered)} check bị gãy — dataset dựng lại từ raw trùng khớp "
                "baseline về mặt data quality."
            )
        elif recovered:
            notes.append("Repair kéo lại được: " + _code_list(recovered) + ".")
        if not_recovered:
            notes.append(
                "**Vẫn còn FAIL sau repair:** "
                + _code_list(not_recovered)
                + " — đây là nợ dữ liệu thật sự, không phải nhiễu đo đạc."
            )

    repaired_only_failed = [
        name
        for name, check in repaired_checks.items()
        if check.get("success") is False and name not in corrupted_failed
    ]
    if repaired_only_failed:
        notes.append(
            "Check chỉ FAIL ở phase repaired: "
            + _code_list(repaired_only_failed)
            + " — bất thường, vì repaired được dựng lại từ raw giống hệt baseline."
        )

    # --- 5. Freshness ------------------------------------------------------ #
    corrupted_stale = _as_float(_as_dict(corrupted_freshness).get("stale_rows"))
    repaired_stale = _as_float(_as_dict(repaired_freshness).get("stale_rows"))
    corrupted_latest = _fmt_text(_as_dict(corrupted_freshness).get("latest_published"))
    repaired_latest = _fmt_text(_as_dict(repaired_freshness).get("latest_published"))
    if corrupted_stale is None or repaired_stale is None:
        notes.append("Thiếu `stale_rows` ở ít nhất một phase — chưa so sánh được freshness.")
    else:
        delta_stale = corrupted_stale - repaired_stale
        if delta_stale > 0:
            notes.append(
                f"Freshness: corrupted có {_fmt_int(corrupted_stale)} dòng stale so với {_fmt_int(repaired_stale)} "
                f"ở repaired ({delta_stale:+.0f}) — đúng với thao tác `stale_dates` (lùi ngày xuất bản 3 năm)."
            )
        elif delta_stale < 0:
            notes.append(
                f"Freshness: corrupted lại ít dòng stale hơn repaired ({_fmt_int(corrupted_stale)} vs "
                f"{_fmt_int(repaired_stale)}) — ngược kỳ vọng, kiểm tra lại cách cập nhật `age_days` sau khi corrupt."
            )
        else:
            notes.append(
                f"Freshness: cả hai phase đều có {_fmt_int(corrupted_stale)} dòng stale — thao tác lùi ngày chưa đủ "
                "để vượt ngưỡng, hoặc ngưỡng đang quá rộng."
            )
    if corrupted_latest != repaired_latest:
        notes.append(
            f"`latest_published` lệch giữa hai phase: corrupted `{corrupted_latest}` vs repaired `{repaired_latest}` "
            "— dấu vân tay của `drop_latest_records`, tức dataset corrupted đã mất phần dữ liệu mới nhất."
        )

    return notes


def _format_artifact_evidence(report_path: Path) -> str:
    """Liệt kê artifact liên quan, suy ra từ vị trí report (không hard-code path tuyệt đối)."""
    try:
        resolved_report = Path(report_path).resolve()
        data_dir = resolved_report.parent.parent
    except Exception:  # pragma: no cover
        return "Không xác định được thư mục artifact từ `report_path` (n/a)."

    artifacts: tuple[tuple[str, Path], ...] = (
        ("Dataset baseline (nguồn đọc lại chính thức)", data_dir / "clean" / "papers_clean.json"),
        ("Dataset corrupted", data_dir / "clean" / "papers_clean_corrupted.json"),
        ("Dataset repaired", data_dir / "clean" / "papers_clean_repaired.json"),
        ("Log các thao tác corruption", data_dir / "results" / "corruption_log.json"),
        ("Test set dùng chung cho cả 3 phase", data_dir / "eval" / "test_set.json"),
        ("Metrics baseline", data_dir / "results" / "baseline_metrics.json"),
        ("Metrics corrupted", data_dir / "results" / "corrupted_metrics.json"),
        ("Metrics repaired", data_dir / "results" / "repaired_metrics.json"),
        ("Answers baseline", data_dir / "results" / "baseline_answers.json"),
        ("Answers corrupted", data_dir / "results" / "corrupted_answers.json"),
        ("Answers repaired", data_dir / "results" / "repaired_answers.json"),
        ("Data quality — corrupted", data_dir / "quality" / "corrupted.json"),
        ("Data quality — repaired", data_dir / "quality" / "repaired.json"),
        ("Freshness — corrupted", data_dir / "quality" / "freshness_report_corrupted.json"),
        ("Freshness — repaired", data_dir / "quality" / "freshness_report_repaired.json"),
        ("Report baseline", data_dir / "reports" / "phase1_report.md"),
        ("Report so sánh (chính là file này)", resolved_report),
    )

    rows = []
    for label, path in artifacts:
        try:
            shown = path.resolve().relative_to(data_dir.parent).as_posix()
        except Exception:
            shown = path.as_posix()
        if path == resolved_report:
            status = "đang ghi"
        else:
            try:
                status = "có" if path.exists() else "chưa thấy"
            except Exception:  # pragma: no cover
                status = NA
        rows.append((label, f"`{shown}`", status))
    return _md_table(["Artifact", "Đường dẫn", "Trạng thái"], rows)


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #


def generate_phase1_report(
    report_path,
    source_summary: dict[str, Any],
    metrics: dict[str, Any],
    quality: dict[str, Any],
    freshness: dict[str, Any],
) -> None:
    """Ghi markdown report cho baseline phase.

    Args:
        report_path: Đường dẫn file markdown đích (thường là ``paths.baseline_report``).
        source_summary: Dict mô tả nguồn dữ liệu + cấu hình (contract mục 5).
        metrics: Summary từ ``evaluate_pipeline`` (``samples``, ``retrieval_hit_rate``,
            ``mean_token_f1``, ``judge_accuracy``, ``mean_judge_score``, ``ragas``).
        quality: Payload từ ``run_data_quality_checks``.
        freshness: Payload từ ``build_freshness_report``.

    Hàm không return và không print; mọi trường thiếu key đều được render thành ``n/a``.
    """
    path = Path(report_path)
    source = _as_dict(source_summary)
    metrics_payload = _as_dict(metrics)
    quality_payload = _as_dict(quality)
    freshness_payload = _as_dict(freshness)

    sections = [
        "# Phase 1 — Baseline Pipeline Report",
        "",
        f"*Sinh tự động lúc {_timestamp()} bởi `src/observability/reporting.py`.*",
        "",
        "Report này chụp lại trạng thái baseline của pipeline: dữ liệu vào từ đâu, chất lượng dữ liệu sau "
        "cleaning ra sao, và pipeline RAG trả lời tốt đến mức nào. Mọi con số bên dưới đọc trực tiếp từ "
        "artifact JSON của lần chạy, không nhập tay.",
        "",
        "---",
        "",
        "## 1. Nguồn dữ liệu",
        "",
        _format_source_table(source),
        "",
        "## 2. Evaluation metrics",
        "",
        _format_metric_table(metrics_payload),
        "",
        "### 2.1 Trạng thái Ragas",
        "",
        _format_ragas_section(metrics_payload),
        "",
        "## 3. Data quality checks",
        "",
        _format_quality_overview(quality_payload),
        "",
        _format_quality_table(quality_payload),
        "",
        "## 4. Freshness",
        "",
        _format_freshness_section(freshness_payload),
        "",
        "## 5. Nhận xét",
        "",
        _bullets(_phase1_observations(source, metrics_payload, quality_payload, freshness_payload)),
        "",
    ]
    write_text(path, "\n".join(sections))


def generate_corruption_report(
    report_path,
    baseline_metrics: dict[str, Any],
    corrupted_metrics: dict[str, Any],
    repaired_metrics: dict[str, Any],
    corrupted_quality: dict[str, Any],
    repaired_quality: dict[str, Any],
    corrupted_freshness: dict[str, Any],
    repaired_freshness: dict[str, Any],
) -> None:
    """Ghi markdown report so sánh baseline / corrupted / repaired.

    Args:
        report_path: Đường dẫn file markdown đích (thường là ``paths.comparison_report``).
        baseline_metrics: Metrics summary của phase 1.
        corrupted_metrics: Metrics summary sau khi làm hỏng dữ liệu.
        repaired_metrics: Metrics summary sau khi dựng lại dataset từ raw records.
        corrupted_quality: Quality report của dataset corrupted.
        repaired_quality: Quality report của dataset repaired.
        corrupted_freshness: Freshness report của dataset corrupted.
        repaired_freshness: Freshness report của dataset repaired.

    Hàm không return và không print; mọi trường thiếu key đều được render thành ``n/a``.
    """
    path = Path(report_path)

    sections = [
        "# Corruption vs Repair — Comparison Report",
        "",
        f"*Sinh tự động lúc {_timestamp()} bởi `src/observability/reporting.py`.*",
        "",
        "Thí nghiệm: lấy dataset baseline, cố tình làm hỏng theo 6 thao tác (`drop_latest_records`, "
        "`blank_summary`, `inject_noise`, `truncate_title`, `stale_dates`, `duplicate_rows`), đo lại metric và "
        "data quality, rồi **dựng lại dataset từ raw records** và đo lần ba. Cùng một test set được dùng cho cả "
        "ba lần, nên mọi chênh lệch đều quy về chất lượng dữ liệu.",
        "",
        "---",
        "",
        "## 1. Evaluation metrics — baseline / corrupted / repaired",
        "",
        _format_comparison_table(baseline_metrics, corrupted_metrics, repaired_metrics),
        "",
        "> Delta tính theo công thức `giá_trị − baseline`, kèm % thay đổi tương đối khi baseline khác 0. "
        "Dấu `+` là tăng so với baseline, dấu `−` là giảm.",
        "",
        "## 2. Data quality — corrupted vs repaired",
        "",
        _format_quality_comparison(corrupted_quality, repaired_quality),
        "",
        "## 3. Freshness — corrupted vs repaired",
        "",
        _format_freshness_comparison(corrupted_freshness, repaired_freshness),
        "",
        "## 4. Diễn giải",
        "",
        _bullets(
            _corruption_observations(
                baseline_metrics,
                corrupted_metrics,
                repaired_metrics,
                corrupted_quality,
                repaired_quality,
                corrupted_freshness,
                repaired_freshness,
            )
        ),
        "",
        "## 5. Bằng chứng artifact",
        "",
        _format_artifact_evidence(path),
        "",
    ]
    write_text(path, "\n".join(sections))
