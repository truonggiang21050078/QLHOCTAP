import re
import unicodedata
from collections import defaultdict

from adminpanel.models import ScoreRecord

from student.constants.major_ai_mapping import (
    FIT_LABEL_RULES,
    FOUNDATION_DATA_MIN_VALID_CREDITS,
    FOUNDATION_DATA_MIN_VALID_SUBJECTS,
    MAJOR_AI_ORDER,
    MAJOR_SUBJECT_MAPPING,
    NO_DATA_LABEL,
)
from student.services.gpa_conversion import convert_score10_to_gpa4_linear
from student.services.score_attempts import select_best_attempts_by_subject

SUBJECT_CODE_PATTERN = re.compile(r"^[A-Z][A-Z0-9.]*\d+[A-Z0-9.]*$")


def _normalize_text(value):
    text = str(value or "").strip().lower()
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"\s+", " ", text)
    return text


def _clamp_score10(value):
    try:
        score = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(10.0, score))


def _is_subject_code(value):
    text = str(value or "").strip().upper()
    if not text or " " in text:
        return False
    return bool(SUBJECT_CODE_PATTERN.match(text))


def _iter_mapping_entries(raw_value):
    if isinstance(raw_value, dict):
        return [str(key or "").strip() for key in raw_value.keys()]
    if isinstance(raw_value, (list, tuple, set)):
        return [str(item or "").strip() for item in raw_value]
    return []


def _build_visual_points(score_ratio, coverage_ratio, major_index):
    # Rule-based polygon shape: score drives size, coverage drives skew.
    size = max(0.30, min(1.0, 0.40 + score_ratio * 0.55))
    skew = max(-0.10, min(0.10, (coverage_ratio - 0.5) * 0.25))
    base = [(50, 12), (82, 34), (68, 80), (32, 80), (18, 34)]
    jitter = [0, 2, -1, 1, -2]
    points = []
    for idx, (x0, y0) in enumerate(base):
        x = 50 + (x0 - 50) * size + skew * 22 + jitter[(idx + major_index) % 5]
        y = 50 + (y0 - 50) * size - skew * 14 + jitter[(idx + major_index + 2) % 5]
        x = max(8, min(92, x))
        y = max(8, min(92, y))
        points.append(f"{int(round(x))},{int(round(y))}")
    return " ".join(points)


def _badge_class_by_label(label):
    mapping = {
        "Phù hợp": "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300",
        "Tiềm năng": "bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300",
        "Cân nhắc": "bg-slate-100 text-slate-700 dark:bg-slate-700/50 dark:text-slate-200",
        NO_DATA_LABEL: "bg-slate-100 text-slate-700 dark:bg-slate-700/50 dark:text-slate-200",
    }
    return mapping.get(str(label or ""), mapping["Cân nhắc"])


def get_fit_label(fit_percent, status=None):
    if str(status or "").strip().lower() == "no_data" or fit_percent is None:
        return NO_DATA_LABEL
    try:
        percent = float(fit_percent)
    except (TypeError, ValueError):
        return NO_DATA_LABEL
    for rule in FIT_LABEL_RULES:
        if percent >= float(rule.get("min", 0)):
            return str(rule.get("label") or NO_DATA_LABEL)
    return NO_DATA_LABEL


def build_major_ai_recommendations(student, score_total_func, foundation_data_ready=None, debug_mode=False):
    # Migration-safe matching:
    # - Primary: subject_code (ổn định, ít lệch dữ liệu).
    # - Fallback tạm thời: tên môn normalize để tương thích dữ liệu cũ.
    subject_code_to_majors = defaultdict(set)
    subject_name_fallback_to_majors = defaultdict(set)
    major_total_subjects = {}
    for major_key in MAJOR_AI_ORDER:
        major_cfg = MAJOR_SUBJECT_MAPPING[major_key]
        subject_entries = _iter_mapping_entries(major_cfg.get("subjects"))
        legacy_name_entries = _iter_mapping_entries(major_cfg.get("legacy_subject_names"))

        major_subject_codes = set()
        major_subject_name_fallbacks = set()

        for entry in subject_entries:
            if not entry:
                continue
            if _is_subject_code(entry):
                major_subject_codes.add(str(entry).strip().upper())
            else:
                normalized_name = _normalize_text(entry)
                if normalized_name:
                    major_subject_name_fallbacks.add(normalized_name)

        for legacy_name in legacy_name_entries:
            normalized_name = _normalize_text(legacy_name)
            if normalized_name:
                major_subject_name_fallbacks.add(normalized_name)

        # Coverage denominator ưu tiên theo số subject_code chuẩn của ngành.
        # Nếu chưa có code (legacy), fallback theo số tên môn đã cấu hình.
        major_total_subjects[major_key] = (
            len(major_subject_codes) if major_subject_codes else len(major_subject_name_fallbacks)
        )

        for subject_code in major_subject_codes:
            subject_code_to_majors[subject_code].add(major_key)
        for normalized_name in major_subject_name_fallbacks:
            subject_name_fallback_to_majors[normalized_name].add(major_key)

    debug = {
        "total_score_records": 0,
        "unique_subject_records": 0,
        "valid_scored_subjects": 0,
        "mapped_subjects_for_ai": 0,
        "matched_by_code_count": 0,
        "matched_by_name_fallback_count": 0,
        "matched_by_code_subject_codes": [],
        "matched_by_name_subject_names": [],
        "matched_by_name_fallback_subjects": [],
        "not_matched_by_code_subjects": [],
        "unmatched_subjects": [],
        "per_major_match_stats": [],
        "excluded_reason_counts": {
            "old_attempt": 0,
            "missing_subject": 0,
            "missing_score": 0,
            "invalid_credits": 0,
            "not_in_mapping": 0,
            "matched_by_name_fallback": 0,
        },
        "excluded_subjects": [],
    }
    debug_subject_codes_by_code = set()
    debug_subject_names_by_fallback = set()
    per_major_debug_internal = {
        major_key: {
            "major_key": major_key,
            "major_name": str((MAJOR_SUBJECT_MAPPING.get(major_key) or {}).get("label") or ""),
            "matched_by_code_count": 0,
            "matched_by_name_fallback_count": 0,
            "matched_by_code_subject_codes": set(),
            "matched_by_name_subject_names": set(),
        }
        for major_key in MAJOR_AI_ORDER
    }

    if not student:
        cards = []
        for major_key in MAJOR_AI_ORDER:
            major_cfg = MAJOR_SUBJECT_MAPPING[major_key]
            cards.append(
                {
                    "major_key": major_key,
                    "major_name": major_cfg["label"],
                    "status": "no_data",
                    "fit_label": NO_DATA_LABEL,
                    "fit_percent": None,
                    "fit_badge_class": _badge_class_by_label(NO_DATA_LABEL),
                    "gpa_summary": "GPA môn cơ sở: -- / 4.0",
                    "short_reason": "Chưa đủ dữ liệu điểm theo nhóm chuyên ngành để đưa ra gợi ý chính xác.",
                    "matched_subjects": [],
                    "matched_subject_count": 0,
                    "matched_credits_sum": 0,
                    "credits_average_gpa": None,
                    "score_ratio": None,
                    "radar_data": None,
                    "visual_points": None,
                    "icon": major_cfg.get("icon") or "school",
                    "action_url": "#",
                }
            )
        return {
            "has_major_orientation_data": False,
            "status_text": NO_DATA_LABEL,
            "cards": cards,
            "debug": (debug if debug_mode else {}),
        }

    rows = list(
        ScoreRecord.objects.filter(student=student)
        .select_related("section", "section__subject")
        .order_by("section__subject_id", "-updated_at", "-id")
    )
    debug["total_score_records"] = len(rows)

    latest_subject_rows = []
    selected_attempts, grouped_attempts = select_best_attempts_by_subject(rows, score_total_func)
    debug["unique_subject_records"] = len(grouped_attempts)

    for subject_id, attempts in grouped_attempts.items():
        selected_record = selected_attempts.get(subject_id)
        for attempt in attempts:
            if selected_record is not None and int(getattr(attempt, "id", 0) or 0) == int(getattr(selected_record, "id", 0) or 0):
                continue
            debug["excluded_reason_counts"]["old_attempt"] += 1

        record = selected_record
        subject = getattr(getattr(record, "section", None), "subject", None)
        total_score_10 = _clamp_score10(score_total_func(record.process_score, record.final_exam_score))
        if total_score_10 is None:
            debug["excluded_reason_counts"]["missing_score"] += 1
            debug["excluded_subjects"].append(
                {
                    "subject_code": str(getattr(subject, "subject_code", "") or ""),
                    "subject_name": str(getattr(subject, "subject_name", "") or ""),
                    "reason": "missing_score",
                }
            )
            continue

        credits = int(getattr(subject, "credits", 0) or 0)
        if credits <= 0:
            debug["excluded_reason_counts"]["invalid_credits"] += 1
            debug["excluded_subjects"].append(
                {
                    "subject_code": str(getattr(subject, "subject_code", "") or ""),
                    "subject_name": str(getattr(subject, "subject_name", "") or ""),
                    "reason": "invalid_credits",
                }
            )
            continue

        debug["valid_scored_subjects"] += 1
        subject_code = str(getattr(subject, "subject_code", "") or "").strip().upper()
        norm_subject_name = _normalize_text(getattr(subject, "subject_name", ""))

        matched_major_keys = set()
        matched_by_name_fallback = False
        if subject_code and subject_code in subject_code_to_majors:
            matched_major_keys = set(subject_code_to_majors.get(subject_code) or set())
        elif norm_subject_name in subject_name_fallback_to_majors:
            matched_major_keys = set(subject_name_fallback_to_majors.get(norm_subject_name) or set())
            matched_by_name_fallback = True

        if not matched_major_keys:
            debug["excluded_reason_counts"]["not_in_mapping"] += 1
            unmatched_row = {
                "subject_code": subject_code,
                "subject_name": str(getattr(subject, "subject_name", "") or ""),
                "reason": "not_in_mapping",
            }
            debug["excluded_subjects"].append(unmatched_row)
            debug["not_matched_by_code_subjects"].append(
                {
                    "subject_code": subject_code,
                    "subject_name": str(getattr(subject, "subject_name", "") or ""),
                    "reason": "code_and_name_not_found",
                }
            )
            debug["unmatched_subjects"].append(unmatched_row)
            continue

        if matched_by_name_fallback:
            debug["excluded_reason_counts"]["matched_by_name_fallback"] += 1
            debug["matched_by_name_fallback_count"] += 1
            fallback_subject_name = str(getattr(subject, "subject_name", "") or "")
            debug_subject_names_by_fallback.add(fallback_subject_name)
            debug["matched_by_name_fallback_subjects"].append(
                {
                    "subject_code": subject_code,
                    "subject_name": fallback_subject_name,
                    "matched_major_keys": sorted(matched_major_keys),
                }
            )
            debug["not_matched_by_code_subjects"].append(
                {
                    "subject_code": subject_code,
                    "subject_name": fallback_subject_name,
                    "reason": "code_not_found_fallback_name",
                }
            )
            for major_key in matched_major_keys:
                stats = per_major_debug_internal.get(major_key)
                if not stats:
                    continue
                stats["matched_by_name_fallback_count"] += 1
                stats["matched_by_name_subject_names"].add(fallback_subject_name)
        else:
            debug["matched_by_code_count"] += 1
            if subject_code:
                debug_subject_codes_by_code.add(subject_code)
            for major_key in matched_major_keys:
                stats = per_major_debug_internal.get(major_key)
                if not stats:
                    continue
                stats["matched_by_code_count"] += 1
                if subject_code:
                    stats["matched_by_code_subject_codes"].add(subject_code)

        debug["mapped_subjects_for_ai"] += 1
        total_score_10 = float(total_score_10)
        # Dual-mode: AI dùng GPA raw tuyến tính để giữ độ phân giải score/ranking.
        gpa_4 = float(convert_score10_to_gpa4_linear(total_score_10))
        latest_subject_rows.append(
            {
                "subject_code": subject_code,
                "subject_name": str(getattr(subject, "subject_name", "") or ""),
                "matched_major_keys": list(matched_major_keys),
                "credits": credits,
                "score_10": total_score_10,
                "gpa_4": gpa_4,
            }
        )

    if foundation_data_ready is None:
        valid_subject_count = len(latest_subject_rows)
        valid_credit_sum = sum(int(item.get("credits") or 0) for item in latest_subject_rows)
        has_major_orientation_data = bool(
            valid_subject_count >= int(FOUNDATION_DATA_MIN_VALID_SUBJECTS)
            or valid_credit_sum >= int(FOUNDATION_DATA_MIN_VALID_CREDITS)
        )
    else:
        has_major_orientation_data = bool(foundation_data_ready)
    cards = []

    for index, major_key in enumerate(MAJOR_AI_ORDER):
        major_cfg = MAJOR_SUBJECT_MAPPING[major_key]
        major_label = str(major_cfg.get("label") or "")
        matched_subjects = []
        credits_gpa_numerator = 0.0
        matched_credits_sum = 0
        matched_subject_count = 0

        for item in latest_subject_rows:
            subject_major_keys = set(item.get("matched_major_keys") or [])
            if major_key not in subject_major_keys:
                continue
            credits = int(item.get("credits") or 0)
            if credits <= 0:
                continue
            credits_gpa_numerator += float(item["gpa_4"]) * credits
            matched_credits_sum += credits
            matched_subject_count += 1
            matched_subjects.append(
                {
                    "code": item["subject_code"],
                    "name": item["subject_name"],
                    "gpa": round(float(item["gpa_4"]), 2),
                    "credits": credits,
                }
            )

        if not has_major_orientation_data or not matched_subjects:
            description = (
                "Chưa đủ dữ liệu điểm theo nhóm chuyên ngành để đưa ra gợi ý chính xác."
                if not has_major_orientation_data
                else "Chưa có đủ môn liên quan trong dữ liệu hiện tại cho chuyên ngành này."
            )
            cards.append(
                {
                    "major_key": major_key,
                    "major_name": major_label,
                    "status": "no_data",
                    "fit_label": NO_DATA_LABEL,
                    "fit_percent": None,
                    "fit_badge_class": _badge_class_by_label(NO_DATA_LABEL),
                    "gpa_summary": "GPA môn cơ sở: -- / 4.0",
                    "short_reason": description,
                    "matched_subjects": [],
                    "matched_subject_count": 0,
                    "matched_credits_sum": 0,
                    "credits_average_gpa": None,
                    "score_ratio": None,
                    "radar_data": None,
                    "visual_points": None,
                    "icon": major_cfg.get("icon") or "school",
                    "action_url": "#",
                }
            )
            continue

        # Credits-based GPA for major:
        # GPA_ngành = Σ(gpa4_môn * tín_chỉ) / Σ(tín_chỉ)
        credits_average_gpa = (credits_gpa_numerator / matched_credits_sum) if matched_credits_sum > 0 else 0.0
        # Coverage giữ theo số môn: số môn đã học / tổng môn trong mapping ngành.
        major_total_subject_count = int(major_total_subjects.get(major_key) or 0)
        coverage_ratio = (matched_subject_count / major_total_subject_count) if major_total_subject_count > 0 else 0.0
        coverage_ratio = max(0.0, min(1.0, coverage_ratio))
        # Công thức tổng ngành:
        # score_ngành = 0.7 * (GPA_ngành/4.0) + 0.3 * Coverage
        score_ratio = 0.7 * (float(credits_average_gpa) / 4.0) + 0.3 * coverage_ratio
        score_ratio = max(0.0, min(1.0, score_ratio))
        fit_percent = int(round(score_ratio * 100))
        fit_label = get_fit_label(fit_percent, status="ok")
        fit_badge_class = _badge_class_by_label(fit_label)

        top_subjects = sorted(matched_subjects, key=lambda row: (-int(row["credits"]), -float(row["gpa"]), row["name"]))[:3]
        if top_subjects:
            top_names = ", ".join(item["name"] for item in top_subjects)
            description = f"Phù hợp dựa trên kết quả tốt ở: {top_names}."
        else:
            description = "Phân tích dựa trên các môn đã có điểm liên quan đến chuyên ngành."

        cards.append(
            {
                "major_key": major_key,
                "major_name": major_label,
                "status": "ok",
                "fit_label": fit_label,
                "fit_percent": fit_percent,
                "fit_badge_class": fit_badge_class,
                "gpa_summary": f"GPA môn cơ sở: {credits_average_gpa:.2f} / 4.0",
                "short_reason": description,
                "matched_subjects": matched_subjects,
                "matched_subject_count": matched_subject_count,
                "matched_credits_sum": matched_credits_sum,
                "credits_average_gpa": round(credits_average_gpa, 2),
                "score_ratio": round(score_ratio, 4),
                "radar_data": {
                    "score_ratio": round(score_ratio, 4),
                    "coverage_ratio": round(coverage_ratio, 4),
                    "matched_credits_sum": matched_credits_sum,
                    "major_total_subject_count": major_total_subject_count,
                },
                "visual_points": _build_visual_points(score_ratio, coverage_ratio, index),
                "icon": major_cfg.get("icon") or "school",
                "action_url": "#",
            }
        )

    major_order_index = {major_key: index for index, major_key in enumerate(MAJOR_AI_ORDER)}
    cards.sort(
        key=lambda item: (
            0 if str(item.get("status") or "") == "ok" else 1,
            -int(item.get("fit_percent") or 0),
            -float(item.get("score_ratio") or 0.0),
            -float(item.get("credits_average_gpa") or 0.0),
            int(major_order_index.get(str(item.get("major_key") or ""), 10**6)),
        )
    )

    debug["matched_by_code_subject_codes"] = sorted(debug_subject_codes_by_code)
    debug["matched_by_name_subject_names"] = sorted(debug_subject_names_by_fallback)
    per_major_stats = []
    for major_key in MAJOR_AI_ORDER:
        stats = per_major_debug_internal.get(major_key)
        if not stats:
            continue
        per_major_stats.append(
            {
                "major_key": major_key,
                "major_name": stats["major_name"],
                "matched_by_code_count": int(stats["matched_by_code_count"] or 0),
                "matched_by_name_fallback_count": int(stats["matched_by_name_fallback_count"] or 0),
                "matched_by_code_subject_codes": sorted(stats["matched_by_code_subject_codes"]),
                "matched_by_name_subject_names": sorted(stats["matched_by_name_subject_names"]),
            }
        )
    debug["per_major_match_stats"] = per_major_stats

    status_text = "Đã có dữ liệu phân tích" if any(item.get("status") == "ok" for item in cards) else NO_DATA_LABEL
    return {
        "has_major_orientation_data": bool(has_major_orientation_data),
        "status_text": status_text,
        "cards": cards,
        "debug": (debug if debug_mode else {}),
    }
