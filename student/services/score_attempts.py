from collections import defaultdict


def _clamp_score10(value):
    try:
        score = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(10.0, score))


def _attempt_sort_key(record, score_total_func):
    score10 = _clamp_score10(
        score_total_func(getattr(record, "process_score", None), getattr(record, "final_exam_score", None))
    )
    score_key = float(score10) if score10 is not None else -1.0
    updated_at = getattr(record, "updated_at", None)
    updated_key = float(updated_at.timestamp()) if updated_at else 0.0
    record_id = int(getattr(record, "id", 0) or 0)
    # Retake rule: choose highest score10; tie-break by newer updated_at then larger id.
    return (score_key, updated_key, record_id)


def select_best_attempts_by_subject(rows, score_total_func):
    grouped_attempts = defaultdict(list)
    for record in rows:
        section = getattr(record, "section", None)
        subject = getattr(section, "subject", None)
        subject_id = int(getattr(subject, "id", 0) or 0)
        if subject_id <= 0:
            continue
        grouped_attempts[subject_id].append(record)

    selected = {}
    for subject_id, attempts in grouped_attempts.items():
        selected[subject_id] = max(attempts, key=lambda item: _attempt_sort_key(item, score_total_func))
    return selected, grouped_attempts

