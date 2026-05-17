def convert_score10_to_gpa4(score10_avg):
    """
    Quy đổi điểm trung bình hệ 10 sang GPA hệ 4 theo bảng bậc thang
    cho luồng định hướng/xét chuyên ngành.
    """
    try:
        score = float(score10_avg)
    except (TypeError, ValueError):
        return 0.0

    if score >= 8.5:
        return 4.0
    if score >= 8.0:
        return 3.5
    if score >= 7.0:
        return 3.0
    if score >= 6.5:
        return 2.5
    if score >= 5.5:
        return 2.0
    if score >= 5.0:
        return 1.5
    return 0.0


def convert_score10_to_gpa4_linear(score10_avg):
    """
    Quy đổi tuyến tính hệ 10 -> hệ 4 (dùng cho scoring nội bộ của AI).
    """
    try:
        score = float(score10_avg)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(4.0, score / 2.5))
