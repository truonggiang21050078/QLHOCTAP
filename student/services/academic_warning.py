def warning_thresholds_from_values(level_3=1.0, level_2=1.5, level_1=2.0):
    try:
        lv3 = float(level_3 or 1.0)
    except (TypeError, ValueError):
        lv3 = 1.0
    try:
        lv2 = float(level_2 or 1.5)
    except (TypeError, ValueError):
        lv2 = 1.5
    try:
        lv1 = float(level_1 or 2.0)
    except (TypeError, ValueError):
        lv1 = 2.0

    ordered = sorted([lv3, lv2, lv1])
    return {"lv3": ordered[0], "lv2": ordered[1], "lv1": ordered[2]}


def warning_level_from_cumulative_gpa(cumulative_gpa, thresholds):
    gpa = float(cumulative_gpa or 0)
    lv3 = float((thresholds or {}).get("lv3", 1.0))
    lv2 = float((thresholds or {}).get("lv2", 1.5))
    lv1 = float((thresholds or {}).get("lv1", 2.0))

    if gpa < lv3:
        return 3, "Nguy hiểm học vụ"
    if gpa < lv2:
        return 2, "Nguy cơ học vụ"
    if gpa < lv1:
        return 1, "Cần theo dõi"
    return 0, "An toàn / Bình thường"


def normalize_warning_summary(
    cumulative_gpa,
    thresholds,
    failed_courses=0,
    failed_credits=0,
    has_enough_data=True,
):
    gpa = float(cumulative_gpa or 0)
    failed_courses_value = int(failed_courses or 0)
    failed_credits_value = int(failed_credits or 0)
    has_enough_data_value = bool(has_enough_data)

    lv3 = float((thresholds or {}).get("lv3", 1.0))
    lv2 = float((thresholds or {}).get("lv2", 1.5))
    lv1 = float((thresholds or {}).get("lv1", 2.0))

    if not has_enough_data_value:
        return {
            "warning_level": 0,
            "warning_label": "Chưa đủ dữ liệu đánh giá học vụ",
            "warning_title": "Chưa đủ dữ liệu đánh giá học vụ",
            "warning_message": "Chưa đủ dữ liệu đánh giá học vụ",
            "warning_reasons": [],
            "warning_basis": {
                "cumulative_gpa": gpa,
                "failed_courses": failed_courses_value,
                "failed_credits": failed_credits_value,
                "thresholds": {"lv3": lv3, "lv2": lv2, "lv1": lv1},
            },
            "has_enough_data": False,
        }

    warning_level, warning_label = warning_level_from_cumulative_gpa(gpa, thresholds)
    if warning_level <= 0 and failed_courses_value > 0:
        warning_level, warning_label = 1, "Cần theo dõi"

    warning_reasons = []
    if gpa < lv1:
        warning_reasons.append(
            {
                "key": "gpa_low",
                "title": "GPA tích lũy thấp",
                "description": "GPA tích lũy hiện tại dưới ngưỡng cảnh báo học vụ.",
            }
        )
    if failed_courses_value > 0:
        warning_reasons.append(
            {
                "key": "failed_courses",
                "title": "Có môn học chưa đạt",
                "description": "Sinh viên có học phần chưa đạt cần ưu tiên học lại.",
            }
        )
    if failed_credits_value > 0:
        warning_reasons.append(
            {
                "key": "failed_credits",
                "title": "Tín chỉ nợ",
                "description": "Sinh viên còn tín chỉ chưa hoàn thành.",
            }
        )

    if warning_level > 0 and not warning_reasons:
        warning_reasons.append(
            {
                "key": "gpa_low",
                "title": "GPA tích lũy thấp",
                "description": "GPA tích lũy hiện tại dưới ngưỡng cảnh báo học vụ.",
            }
        )

    warning_message = "Bạn hiện không có cảnh báo học vụ."
    if warning_level > 0:
        warning_message = "Hệ thống ghi nhận cảnh báo học vụ, vui lòng xem nguyên nhân để có kế hoạch cải thiện."

    return {
        "warning_level": int(warning_level),
        "warning_label": warning_label,
        "warning_title": warning_label,
        "warning_message": warning_message,
        "warning_reasons": warning_reasons,
        "warning_basis": {
            "cumulative_gpa": gpa,
            "failed_courses": failed_courses_value,
            "failed_credits": failed_credits_value,
            "thresholds": {"lv3": lv3, "lv2": lv2, "lv1": lv1},
        },
        "has_enough_data": True,
    }


def warning_summary(cumulative_gpa, thresholds, failed_courses=0, failed_credits=0):
    return normalize_warning_summary(
        cumulative_gpa=cumulative_gpa,
        thresholds=thresholds,
        failed_courses=failed_courses,
        failed_credits=failed_credits,
        has_enough_data=True,
    )


def warning_bucket_from_level(level):
    lv = int(level or 0)
    if lv >= 3:
        return "danger"
    if lv == 2:
        return "risk"
    if lv == 1:
        return "watch"
    return "normal"
