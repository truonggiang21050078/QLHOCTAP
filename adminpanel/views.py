import json
import csv
import io
import logging
import re
import unicodedata
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from datetime import date, datetime, time
from functools import wraps

from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.paginator import Paginator
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, connection, transaction
from django.db.utils import OperationalError, ProgrammingError
from django.db.models import F, Max, Q
from django.http import JsonResponse, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .forms import MajorSelectionPeriodForm
from .models import (
    AcademicYearCatalog,
    ExamSchedule,
    GeneralSetting,
    GradeReviewRequest,
    MajorSelectionPeriod,
    MajorSelectionPublishedMajorSnapshot,
    MajorSelectionQuota,
    OpenCourseSection,
    OpenCourseRegistrationLimit,
    OpenCourseSession,
    SchedulePublication,
    ScheduleSessionHistory,
    ScoreRecord,
    Student,
    Subject,
    TrainingProgram,
    TrainingProgramHistory,
    TrainingProgramCourse,
    TrainingProgramElectiveGroup,
    TrainingProgramMandatoryGroup,
)
from student.models import (
    MajorOrientationPreference,
    SubjectRegistration,
    SubjectRegistrationItem,
    SubjectRegistrationWishlist,
)
from student.services.academic_warning import (
    normalize_warning_summary,
    warning_bucket_from_level,
    warning_summary,
    warning_thresholds_from_values,
)
from webs.models import Student as WebStudent

DEFAULT_MAX_REGISTRATION_CREDITS = 19
logger = logging.getLogger(__name__)


def _format_int_with_dots(value):
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        number = 0
    return f"{number:,}".replace(",", ".")


def _resolve_previous_term(academic_year, semester):
    normalized_year = _normalize_academic_year(academic_year)
    try:
        normalized_semester = int(semester or 0)
    except (TypeError, ValueError):
        normalized_semester = 0

    if normalized_semester == 3:
        return normalized_year, 2
    if normalized_semester == 2:
        return normalized_year, 1

    match = re.fullmatch(r"(\d{4})-(\d{4})", normalized_year or "")
    if not match:
        return normalized_year, 3

    previous_start_year = int(match.group(1)) - 1
    return f"{previous_start_year}-{previous_start_year + 1}", 3


def _warning_rate_by_term(academic_year, semester, thresholds):
    normalized_year = _normalize_academic_year(academic_year)
    try:
        normalized_semester = int(semester or 0)
    except (TypeError, ValueError):
        normalized_semester = 0

    if not normalized_year or normalized_semester <= 0:
        return 0.0

    records_qs = (
        ScoreRecord.objects.filter(
            section__academic_year=normalized_year,
            section__semester=normalized_semester,
        )
        .select_related("section", "section__subject")
        .order_by("student_id", "section__subject_id", "-updated_at", "-id")
    )

    latest_by_student_subject = {}
    for record in records_qs:
        total_score = _score_total(record.process_score, record.final_exam_score)
        if total_score is None:
            continue
        subject_id = int(getattr(record.section, "subject_id", 0) or 0)
        if subject_id <= 0:
            continue
        key = (int(record.student_id), subject_id)
        if key in latest_by_student_subject:
            continue
        credits = int(getattr(record.section.subject, "credits", 0) or 0)
        if credits <= 0:
            continue
        latest_by_student_subject[key] = {"score": float(total_score), "credits": credits}

    if not latest_by_student_subject:
        return 0.0

    student_aggregate = defaultdict(lambda: {"weighted_score": 0.0, "credits": 0})
    for (student_id, _subject_id), item in latest_by_student_subject.items():
        credits = int(item.get("credits") or 0)
        score = float(item.get("score") or 0)
        if credits <= 0:
            continue
        student_aggregate[student_id]["weighted_score"] += score * credits
        student_aggregate[student_id]["credits"] += credits

    warning_students = 0
    total_students_in_term = 0
    failed_subjects_by_student = defaultdict(int)
    for (student_id, _subject_id), item in latest_by_student_subject.items():
        score_value = float(item.get("score") or 0)
        if score_value < 4.0:
            failed_subjects_by_student[int(student_id)] += 1

    for student_id, item in student_aggregate.items():
        credits = int(item.get("credits") or 0)
        if credits <= 0:
            continue
        total_students_in_term += 1
        gpa_value = float(item.get("weighted_score") or 0) / credits
        summary = warning_summary(
            cumulative_gpa=gpa_value,
            thresholds=thresholds,
            failed_courses=int(failed_subjects_by_student.get(int(student_id), 0) or 0),
            failed_credits=0,
        )
        if int(summary.get("warning_level") or 0) > 0:
            warning_students += 1

    if total_students_in_term <= 0:
        return 0.0
    return (warning_students * 100) / total_students_in_term


def _build_failed_subject_count_by_student(student_ids):
    normalized_ids = {int(item or 0) for item in (student_ids or []) if int(item or 0) > 0}
    if not normalized_ids:
        return {}, set()

    records_qs = (
        ScoreRecord.objects.filter(student_id__in=normalized_ids)
        .select_related("section", "section__subject")
        .order_by("student_id", "section__subject_id", "-updated_at", "-id")
    )

    latest_by_student_subject = {}
    for record in records_qs:
        student_id = int(getattr(record, "student_id", 0) or 0)
        subject_id = int(getattr(getattr(record, "section", None), "subject_id", 0) or 0)
        if student_id <= 0 or subject_id <= 0:
            continue
        key = (student_id, subject_id)
        if key in latest_by_student_subject:
            continue
        total_score = _score_total(getattr(record, "process_score", None), getattr(record, "final_exam_score", None))
        if total_score is None:
            continue
        latest_by_student_subject[key] = float(total_score)

    failed_subject_ids_by_student = defaultdict(set)
    scored_student_ids = set()
    for (student_id, subject_id), total_score in latest_by_student_subject.items():
        scored_student_ids.add(int(student_id))
        if float(total_score) < 4.0:
            failed_subject_ids_by_student[int(student_id)].add(int(subject_id))

    failed_count_by_student = {
        int(student_id): len(subject_ids)
        for student_id, subject_ids in failed_subject_ids_by_student.items()
    }
    return failed_count_by_student, scored_student_ids


def _cohort_label_from_student(student):
    class_text = str(getattr(student, "class_name", "") or "").strip().upper()
    if class_text:
        return class_text

    return "Khác"


def _humanize_time_ago(dt_value, now_value=None):
    if not dt_value:
        return "--"
    now_point = now_value or timezone.now()
    delta_seconds = max(int((now_point - dt_value).total_seconds()), 0)
    if delta_seconds < 60:
        return "vừa xong"
    minutes = delta_seconds // 60
    if minutes < 60:
        return f"{minutes} phút trước"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} giờ trước"
    days = hours // 24
    if days < 30:
        return f"{days} ngày trước"
    months = days // 30
    return f"{months} tháng trước"


def _build_training_completion_75_stats(students):
    student_rows = list(students or [])
    default_required_credits = 163
    if not student_rows:
        return {
            "total_students": 0,
            "total_students_considered": 0,
            "qualified_students_count": 0,
            "qualified_students_percent": 0.0,
            "total_completed_credits": 0,
            "total_required_credits": 0,
            "progress_percent": 0.0,
        }

    def _normalize_major_key(text):
        value = re.sub(r"\s+", " ", str(text or "").strip()).lower()
        if not value:
            return ""
        value = value.replace("&", " va ")
        value = unicodedata.normalize("NFKD", value)
        value = "".join(ch for ch in value if not unicodedata.combining(ch))
        return re.sub(r"\s+", " ", value).strip()

    published_programs = list(TrainingProgram.objects.filter(is_published=True).order_by("-updated_at", "-id"))
    programs_by_major = defaultdict(list)
    programs_by_major_normalized = defaultdict(list)
    for program in published_programs:
        major_key = str(getattr(program, "major", "") or "").strip().lower()
        normalized_key = _normalize_major_key(getattr(program, "major", ""))
        if major_key:
            programs_by_major[major_key].append(program)
        if normalized_key:
            programs_by_major_normalized[normalized_key].append(program)

    student_program_by_id = {}
    program_ids = set()
    for student in student_rows:
        major_raw = str(getattr(student, "major", "") or "").strip()
        major_key = major_raw.lower()
        if not major_key:
            continue
        major_programs = programs_by_major.get(major_key) or programs_by_major_normalized.get(_normalize_major_key(major_raw)) or []
        if not major_programs:
            continue
        selected_program = major_programs[0]
        cohort_hints = _extract_student_cohort_hints(getattr(student, "student_code", ""), getattr(student, "class_name", ""))
        for hint in cohort_hints:
            matched_program = next(
                (
                    item for item in major_programs
                    if str(getattr(item, "cohort", "") or "").strip().lower() == str(hint or "").strip().lower()
                ),
                None,
            )
            if matched_program:
                selected_program = matched_program
                break
        student_program_by_id[int(student.id)] = selected_program
        program_ids.add(int(selected_program.id))

    program_meta = {}
    all_program_subject_ids = set()
    if program_ids:
        program_courses = list(
            TrainingProgramCourse.objects.filter(program_id__in=program_ids)
            .select_related("subject", "mandatory_group", "elective_group")
            .order_by("program_id", "section_type", "display_order", "subject__subject_code")
        )
        courses_by_program_id = defaultdict(list)
        for row in program_courses:
            courses_by_program_id[int(row.program_id)].append(row)

        for program_id in program_ids:
            courses = courses_by_program_id.get(int(program_id)) or []
            subject_credit_map = {}
            fallback_required = 0
            for course in courses:
                subject_id = int(getattr(course, "subject_id", 0) or 0)
                subject_credits = int(getattr(getattr(course, "subject", None), "credits", 0) or 0)
                if subject_id > 0 and subject_credits > 0 and subject_id not in subject_credit_map:
                    subject_credit_map[subject_id] = subject_credits
            if subject_credit_map:
                fallback_required = sum(int(value or 0) for value in subject_credit_map.values())
                all_program_subject_ids.update(set(subject_credit_map.keys()))

            selected_program = next((item for item in published_programs if int(item.id) == int(program_id)), None)
            required_credits = int(getattr(selected_program, "required_credits", 0) or 0) if selected_program else 0
            if required_credits <= 0:
                required_credits = int(fallback_required or 0)
            if required_credits <= 0:
                required_credits = default_required_credits

            program_meta[int(program_id)] = {
                "required_credits": int(required_credits),
                "subject_ids": set(int(item) for item in subject_credit_map.keys() if int(item) > 0),
                "subject_credit_map": subject_credit_map,
            }

    candidate_student_ids = set()
    candidate_subject_ids_by_student = {}
    candidate_credit_map_by_student = {}
    for student in student_rows:
        student_id = int(getattr(student, "id", 0) or 0)
        program = student_program_by_id.get(student_id)
        meta = program_meta.get(int(getattr(program, "id", 0) or 0)) if program else None
        candidate_student_ids.add(student_id)
        candidate_subject_ids_by_student[student_id] = set(meta["subject_ids"]) if meta else set()
        candidate_credit_map_by_student[student_id] = dict(meta["subject_credit_map"]) if meta else {}

    score_records = []
    if candidate_student_ids and all_program_subject_ids:
        score_records = (
            ScoreRecord.objects.filter(student_id__in=candidate_student_ids, section__subject_id__in=all_program_subject_ids)
            .select_related("section", "section__subject")
            .order_by("student_id", "section__subject_id", "-updated_at", "-id")
        )

    students_with_study_data = set()
    passed_subject_ids_by_student = defaultdict(set)
    for record in score_records:
        student_id = int(getattr(record, "student_id", 0) or 0)
        subject_id = int(getattr(getattr(record, "section", None), "subject_id", 0) or 0)
        if student_id <= 0 or subject_id <= 0:
            continue
        if subject_id not in (candidate_subject_ids_by_student.get(student_id) or set()):
            continue
        total_score = _score_total(record.process_score, record.final_exam_score)
        if total_score is None:
            continue
        students_with_study_data.add(student_id)
        if float(total_score) >= 4:
            passed_subject_ids_by_student[student_id].add(subject_id)

    student_by_id = {int(getattr(item, "id", 0) or 0): item for item in student_rows}
    total_students = len(student_rows)
    total_required_credits = int(total_students * default_required_credits)
    total_students_considered = int(total_students)
    total_completed_credits = 0
    qualified_students_count = 0
    for student in student_rows:
        student_id = int(getattr(student, "id", 0) or 0)
        completed_credits = 0
        if student_id in students_with_study_data:
            credit_map = candidate_credit_map_by_student.get(student_id) or {}
            completed_credits = sum(
                int(credit_map.get(subject_id) or 0)
                for subject_id in (passed_subject_ids_by_student.get(student_id) or set())
            )
        # Äá»“ng bá»™ tiÃªu chÃ­ vá»›i student dashboard:
        # Náº¿u khÃ´ng map Ä‘Æ°á»£c CTÄT (hoáº·c khÃ´ng cÃ³ mÃ´n CTÄT), fallback tÃ­nh tÃ­n chá»‰ tÃ­ch lÅ©y
        # trá»±c tiáº¿p tá»« dá»¯ liá»‡u Ä‘iá»ƒm thá»±c táº¿ cá»§a sinh viÃªn.
        if completed_credits <= 0 and not (candidate_subject_ids_by_student.get(student_id) or set()):
            student_obj = student_by_id.get(student_id)
            if student_obj is not None:
                _gpa_value, fallback_earned_credits, _required = _calculate_student_metrics_from_scores(
                    student_obj,
                    program=None,
                )
                completed_credits = int(fallback_earned_credits or 0)
        total_completed_credits += int(completed_credits)
        if (float(completed_credits) / float(default_required_credits)) >= 0.75:
            qualified_students_count += 1

    qualified_students_percent = (qualified_students_count * 100.0 / total_students) if total_students > 0 else 0.0
    progress_percent = (total_completed_credits * 100.0 / total_required_credits) if total_required_credits > 0 else 0.0
    return {
        "total_students": int(total_students),
        "total_students_considered": int(total_students_considered),
        "qualified_students_count": int(qualified_students_count),
        "qualified_students_percent": round(float(qualified_students_percent), 1),
        "total_completed_credits": int(total_completed_credits),
        "total_required_credits": int(total_required_credits),
        "progress_percent": round(float(progress_percent), 1),
    }


def _build_admin_home_payload(selected_cohort=""):
    setting = _get_or_create_general_setting()
    effective_year, _source, _configured = _resolve_effective_current_academic_year(setting)
    semester_value = int(getattr(setting, "default_semester", 1) or 1)
    if semester_value not in {1, 2, 3}:
        semester_value = 1

    selected_cohort_value = str(selected_cohort or "").strip().upper()
    total_students = Student.objects.count()
    today_local = timezone.localdate()
    first_day_current_month = today_local.replace(day=1)
    if first_day_current_month.month == 1:
        first_day_previous_month = first_day_current_month.replace(
            year=first_day_current_month.year - 1, month=12
        )
    else:
        first_day_previous_month = first_day_current_month.replace(
            month=first_day_current_month.month - 1
        )

    students_added_current_month = Student.objects.filter(
        created_at__date__gte=first_day_current_month
    ).count()
    students_added_previous_month = Student.objects.filter(
        created_at__date__gte=first_day_previous_month,
        created_at__date__lt=first_day_current_month,
    ).count()
    if students_added_previous_month > 0:
        student_trend_delta = (
            (students_added_current_month - students_added_previous_month)
            * 100
            / students_added_previous_month
        )
    elif students_added_current_month > 0:
        student_trend_delta = 100.0
    else:
        student_trend_delta = 0.0
    def _count_unique_subject_codes(subject_qs):
        unique_codes = {
            str(subject_code or "").strip().upper()
            for subject_code in subject_qs.values_list("subject_code", flat=True)
            if str(subject_code or "").strip()
        }
        return len(unique_codes)

    total_subjects = _count_unique_subject_codes(Subject.objects.all())
    active_subjects = _count_unique_subject_codes(Subject.objects.filter(is_active=True))
    all_students = list(
        Student.objects.only(
            "id",
            "student_code",
            "class_name",
            "major",
            "cumulative_gpa",
            "earned_credits",
            "required_credits",
        )
    )
    students = all_students
    if selected_cohort_value and selected_cohort_value not in {"Táº¤T Cáº¢", "TAT CA", "ALL"}:
        students = [
            item for item in all_students
            if str(getattr(item, "class_name", "") or "").strip().upper() == selected_cohort_value
        ]

    thresholds = warning_thresholds_from_values(
        level_3=getattr(setting, "warning_level_3_gpa", 1.0),
        level_2=getattr(setting, "warning_level_2_gpa", 1.5),
        level_1=getattr(setting, "warning_level_1_gpa", 2.0),
    )
    warning_counts = {"normal": 0, "watch": 0, "risk": 0, "danger": 0}
    cohort_map = {}
    completion_stats = _build_training_completion_75_stats(students)
    failed_subject_count_by_student, scored_student_ids = _build_failed_subject_count_by_student(
        [int(getattr(item, "id", 0) or 0) for item in students]
    )
    warning_population = 0

    for item in students:
        cumulative_gpa = float(getattr(item, "cumulative_gpa", 0) or 0)

        # Chï¿½? tÃƒÂ­nh vÃƒÂ o biÃ¯Â¿Â½fu Ã¯Â¿Â½'Ã¯Â¿Â½" cÃ¡ÂºÂ£nh bÃƒÂ¡o theo lÃ¯Â¿Â½>p/khoÃƒÂ¡ khi cÃƒÂ³ dÃ¡Â»Â¯ liï¿½?u Ã¯Â¿Â½'iÃ¯Â¿Â½fm thÃ¡Â»Â±c tÃ¡ÂºÂ¿.
        # TrÃƒÂ¡nh giÃ¡Â»Â¯ lÃ¡ÂºÂ¡i lÃ¯Â¿Â½>p cÃ…Â© chï¿½? vÃƒÂ¬ cÃƒÂ¡c trÃ†Â°Ã¡Â»Âng tÃ¯Â¿Â½.ng hÃ¡Â»Â£p (GPA/tÃƒÂ­n chï¿½?) cÃƒÂ²n giÃƒÂ¡ trÃ¯Â¿Â½< tÃ¯Â¿Â½"n.
        has_study_data = int(getattr(item, "id", 0) or 0) in scored_student_ids
        if not has_study_data:
            continue

        warning_population += 1
        failed_courses = int(failed_subject_count_by_student.get(int(getattr(item, "id", 0) or 0), 0) or 0)
        warning_info = warning_summary(
            cumulative_gpa=cumulative_gpa,
            thresholds=thresholds,
            failed_courses=failed_courses,
            failed_credits=0,
        )
        bucket = warning_bucket_from_level(int(warning_info.get("warning_level") or 0))
        warning_counts[bucket] += 1

        cohort_label = _cohort_label_from_student(item)
        if cohort_label not in cohort_map:
            cohort_map[cohort_label] = {"label": cohort_label, "normal": 0, "watch": 0, "risk": 0, "danger": 0, "total": 0}
        cohort_map[cohort_label][bucket] += 1
        cohort_map[cohort_label]["total"] += 1

    warning_students = int(warning_counts["watch"] + warning_counts["risk"] + warning_counts["danger"])
    warning_rate = (warning_students * 100 / warning_population) if warning_population > 0 else 0
    warning_trend_delta = 0.0
    if int(semester_value) >= 2:
        previous_year, previous_semester = _resolve_previous_term(effective_year, semester_value)
        previous_warning_rate = _warning_rate_by_term(previous_year, previous_semester, thresholds)
        warning_trend_delta = warning_rate - previous_warning_rate
    completed_75_count = int(completion_stats.get("qualified_students_count") or 0)
    completion_total_students = int(completion_stats.get("total_students") or 0)
    completion_percent = float(completion_stats.get("qualified_students_percent") or 0.0)
    completion_completed_credits = int(completion_stats.get("total_completed_credits") or 0)
    completion_required_credits = int(completion_stats.get("total_required_credits") or 0)

    completion_stats_by_cohort = {}
    cohort_set = sorted(
        {
            str(getattr(item, "class_name", "") or "").strip().upper()
            for item in all_students
            if str(getattr(item, "class_name", "") or "").strip()
        }
    )
    all_stats = _build_training_completion_75_stats(all_students)
    completion_stats_by_cohort[""] = {
        "qualified": int(all_stats.get("qualified_students_count") or 0),
        "total": int(all_stats.get("total_students") or 0),
        "percent": round(float(all_stats.get("qualified_students_percent") or 0.0), 1),
        "completed_credits": int(all_stats.get("total_completed_credits") or 0),
        "required_credits": int(all_stats.get("total_required_credits") or 0),
    }
    for cohort_label in cohort_set:
        cohort_students = [
            item for item in all_students
            if str(getattr(item, "class_name", "") or "").strip().upper() == cohort_label
        ]
        cohort_stats = _build_training_completion_75_stats(cohort_students)
        completion_stats_by_cohort[cohort_label] = {
            "qualified": int(cohort_stats.get("qualified_students_count") or 0),
            "total": int(cohort_stats.get("total_students") or 0),
            "percent": round(float(cohort_stats.get("qualified_students_percent") or 0.0), 1),
            "completed_credits": int(cohort_stats.get("total_completed_credits") or 0),
            "required_credits": int(cohort_stats.get("total_required_credits") or 0),
        }

    cohort_rows = sorted(
        cohort_map.values(),
        key=lambda row: (-int(row["total"]), str(row["label"])),
    )

    chart_rows = []
    for row in cohort_rows[:3]:
        total = int(row.get("total") or 0)
        if total > 0:
            normal_percent = round((int(row["normal"]) * 100) / total)
            watch_percent = round((int(row["watch"]) * 100) / total)
            risk_percent = round((int(row["risk"]) * 100) / total)
            danger_percent = max(0, 100 - normal_percent - watch_percent - risk_percent)
        else:
            normal_percent = watch_percent = risk_percent = danger_percent = 0
        chart_rows.append(
            {
                "label": row["label"],
                "normal": int(row["normal"]),
                "watch": int(row["watch"]),
                "risk": int(row["risk"]),
                "danger": int(row["danger"]),
                "normal_percent": normal_percent,
                "watch_percent": watch_percent,
                "risk_percent": risk_percent,
                "danger_percent": danger_percent,
            }
        )

    notifications = []
    now_value = timezone.now()
    schedule_action_label_map = {
        "created": "Tạo buổi học",
        "updated": "Cập nhật buổi học",
        "deleted": "Xóa buổi học",
        "moved": "Chuyển lớp buổi học",
        "publication_updated": "Cập nhật công bố lịch học",
    }
    for item in ScheduleSessionHistory.objects.order_by("-created_at")[:4]:
        tone = "danger" if str(item.action_key or "").strip() == "deleted" else "info"
        section_code = str(item.section_class_code or "").strip()
        section_code_short = _compact_section_class_code(
            section_code,
            str(item.subject_code or "").strip(),
        ) or section_code
        action_key_text = str(item.action_key or "").strip().lower()
        canonical_title = schedule_action_label_map.get(action_key_text, "")
        title_text = _repair_mojibake_text(str(item.action_label or "").strip())
        message_text = _repair_mojibake_text(str(item.note or "").strip())
        notifications.append(
            {
                "title": canonical_title or title_text or "Cập nhật công bố lịch học",
                "message": message_text or f"{item.subject_name} - {section_code_short}",
                "time_ago": _humanize_time_ago(item.created_at, now_value=now_value),
                "tone": tone,
                "created_at": item.created_at,
            }
        )
    for item in TrainingProgramHistory.objects.order_by("-created_at")[:3]:
        title_text = _repair_mojibake_text(str(item.status_label or "").strip())
        message_text = _repair_mojibake_text(str(item.content or "").strip())
        notifications.append(
            {
                "title": title_text or "Cập nhật chương trình",
                "message": message_text or "Đã có thay đổi dữ liệu chương trình đào tạo.",
                "time_ago": _humanize_time_ago(item.created_at, now_value=now_value),
                "tone": "info",
                "created_at": item.created_at,
            }
        )
    notifications.sort(key=lambda row: row.get("created_at") or timezone.make_aware(datetime.min), reverse=True)

    return {
        "term_label": f"Học kỳ {semester_value} - {effective_year or '--'}",
        "total_students": total_students,
        "total_students_text": _format_int_with_dots(total_students),
        "student_trend_percent": round(abs(student_trend_delta), 1),
        "student_trend_is_up": student_trend_delta > 0,
        "student_trend_is_down": student_trend_delta < 0,
        "total_subjects": total_subjects,
        "total_subjects_text": _format_int_with_dots(total_subjects),
        "active_subjects": active_subjects,
        "active_subjects_text": _format_int_with_dots(active_subjects),
        "warning_rate": round(warning_rate, 1),
        "warning_trend_percent": round(abs(warning_trend_delta), 1),
        "warning_trend_is_up": warning_trend_delta > 0,
        "warning_trend_is_down": warning_trend_delta < 0,
        "warning_counts": warning_counts,
        "completed_75_count": completed_75_count,
        "completed_75_count_text": _format_int_with_dots(completed_75_count),
        "completion_percent": round(completion_percent, 1),
        "completion_completed_credits": completion_completed_credits,
        "completion_required_credits": completion_required_credits,
        "completion_total_students": completion_total_students,
        "completion_total_students_considered": int(completion_stats.get("total_students_considered") or 0),
        "completion_stats_by_cohort": completion_stats_by_cohort,
        "cohort_chart_rows": chart_rows,
        "cohort_options": cohort_set,
        "selected_cohort": selected_cohort_value,
        "notifications": notifications[:12],
    }


def admin_only_view(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            signin_url = reverse("webs:signin")
            return redirect(f"{signin_url}?role=admin")
        if not user.is_staff:
            return redirect("student:home")
        return view_func(request, *args, **kwargs)

    return _wrapped


@login_required(login_url="webs:signin")
def home_admin(request):
    if not request.user.is_staff:
        return redirect("webs:signin")

    selected_cohort = str(request.GET.get("cohort", "") or "").strip().upper()
    payload = _build_admin_home_payload(selected_cohort=selected_cohort)
    return render(
        request,
        "adminpanel/home-admin.html",
        {
            "home_payload": payload,
        },
    )


# =========================================================
def _build_admin_profile_context(request, form_values=None, form_errors=None, updated=False):
    username = str(getattr(request.user, "username", "") or "").strip()
    display_name = (
        str(request.user.get_full_name() or "").strip()
        or username
        or "Admin"
    )

    values = {
        "display_name": str((form_values or {}).get("display_name", display_name)).strip(),
    }
    errors = form_errors or {}

    return {
        "admin_username": username,
        "admin_display_name": display_name,
        "form_values": values,
        "form_errors": errors,
        "updated": bool(updated),
    }


@login_required(login_url="webs:signin")
def info(request):
    if not request.user.is_staff:
        return redirect("webs:signin")
    return render(
        request,
        "adminpanel/info-admin/info.html",
        _build_admin_profile_context(request),
    )


def change_pass(request):
    if not request.user.is_staff:
        return redirect("webs:signin")

    password_success = str(request.GET.get("updated", "")).strip() == "1"
    password_form_errors = {}
    password_error_message = ""

    if request.method == "POST":
        current_password = str(request.POST.get("password", "") or "")
        new_password = str(request.POST.get("password2", "") or "")
        confirm_password = str(request.POST.get("password3", "") or "")

        if not current_password:
            password_form_errors["password"] = "Vui lòng nhập mật khẩu hiện tại."
        if not new_password:
            password_form_errors["password2"] = "Vui lòng nhập mật khẩu mới."
        if not confirm_password:
            password_form_errors["password3"] = "Vui lòng xác nhận mật khẩu mới."

        if not password_form_errors and not request.user.check_password(current_password):
            password_form_errors["password"] = "Mật khẩu hiện tại không đúng."

        if not password_form_errors and new_password != confirm_password:
            password_form_errors["password3"] = "Mật khẩu xác nhận không khớp."

        if not password_form_errors and current_password == new_password:
            password_form_errors["password2"] = "Mật khẩu mới không được trùng mật khẩu hiện tại."

        if not password_form_errors:
            try:
                validate_password(new_password, user=request.user)
            except ValidationError as exc:
                password_form_errors["password2"] = " ".join(str(message) for message in exc.messages if str(message).strip())

        if not password_form_errors:
            request.user.set_password(new_password)
            request.user.save(update_fields=["password"])
            update_session_auth_hash(request, request.user)
            return redirect(f"{reverse('adminpanel:change-pass')}?updated=1")

        for key in ["password", "password2", "password3"]:
            if key in password_form_errors:
                password_error_message = str(password_form_errors.get(key) or "").strip()
                break
        if not password_error_message and password_form_errors:
            password_error_message = str(next(iter(password_form_errors.values())) or "").strip()

        password_success = False

    context = _build_admin_profile_context(request)
    context.update(
        {
            "password_success": password_success,
            "password_form_errors": password_form_errors,
            "password_error_message": password_error_message,
        }
    )
    return render(
        request,
        "adminpanel/info-admin/change-pass.html",
        context,
    )


def edit_p_infor(request):
    if not request.user.is_staff:
        return redirect("webs:signin")

    if request.method == "POST":
        display_name = str(request.POST.get("display_name", "")).strip()
        form_errors = {}

        if not display_name:
            form_errors["display_name"] = "Vui lòng nhập họ và tên."
        elif len(display_name) > 150:
            form_errors["display_name"] = "Họ và tên không được vượt quá 150 ký tự."

        if form_errors:
            context = _build_admin_profile_context(
                request,
                form_values={"display_name": display_name},
                form_errors=form_errors,
            )
            return render(request, "adminpanel/info-admin/edit-p-infor.html", context)

        request.user.first_name = display_name
        request.user.last_name = ""
        request.user.save(update_fields=["first_name", "last_name"])
        return redirect(f"{reverse('adminpanel:edit-p-infor')}?updated=1")

    updated = str(request.GET.get("updated", "")).strip() == "1"
    return render(
        request,
        "adminpanel/info-admin/edit-p-infor.html",
        _build_admin_profile_context(request, updated=updated),
    )


# =========================================================
@login_required(login_url="webs:signin")
def training_management(request):
    if not request.user.is_staff:
        return redirect("webs:signin")

    return render(request, "adminpanel/training-management/training-management.html")


def _parse_filter_date(raw_value):
    text = str(raw_value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        pass

    match = re.match(r"^(\d{1,2})[\/\-.](\d{1,2})[\/\-.](\d{4})$", text)
    if not match:
        return None
    day = int(match.group(1))
    month = int(match.group(2))
    year = int(match.group(3))
    try:
        return date(year, month, day)
    except ValueError:
        return None


def update_history(request):
    if not request.user.is_staff:
        return redirect("webs:signin")

    if request.method == "POST":
        action = str(request.POST.get("action", "")).strip()
        redirect_target = redirect("adminpanel:update-history")
        if action in {"restore_program", "publish_program"}:
            try:
                program_id = int(request.POST.get("program_id", "0"))
            except (TypeError, ValueError):
                program_id = 0

            if program_id > 0:
                program = TrainingProgram.objects.filter(id=program_id).first()
                if program:
                    if action == "restore_program":
                        program.is_published = False
                        program.is_restored = True
                        program.save(update_fields=["is_published", "is_restored", "updated_at"])
                        _log_training_history(
                            request,
                            program=program,
                            action_key="restore_program",
                            content=_format_training_program_title(program),
                        )
                        redirect_target = redirect(
                            f"{reverse('adminpanel:training-management')}?program_id={program.id}&restored=1"
                        )
                    elif action == "publish_program":
                        program.is_published = True
                        program.is_restored = False
                        program.save(update_fields=["is_published", "is_restored", "updated_at"])
                        _log_training_history(
                            request,
                            program=program,
                            action_key="publish_program",
                            content=_format_training_program_title(program),
                        )

        return redirect_target

    q = str(request.GET.get("q", "")).strip()
    status = str(request.GET.get("status", "")).strip()
    date_filter_raw = str(request.GET.get("date", "")).strip()
    page_number = str(request.GET.get("page", "1")).strip() or "1"

    date_filter = _parse_filter_date(date_filter_raw)

    entries = _build_training_update_entries(request)

    if q:
        q_lower = q.lower()
        entries = [
            item
            for item in entries
            if q_lower in item["actor_name"].lower() or q_lower in item["content"].lower()
        ]

    if status in {"published", "draft", "restored"}:
        entries = [item for item in entries if item["status_key"] == status]

    if date_filter:
        entries = [item for item in entries if item["updated_at"].date() == date_filter]

    paginator = Paginator(entries, 10)
    page_obj = paginator.get_page(page_number)

    context = {
        "history_entries": page_obj.object_list,
        "page_obj": page_obj,
        "total_count": paginator.count,
        "start_index": page_obj.start_index() if paginator.count else 0,
        "end_index": page_obj.end_index() if paginator.count else 0,
        "q": q,
        "status": status,
        "date_filter": date_filter_raw,
    }
    return render(request, "adminpanel/training-management/update-history.html", context)


def _build_training_update_entries(request):
    _ensure_training_history_seeded(request)
    entries = []
    for item in TrainingProgramHistory.objects.select_related("program").all():
        program_id = int(item.program_id or item.program_original_id or 0)
        resolved_status_key, resolved_status_label = _resolve_training_status(
            program=item.program,
            status_key=str(item.status_key or "").strip().lower(),
            status_label=_repair_mojibake_text(str(item.status_label or "")).strip(),
        )
        actor_name = _repair_mojibake_text(str(item.actor_name or "")).strip() or "Admin"
        actor_initial = (_repair_mojibake_text(str(item.actor_initial or "")).strip() or actor_name[:1] or "A")[:1].upper()
        entries.append(
            {
                "program_id": program_id,
                "program_exists": bool(item.program_id),
                "actor_name": actor_name,
                "actor_initial": actor_initial,
                "content": _repair_mojibake_text(str(item.content or "")).strip(),
                "updated_at": item.created_at,
                "status_key": resolved_status_key,
                "status_label": resolved_status_label,
            }
        )
    return entries


def _current_training_actor(request):
    actor_name = (
        request.user.get_full_name().strip()
        if getattr(request.user, "is_authenticated", False)
        else ""
    ) or getattr(request.user, "username", "") or "Admin"
    return actor_name, (actor_name[:1] or "A").upper()


def _format_training_program_title(program=None, major="", cohort="", academic_year=""):
    major_value = _repair_mojibake_text(str(major or getattr(program, "major", "") or "")).strip() or "--"
    cohort_value = _repair_mojibake_text(str(cohort or getattr(program, "cohort", "") or "")).strip() or "--"
    academic_year_value = _repair_mojibake_text(str(academic_year or getattr(program, "academic_year", "") or "")).strip() or "--"
    return (
        f"Chuyên ngành: {major_value}"
        f" | Lớp/khóa: {cohort_value}"
        f" | Niên khóa: {academic_year_value}"
    )


def _resolve_training_status(program=None, status_key="", status_label=""):
    normalized_key = str(status_key or "").strip().lower()
    if normalized_key in {"published", "draft", "restored"}:
        return normalized_key, _repair_mojibake_text(str(status_label or "")).strip() or {
            "published": "Đã công bố",
            "draft": "Bản nháp",
            "restored": "Đã khôi phục",
        }[normalized_key]

    if program and getattr(program, "is_published", False):
        return "published", "Đã công bố"
    if program and getattr(program, "is_restored", False):
        return "restored", "Đã khôi phục"
    return "draft", "Bản nháp"


def _log_training_history(
    request,
    program=None,
    action_key="updated",
    content="",
    status_key="",
    status_label="",
    major="",
    cohort="",
    academic_year="",
    program_original_id=0,
):
    actor_name, actor_initial = _current_training_actor(request)
    resolved_status_key, resolved_status_label = _resolve_training_status(
        program=program,
        status_key=status_key,
        status_label=status_label,
    )
    TrainingProgramHistory.objects.create(
        program=program,
        program_original_id=int(program_original_id or getattr(program, "id", 0) or 0),
        program_major=str(major or getattr(program, "major", "") or "").strip(),
        program_cohort=str(cohort or getattr(program, "cohort", "") or "").strip(),
        program_academic_year=str(academic_year or getattr(program, "academic_year", "") or "").strip(),
        actor_name=actor_name,
        actor_initial=actor_initial,
        action_key=str(action_key or "updated").strip(),
        content=str(content or _format_training_program_title(program, major=major, cohort=cohort, academic_year=academic_year)),
        status_key=resolved_status_key,
        status_label=resolved_status_label,
    )


def _ensure_training_history_seeded(request):
    if TrainingProgramHistory.objects.exists():
        return

    programs = TrainingProgram.objects.all().order_by("-updated_at")
    for program in programs:
        _log_training_history(
            request,
            program=program,
            action_key="seed_program",
            content=_format_training_program_title(program),
        )

    program_courses = TrainingProgramCourse.objects.select_related("program", "subject").order_by("-updated_at")
    for item in program_courses:
        section_label = "Bắt buộc" if item.section_type == TrainingProgramCourse.SECTION_MANDATORY else "Tự chọn"
        _log_training_history(
            request,
            program=item.program,
            action_key="seed_course",
            content=(
                f"{_format_training_program_title(item.program)} | Môn: "
                f"{item.subject.subject_name} ({item.subject.subject_code}) [{section_label}]"
            ),
        )

    groups = TrainingProgramElectiveGroup.objects.select_related("program").order_by("-updated_at")
    for group in groups:
        _log_training_history(
            request,
            program=group.program,
            action_key="seed_group",
            content=(
                f"{_format_training_program_title(group.program)} | Nhóm tự chọn: "
                f"{group.group_code} ({group.required_credits} TC)"
            ),
        )


@login_required(login_url="webs:signin")
def score_update_history(request):
    if not request.user.is_staff:
        return redirect("webs:signin")

    q = str(request.GET.get("q", "")).strip()
    status = str(request.GET.get("status", "")).strip()
    allowed_statuses = {"da_dat", "con_no"}
    if status not in allowed_statuses:
        status = ""
    date_filter_raw = str(request.GET.get("date", "")).strip()
    page_number = str(request.GET.get("page", "1")).strip() or "1"

    date_filter = _parse_filter_date(date_filter_raw)

    entries = _build_score_update_entries(request)

    if q:
        q_lower = q.lower()
        entries = [
            item
            for item in entries
            if (
                q_lower in item["actor_name"].lower()
                or q_lower in item["content"].lower()
                or q_lower in item["student_code"].lower()
                or q_lower in item["section_code"].lower()
            )
        ]

    if status in allowed_statuses:
        entries = [item for item in entries if item["status_key"] == status]

    if date_filter:
        entries = [item for item in entries if item["updated_at"].date() == date_filter]

    paginator = Paginator(entries, 10)
    page_obj = paginator.get_page(page_number)

    context = {
        "history_entries": page_obj.object_list,
        "page_obj": page_obj,
        "total_count": paginator.count,
        "start_index": page_obj.start_index() if paginator.count else 0,
        "end_index": page_obj.end_index() if paginator.count else 0,
        "q": q,
        "status": status,
        "date_filter": date_filter_raw,
    }
    return render(request, "adminpanel/score-management/update-history.html", context)


def _build_score_update_entries(request):
    actor_name = (
        request.user.get_full_name().strip()
        if getattr(request.user, "is_authenticated", False)
        else ""
    ) or request.user.username
    actor_initial = (actor_name[:1] or "A").upper()

    records = (
        ScoreRecord.objects.select_related("student", "section", "section__subject")
        .all()
        .order_by("-updated_at", "student__student_code")
    )
    entries = []
    for record in records:
        process_score = float(record.process_score) if record.process_score is not None else None
        final_exam_score = float(record.final_exam_score) if record.final_exam_score is not None else None
        total_score = 0.0
        if process_score is not None and final_exam_score is not None:
            total_score = round(process_score * 0.4 + final_exam_score * 0.6, 1)
        status_key, status_label = _score_status_label(process_score, final_exam_score, total_score)
        student_full_name = str(record.student.full_name or "").strip()
        student_display_name = student_full_name or "--"
        student_code = str(record.student.student_code or "").strip() or "--"
        subject_name = str(record.section.subject.subject_name or "").strip() or "--"
        section_code = str(record.section.class_code or "").strip()
        section_code_short = _compact_section_class_code(
            section_code,
            str(record.section.subject.subject_code or "").strip(),
        ) or section_code or "--"
        content_text = f"{student_display_name} ({student_code}) - {subject_name} ({section_code_short})"

        entries.append(
            {
                "section_id": record.section_id,
                "section_code": section_code,
                "open_course_code": section_code_short,
                "subject_name": subject_name,
                "full_name": student_display_name,
                "student_code": student_code,
                "actor_name": actor_name,
                "actor_initial": actor_initial,
                "content": content_text,
                "updated_at": record.updated_at,
                "status_key": status_key,
                "status_label": status_label,
            }
        )

    return entries


# =========================================================
def _normalize_academic_year(value, fallback_year=None):
    text = str(value or "").strip()
    if not text and fallback_year:
        return f"{int(fallback_year)}-{int(fallback_year) + 1}"
    if not text:
        return ""
    text = text.replace("?", "-").replace("?", "-")
    text = re.sub(r"\s*-\s*", "-", text)
    return text


def _expand_academic_year_span(value):
    normalized = _normalize_academic_year(value)
    match = re.fullmatch(r"(\d{4})-(\d{4})", normalized)
    if not match:
        return []
    start_year = int(match.group(1))
    end_year = int(match.group(2))
    if end_year < start_year:
        return []
    if end_year == start_year:
        return [normalized]
    span = min(end_year - start_year, 10)
    return [f"{start_year + offset}-{start_year + offset + 1}" for offset in range(span)]


def _validate_strict_academic_year(value):
    normalized = _normalize_academic_year(value)
    if not normalized:
        return ""
    match = re.fullmatch(r"(\d{4})-(\d{4})", normalized)
    if not match:
        raise ValidationError("NiÃƒÂªn khÃƒÂ³a phÃ¡ÂºÂ£i theo Ã¯Â¿Â½'Ã¯Â¿Â½<nh dÃ¡ÂºÂ¡ng YYYY-YYYY, vÃƒÂ­ dÃ¡Â»Â¥ 2026-2027.")
    start_year = int(match.group(1))
    end_year = int(match.group(2))
    if end_year != start_year + 1:
        raise ValidationError("Ni?n kh?a ph?i g?m 2 n?m li?n ti?p, v? d? 2026-2027.")
    return normalized


def _auto_current_academic_year(reference_date=None):
    today = reference_date or date.today()
    current_year = int(today.year)
    start_year = current_year if int(today.month) >= 8 else (current_year - 1)
    return f"{start_year}-{start_year + 1}"


def _resolve_effective_current_academic_year(setting=None):
    configured = _normalize_academic_year(getattr(setting, "current_academic_year", "") if setting else "")
    if configured:
        try:
            configured = _validate_strict_academic_year(configured)
        except ValidationError:
            configured = ""
    if configured:
        return configured, "manual", configured
    return _auto_current_academic_year(), "auto", ""


def _training_program_to_dict(program):
    fallback_year = program.created_at.year if getattr(program, "created_at", None) else date.today().year
    academic_year = _normalize_academic_year(program.academic_year, fallback_year=fallback_year)
    label = f"{program.major} - {program.cohort}"
    if academic_year:
        label = f"{label} - {academic_year}"
    return {
        "id": program.id,
        "major": program.major,
        "cohort": program.cohort,
        "academic_year": academic_year,
        "label": label,
        "required_credits": program.required_credits,
        "mandatory_credits": program.mandatory_credits,
        "elective_credits": program.elective_credits,
        "planned_semesters": program.planned_semesters,
        "min_elective_credits": program.min_elective_credits,
        "is_published": program.is_published,
        "is_restored": bool(getattr(program, "is_restored", False)),
    }


def _training_subject_to_dict(subject):
    return {
        "id": subject.id,
        "subject_code": subject.subject_code,
        "subject_name": subject.subject_name,
        "credits": subject.credits,
        "course_type": str(getattr(subject, "course_type", Subject.COURSE_TYPE_BB) or Subject.COURSE_TYPE_BB),
        "knowledge_block": subject.knowledge_block,
        "knowledge_block_display": subject.get_knowledge_block_display(),
        "major": subject.major,
    }


def _training_program_course_to_dict(program_course):
    elective_group = program_course.elective_group
    mandatory_group = program_course.mandatory_group
    return {
        "id": program_course.id,
        "section_type": program_course.section_type,
        "display_order": program_course.display_order,
        "elective_group_name": program_course.elective_group_name,
        "elective_group": {
            "id": elective_group.id,
            "group_code": elective_group.group_code,
            "required_credits": elective_group.required_credits,
        }
        if elective_group
        else None,
        "mandatory_group_name": program_course.mandatory_group_name,
        "mandatory_group": {
            "id": mandatory_group.id,
            "group_code": mandatory_group.group_code,
            "required_credits": mandatory_group.required_credits,
        }
        if mandatory_group
        else None,
        "subject": _training_subject_to_dict(program_course.subject),
    }


def _training_elective_group_to_dict(group):
    return {
        "id": group.id,
        "group_code": group.group_code,
        "required_credits": group.required_credits,
        "display_order": group.display_order,
    }


def _training_mandatory_group_to_dict(group):
    return {
        "id": group.id,
        "group_code": group.group_code,
        "required_credits": group.required_credits,
        "display_order": group.display_order,
    }


def _build_training_program_payload(program):
    courses_qs = (
        TrainingProgramCourse.objects.filter(program=program)
        .select_related("subject", "elective_group", "mandatory_group")
        .order_by("section_type", "display_order", "subject__subject_code")
    )
    mandatory_courses = [
        _training_program_course_to_dict(item)
        for item in courses_qs
        if item.section_type == TrainingProgramCourse.SECTION_MANDATORY
    ]
    elective_courses = [
        _training_program_course_to_dict(item)
        for item in courses_qs
        if item.section_type == TrainingProgramCourse.SECTION_ELECTIVE
    ]
    elective_groups_qs = TrainingProgramElectiveGroup.objects.filter(program=program).order_by(
        "display_order", "group_code"
    )
    mandatory_groups_qs = TrainingProgramMandatoryGroup.objects.filter(program=program).order_by(
        "display_order", "group_code"
    )
    mandatory_courses_by_group = {}
    ungrouped_mandatory_courses = []
    for course in mandatory_courses:
        group = course.get("mandatory_group")
        if group:
            mandatory_courses_by_group.setdefault(group["id"], []).append(course)
        else:
            ungrouped_mandatory_courses.append(course)

    elective_courses_by_group = {}
    ungrouped_elective_courses = []
    for course in elective_courses:
        group = course.get("elective_group")
        if group:
            elective_courses_by_group.setdefault(group["id"], []).append(course)
        else:
            ungrouped_elective_courses.append(course)

    elective_groups = []
    for group in elective_groups_qs:
        group_courses = elective_courses_by_group.get(group.id, [])
        elective_groups.append(
            {
                **_training_elective_group_to_dict(group),
                "courses": group_courses,
                "actual_credits": sum(int(item["subject"]["credits"]) for item in group_courses),
            }
        )
    mandatory_groups = []
    for group in mandatory_groups_qs:
        group_courses = mandatory_courses_by_group.get(group.id, [])
        mandatory_groups.append(
            {
                **_training_mandatory_group_to_dict(group),
                "courses": group_courses,
                "actual_credits": sum(int(item["subject"]["credits"]) for item in group_courses),
            }
        )

    mandatory_actual_credits = sum(
        int(item["subject"]["credits"]) for item in mandatory_courses
    )
    elective_actual_credits = sum(int(item["subject"]["credits"]) for item in elective_courses)
    total_actual_credits = mandatory_actual_credits + elective_actual_credits

    mapped_subject_ids = {item.subject_id for item in courses_qs}
    repository_qs = Subject.objects.filter(is_active=True).order_by("subject_code")
    # Sau khi chuẩn hoá Subject theo subject_code (1 mã môn = 1 Subject),
    # major hiển thị trong "Kho môn học" cần bám theo mapping CTĐT thực tế,
    # không phụ thuộc duy nhất vào subject.major của bản ghi giữ lại.
    subject_code_major_map = defaultdict(set)
    available_program_majors = [
        str(value or "").strip()
        for value in TrainingProgram.objects.values_list("major", flat=True).distinct()
        if str(value or "").strip()
    ]
    for row in (
        TrainingProgramCourse.objects.select_related("program", "subject")
        .exclude(subject__subject_code__exact="")
        .values("subject__subject_code", "program__major")
    ):
        code_key = str(row.get("subject__subject_code") or "").strip().upper()
        major_text = str(row.get("program__major") or "").strip()
        if code_key and major_text:
            subject_code_major_map[code_key].add(major_text)

    repository_subjects = []
    for subject in repository_qs:
        subject_dict = _training_subject_to_dict(subject)
        code_key = str(subject.subject_code or "").strip().upper()
        mapped_majors = sorted(subject_code_major_map.get(code_key) or set())
        if mapped_majors and len(mapped_majors) >= 2 and available_program_majors:
            # Môn xuất hiện ở nhiều chuyên ngành CTĐT -> xem như môn dùng chung cho filter kho môn.
            common_major_lines = list(available_program_majors)
            current_program_major = str(getattr(program, "major", "") or "").strip()
            if current_program_major and current_program_major not in common_major_lines:
                common_major_lines.append(current_program_major)
            subject_dict["majors_display"] = common_major_lines
            subject_dict["display_major"] = "Môn học chung"
        elif mapped_majors:
            subject_dict["majors_display"] = mapped_majors
            subject_dict["display_major"] = " • ".join(mapped_majors)
        subject_dict["in_program"] = subject.id in mapped_subject_ids
        repository_subjects.append(subject_dict)

    is_valid = (
        total_actual_credits >= int(program.required_credits)
        and mandatory_actual_credits >= int(program.mandatory_credits)
        and elective_actual_credits >= int(program.elective_credits)
    )

    return {
        "program": _training_program_to_dict(program),
        "stats": {
            "required_credits": program.required_credits,
            "mandatory_credits": program.mandatory_credits,
            "elective_credits": program.elective_credits,
            "planned_semesters": program.planned_semesters,
            "min_elective_credits": program.min_elective_credits,
            "mandatory_actual_credits": mandatory_actual_credits,
            "elective_actual_credits": elective_actual_credits,
            "total_actual_credits": total_actual_credits,
            "total_courses": len(mandatory_courses) + len(elective_courses),
            "is_valid": is_valid,
        },
        "repository_subjects": repository_subjects,
        "mandatory_courses": mandatory_courses,
        "mandatory_groups": mandatory_groups,
        "ungrouped_mandatory_courses": ungrouped_mandatory_courses,
        "elective_courses": elective_courses,
        "elective_groups": elective_groups,
        "ungrouped_elective_courses": ungrouped_elective_courses,
    }


def _bootstrap_default_training_programs():
    if TrainingProgram.objects.exists():
        return

    cohort = f"K{date.today().year % 100:02d}"
    academic_year = f"{date.today().year}-{date.today().year + 1}"
    majors_qs = Subject.objects.values_list("major", flat=True).order_by("major").distinct()

    majors = []
    seen = set()
    for raw_major in majors_qs:
        major = str(raw_major or "").strip()
        if not major:
            continue
        normalized = major.lower()
        if normalized in seen:
            continue
        seen.add(normalized)
        majors.append(major)

    if not majors:
        majors = ["ChÃ†Â°Ã†Â¡ng trÃƒÂ¬nh chung"]

    for major in majors:
        TrainingProgram.objects.get_or_create(
            major=major,
            cohort=cohort,
            academic_year=academic_year,
        )


@require_http_methods(["GET", "POST"])
@login_required(login_url="webs:signin")
def training_programs_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    if request.method == "POST":
        try:
            payload = json.loads(request.body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse(
                {"error": "D? li?u g?i lên không h?p l?."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        major = str(payload.get("major", "")).strip()
        cohort = str(payload.get("cohort", "")).strip().upper()
        academic_year = _normalize_academic_year(payload.get("academic_year", ""))

        def _read_positive_int(key, default_value):
            raw_value = payload.get(key, default_value)
            try:
                parsed = int(raw_value)
            except (TypeError, ValueError):
                parsed = default_value
            return max(parsed, 0)

        required_credits = _read_positive_int("required_credits", 163)
        mandatory_credits = _read_positive_int("mandatory_credits", 119)
        elective_credits = _read_positive_int("elective_credits", 44)
        planned_semesters = _read_positive_int("planned_semesters", 12)

        if not major or not cohort or not academic_year:
            return JsonResponse(
                {"error": "Vui lòng nhập đầy đủ chuyên ngành, lớp/khóa và niên khóa."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        if required_credits <= 0 or mandatory_credits <= 0 or elective_credits <= 0 or planned_semesters <= 0:
            return JsonResponse(
                {"error": "Vui lòng nhập đầy đủ các chỉ tiêu lớn hơn 0."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        if mandatory_credits + elective_credits > required_credits:
            return JsonResponse(
                {"error": "Tổng tín chỉ bắt buộc và tự chọn không được vượt quá tín chỉ yêu cầu."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        try:
            program = TrainingProgram.objects.create(
                major=major,
                cohort=cohort,
                academic_year=academic_year,
                required_credits=required_credits,
                mandatory_credits=mandatory_credits,
                elective_credits=elective_credits,
                planned_semesters=planned_semesters,
                min_elective_credits=min(12, elective_credits),
            )
        except IntegrityError:
            return JsonResponse(
                {"error": "Ch??ng tr?nh v?i chuy?n ng?nh, l?p/kho? v? ni?n kh?a n?y ?? t?n t?i."},
                status=409,
                json_dumps_params={"ensure_ascii": False},
            )
        _log_training_history(
            request,
            program=program,
            action_key="create_program",
            content=_format_training_program_title(program),
        )

        return JsonResponse(
            {"program": _training_program_to_dict(program)},
            status=201,
            json_dumps_params={"ensure_ascii": False},
        )

    _bootstrap_default_training_programs()

    programs_qs = TrainingProgram.objects.all().order_by("major", "cohort", "-academic_year")
    programs = [_training_program_to_dict(program) for program in programs_qs]
    selected_program = None

    selected_program_id = request.GET.get("program_id", "").strip()
    if selected_program_id:
        try:
            selected_program = programs_qs.get(id=int(selected_program_id))
        except (TrainingProgram.DoesNotExist, ValueError):
            selected_program = None

    if selected_program is None:
        selected_program = programs_qs.filter(is_restored=True).order_by("-updated_at", "-id").first()

    if selected_program is None:
        selected_program = programs_qs.first()

    last_published_program = programs_qs.filter(is_published=True).order_by("-updated_at", "-id").first()
    payload = {
        "programs": programs,
        "last_published_program": _training_program_to_dict(last_published_program) if last_published_program else None,
    }
    if selected_program:
        payload.update(_build_training_program_payload(selected_program))
    else:
        subject_code_major_map = defaultdict(set)
        for row in (
            TrainingProgramCourse.objects.select_related("program", "subject")
            .exclude(subject__subject_code__exact="")
            .values("subject__subject_code", "program__major")
        ):
            code_key = str(row.get("subject__subject_code") or "").strip().upper()
            major_text = str(row.get("program__major") or "").strip()
            if code_key and major_text:
                subject_code_major_map[code_key].add(major_text)

        available_program_majors = [
            str(value or "").strip()
            for value in TrainingProgram.objects.values_list("major", flat=True).distinct()
            if str(value or "").strip()
        ]

        repository_subjects = []
        for subject in Subject.objects.filter(is_active=True).order_by("subject_code"):
            subject_dict = _training_subject_to_dict(subject)
            code_key = str(subject.subject_code or "").strip().upper()
            mapped_majors = sorted(subject_code_major_map.get(code_key) or set())
            if mapped_majors and len(mapped_majors) >= 2 and available_program_majors:
                subject_dict["majors_display"] = list(available_program_majors)
                subject_dict["display_major"] = "Môn học chung"
            elif mapped_majors:
                subject_dict["majors_display"] = mapped_majors
                subject_dict["display_major"] = " • ".join(mapped_majors)
            subject_dict["in_program"] = False
            repository_subjects.append(subject_dict)

        payload.update(
            {
                "program": None,
                "stats": {
                    "required_credits": 0,
                    "mandatory_credits": 0,
                    "elective_credits": 0,
                    "planned_semesters": 0,
                    "min_elective_credits": 0,
                    "mandatory_actual_credits": 0,
                    "elective_actual_credits": 0,
                    "total_actual_credits": 0,
                    "total_courses": 0,
                    "is_valid": False,
                },
                "repository_subjects": repository_subjects,
                "mandatory_courses": [],
                "mandatory_groups": [],
                "ungrouped_mandatory_courses": [],
                "elective_courses": [],
                "elective_groups": [],
                "ungrouped_elective_courses": [],
            }
        )

    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def training_program_courses_api(request, program_id):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        program = TrainingProgram.objects.get(id=program_id)
    except TrainingProgram.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy chương trình đào tạo."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    if bool(getattr(program, "is_published", False)):
        program.is_published = False
        program.is_restored = True
        program.save(update_fields=["is_published", "is_restored", "updated_at"])
        _log_training_history(
            request,
            program=program,
            action_key="restore_program",
            content=_format_training_program_title(program),
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        subject_id = int(payload.get("subject_id", 0))
    except (TypeError, ValueError):
        subject_id = 0
    section_type = str(payload.get("section_type", TrainingProgramCourse.SECTION_MANDATORY)).strip()
    try:
        elective_group_id = int(payload.get("elective_group_id", 0))
    except (TypeError, ValueError):
        elective_group_id = 0
    try:
        mandatory_group_id = int(payload.get("mandatory_group_id", 0))
    except (TypeError, ValueError):
        mandatory_group_id = 0
    if section_type not in dict(TrainingProgramCourse.SECTION_CHOICES):
        section_type = TrainingProgramCourse.SECTION_MANDATORY

    try:
        subject = Subject.objects.get(id=subject_id)
    except Subject.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy môn học."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )

    elective_group = None
    elective_group_name = ""
    mandatory_group = None
    mandatory_group_name = ""
    if section_type == TrainingProgramCourse.SECTION_ELECTIVE:
        if elective_group_id <= 0:
            return JsonResponse(
                {"error": "Vui lòng chọn mã nhóm tự chọn trước khi thêm môn."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        try:
            elective_group = TrainingProgramElectiveGroup.objects.get(id=elective_group_id, program=program)
        except TrainingProgramElectiveGroup.DoesNotExist:
            return JsonResponse(
                {"error": "Không tìm thấy mã nhóm tự chọn."},
                status=404,
                json_dumps_params={"ensure_ascii": False},
            )
        elective_group_name = elective_group.group_code
    else:
        # Mandatory group is optional: course can stay mandatory without any group.
        if mandatory_group_id > 0:
            try:
                mandatory_group = TrainingProgramMandatoryGroup.objects.get(id=mandatory_group_id, program=program)
            except TrainingProgramMandatoryGroup.DoesNotExist:
                return JsonResponse(
                    {"error": "Không tìm thấy mã nhóm bắt buộc."},
                    status=404,
                    json_dumps_params={"ensure_ascii": False},
                )
            mandatory_group_name = mandatory_group.group_code

    max_order = (
        TrainingProgramCourse.objects.filter(program=program, section_type=section_type)
        .aggregate(Max("display_order"))
        .get("display_order__max")
    )
    next_order = int(max_order or 0) + 1

    program_course, created = TrainingProgramCourse.objects.update_or_create(
        program=program,
        subject=subject,
        defaults={
            "section_type": section_type,
            "elective_group_name": elective_group_name,
            "elective_group": elective_group,
            "mandatory_group_name": mandatory_group_name,
            "mandatory_group": mandatory_group,
            "display_order": next_order,
        },
    )
    section_label = "Bắt buộc" if program_course.section_type == TrainingProgramCourse.SECTION_MANDATORY else "Tự chọn"
    _log_training_history(
        request,
        program=program,
        action_key="add_course" if created else "update_course",
        content=(
            f"{_format_training_program_title(program)} | Môn: "
            f"{subject.subject_name} ({subject.subject_code}) [{section_label}]"
        ),
    )

    return JsonResponse(
        {
            "program_course": _training_program_course_to_dict(program_course),
            "created": created,
        },
        status=201 if created else 200,
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["PUT", "DELETE"])
@login_required(login_url="webs:signin")
def training_program_course_detail_api(request, program_course_id):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        program_course = TrainingProgramCourse.objects.select_related("subject").get(id=program_course_id)
    except TrainingProgramCourse.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy môn học trong chương trình."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    locked = _ensure_training_program_editable(program_course.program)
    if locked:
        return locked

    if request.method == "DELETE":
        program = program_course.program
        subject = program_course.subject
        section_label = "Bắt buộc" if program_course.section_type == TrainingProgramCourse.SECTION_MANDATORY else "Tự chọn"
        _log_training_history(
            request,
            program=program,
            action_key="delete_course",
            content=(
                f"{_format_training_program_title(program)} | Xóa môn: "
                f"{subject.subject_name} ({subject.subject_code}) [{section_label}]"
            ),
        )
        program_course.delete()
        return JsonResponse({"ok": True})

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    section_type = str(payload.get("section_type", program_course.section_type)).strip()
    try:
        elective_group_id = int(payload.get("elective_group_id", program_course.elective_group_id or 0))
    except (TypeError, ValueError):
        elective_group_id = program_course.elective_group_id or 0
    try:
        mandatory_group_id = int(payload.get("mandatory_group_id", program_course.mandatory_group_id or 0))
    except (TypeError, ValueError):
        mandatory_group_id = program_course.mandatory_group_id or 0
    if section_type not in dict(TrainingProgramCourse.SECTION_CHOICES):
        section_type = program_course.section_type

    try:
        display_order = int(payload.get("display_order", program_course.display_order))
    except (TypeError, ValueError):
        display_order = program_course.display_order
    if display_order < 0:
        display_order = 0

    elective_group = None
    elective_group_name = ""
    mandatory_group = None
    mandatory_group_name = ""
    if section_type == TrainingProgramCourse.SECTION_ELECTIVE:
        if elective_group_id <= 0:
            return JsonResponse(
                {"error": "Vui lòng chọn mã nhóm tự chọn khi chuyển môn sang khối tự chọn."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        try:
            elective_group = TrainingProgramElectiveGroup.objects.get(
                id=elective_group_id,
                program=program_course.program,
            )
        except TrainingProgramElectiveGroup.DoesNotExist:
            return JsonResponse(
                {"error": "Không tìm thấy mã nhóm tự chọn."},
                status=404,
                json_dumps_params={"ensure_ascii": False},
            )
        elective_group_name = elective_group.group_code
    else:
        # Mandatory group is optional: allow switching to mandatory without a group.
        if mandatory_group_id > 0:
            try:
                mandatory_group = TrainingProgramMandatoryGroup.objects.get(
                    id=mandatory_group_id,
                    program=program_course.program,
                )
            except TrainingProgramMandatoryGroup.DoesNotExist:
                return JsonResponse(
                    {"error": "Không tìm thấy mã nhóm bắt buộc."},
                    status=404,
                    json_dumps_params={"ensure_ascii": False},
                )
            mandatory_group_name = mandatory_group.group_code

    program_course.section_type = section_type
    program_course.elective_group_name = elective_group_name
    program_course.elective_group = elective_group
    program_course.mandatory_group_name = mandatory_group_name
    program_course.mandatory_group = mandatory_group
    program_course.display_order = display_order
    program_course.save()
    section_label = "Bắt buộc" if program_course.section_type == TrainingProgramCourse.SECTION_MANDATORY else "Tự chọn"
    _log_training_history(
        request,
        program=program_course.program,
        action_key="update_course",
        content=(
            f"{_format_training_program_title(program_course.program)} | Môn: "
            f"{program_course.subject.subject_name} ({program_course.subject.subject_code}) [{section_label}]"
        ),
    )

    return JsonResponse(
        {"program_course": _training_program_course_to_dict(program_course)},
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def training_program_elective_groups_api(request, program_id):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        program = TrainingProgram.objects.get(id=program_id)
    except TrainingProgram.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy chương trình đào tạo."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    locked = _ensure_training_program_editable(program)
    if locked:
        return locked

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    group_code = str(payload.get("group_code", "")).strip().upper()
    try:
        required_credits = int(payload.get("required_credits", 0))
    except (TypeError, ValueError):
        required_credits = 0

    if not group_code:
        return JsonResponse(
            {"error": "Vui lòng nhập mã nhóm tự chọn."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if required_credits <= 0:
        return JsonResponse(
            {"error": "Tín chỉ phải đạt của nhóm phải lớn hơn 0."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if TrainingProgramElectiveGroup.objects.filter(program=program, group_code=group_code).exists():
        return JsonResponse(
            {"error": "Mã nhóm đã tồn tại trong chương trình."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    max_order = (
        TrainingProgramElectiveGroup.objects.filter(program=program)
        .aggregate(Max("display_order"))
        .get("display_order__max")
    )

    group = TrainingProgramElectiveGroup.objects.create(
        program=program,
        group_code=group_code,
        required_credits=required_credits,
        display_order=int(max_order or 0) + 1,
    )
    _log_training_history(
        request,
        program=program,
        action_key="create_group",
        content=(
            f"{_format_training_program_title(program)} | Nhóm tự chọn: "
            f"{group.group_code} ({group.required_credits} TC)"
        ),
    )
    return JsonResponse(
        {"elective_group": _training_elective_group_to_dict(group)},
        status=201,
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["PUT", "DELETE"])
@login_required(login_url="webs:signin")
def training_program_elective_group_detail_api(request, group_id):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        group = TrainingProgramElectiveGroup.objects.get(id=group_id)
    except TrainingProgramElectiveGroup.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy nhóm tự chọn."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    locked = _ensure_training_program_editable(group.program)
    if locked:
        return locked

    if request.method == "DELETE":
        program = group.program
        group_code_snapshot = group.group_code
        required_credits_snapshot = group.required_credits
        _log_training_history(
            request,
            program=program,
            action_key="delete_group",
            content=(
                f"{_format_training_program_title(program)} | Xóa nhóm tự chọn: "
                f"{group_code_snapshot} ({required_credits_snapshot} TC)"
            ),
        )
        deleted_courses, _ = TrainingProgramCourse.objects.filter(elective_group=group).delete()
        group.delete()
        return JsonResponse({"ok": True, "deleted_courses": deleted_courses})

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    group_code = str(payload.get("group_code", group.group_code)).strip().upper()
    try:
        required_credits = int(payload.get("required_credits", group.required_credits))
    except (TypeError, ValueError):
        required_credits = group.required_credits

    if not group_code:
        return JsonResponse(
            {"error": "Vui lòng nhập mã nhóm tự chọn."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if required_credits <= 0:
        return JsonResponse(
            {"error": "Tín chỉ phải đạt của nhóm phải lớn hơn 0."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if (
        TrainingProgramElectiveGroup.objects.filter(program=group.program, group_code=group_code)
        .exclude(id=group.id)
        .exists()
    ):
        return JsonResponse(
            {"error": "Mã nhóm đã tồn tại trong chương trình."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    group.group_code = group_code
    group.required_credits = required_credits
    group.save(update_fields=["group_code", "required_credits", "updated_at"])
    TrainingProgramCourse.objects.filter(elective_group=group).update(elective_group_name=group_code)
    _log_training_history(
        request,
        program=group.program,
        action_key="update_group",
        content=(
            f"{_format_training_program_title(group.program)} | Nhóm tự chọn: "
            f"{group.group_code} ({group.required_credits} TC)"
        ),
    )
    return JsonResponse(
        {"elective_group": _training_elective_group_to_dict(group)},
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def training_program_mandatory_groups_api(request, program_id):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        program = TrainingProgram.objects.get(id=program_id)
    except TrainingProgram.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy chương trình đào tạo."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    locked = _ensure_training_program_editable(program)
    if locked:
        return locked

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    group_code = str(payload.get("group_code", "")).strip().upper()
    try:
        required_credits = int(payload.get("required_credits", 0))
    except (TypeError, ValueError):
        required_credits = 0

    if not group_code:
        return JsonResponse(
            {"error": "Vui lòng nhập mã nhóm bắt buộc."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if required_credits <= 0:
        return JsonResponse(
            {"error": "Tín chỉ phải đạt của nhóm phải lớn hơn 0."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if TrainingProgramMandatoryGroup.objects.filter(program=program, group_code=group_code).exists():
        return JsonResponse(
            {"error": "Mã nhóm đã tồn tại trong chương trình."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    max_order = (
        TrainingProgramMandatoryGroup.objects.filter(program=program)
        .aggregate(Max("display_order"))
        .get("display_order__max")
    )

    group = TrainingProgramMandatoryGroup.objects.create(
        program=program,
        group_code=group_code,
        required_credits=required_credits,
        display_order=int(max_order or 0) + 1,
    )
    _log_training_history(
        request,
        program=program,
        action_key="create_group",
        content=(
            f"{_format_training_program_title(program)} | Nhóm bắt buộc: "
            f"{group.group_code} ({group.required_credits} TC)"
        ),
    )
    return JsonResponse(
        {"mandatory_group": _training_mandatory_group_to_dict(group)},
        status=201,
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["PUT", "DELETE"])
@login_required(login_url="webs:signin")
def training_program_mandatory_group_detail_api(request, group_id):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        group = TrainingProgramMandatoryGroup.objects.get(id=group_id)
    except TrainingProgramMandatoryGroup.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy nhóm bắt buộc."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    locked = _ensure_training_program_editable(group.program)
    if locked:
        return locked

    if request.method == "DELETE":
        program = group.program
        group_code_snapshot = group.group_code
        required_credits_snapshot = group.required_credits
        _log_training_history(
            request,
            program=program,
            action_key="delete_group",
            content=(
                f"{_format_training_program_title(program)} | Xóa nhóm bắt buộc: "
                f"{group_code_snapshot} ({required_credits_snapshot} TC)"
            ),
        )
        deleted_courses, _ = TrainingProgramCourse.objects.filter(mandatory_group=group).delete()
        group.delete()
        return JsonResponse({"ok": True, "deleted_courses": deleted_courses})

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    group_code = str(payload.get("group_code", group.group_code)).strip().upper()
    try:
        required_credits = int(payload.get("required_credits", group.required_credits))
    except (TypeError, ValueError):
        required_credits = group.required_credits

    if not group_code:
        return JsonResponse(
            {"error": "Vui lòng nhập mã nhóm bắt buộc."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if required_credits <= 0:
        return JsonResponse(
            {"error": "Tín chỉ phải đạt của nhóm phải lớn hơn 0."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if (
        TrainingProgramMandatoryGroup.objects.filter(program=group.program, group_code=group_code)
        .exclude(id=group.id)
        .exists()
    ):
        return JsonResponse(
            {"error": "Mã nhóm đã tồn tại trong chương trình."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    group.group_code = group_code
    group.required_credits = required_credits
    group.save(update_fields=["group_code", "required_credits", "updated_at"])
    TrainingProgramCourse.objects.filter(mandatory_group=group).update(mandatory_group_name=group_code)
    _log_training_history(
        request,
        program=group.program,
        action_key="update_group",
        content=(
            f"{_format_training_program_title(group.program)} | Nhóm bắt buộc: "
            f"{group.group_code} ({group.required_credits} TC)"
        ),
    )
    return JsonResponse(
        {"mandatory_group": _training_mandatory_group_to_dict(group)},
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["PUT"])
@login_required(login_url="webs:signin")
def training_program_detail_api(request, program_id):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        program = TrainingProgram.objects.get(id=program_id)
    except TrainingProgram.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy chương trình đào tạo."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    locked = _ensure_training_program_editable(program)
    if locked:
        return locked

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    def _read_positive_int(key, fallback):
        raw_value = payload.get(key, fallback)
        try:
            parsed = int(raw_value)
        except (TypeError, ValueError):
            parsed = fallback
        return max(parsed, 0)

    required_credits = _read_positive_int("required_credits", program.required_credits)
    mandatory_credits = _read_positive_int("mandatory_credits", program.mandatory_credits)
    elective_credits = _read_positive_int("elective_credits", program.elective_credits)
    planned_semesters = _read_positive_int("planned_semesters", program.planned_semesters)
    major = str(payload.get("major", program.major)).strip()
    cohort = str(payload.get("cohort", program.cohort)).strip().upper()
    academic_year = _normalize_academic_year(payload.get("academic_year", program.academic_year))

    if not major or not cohort or not academic_year:
        return JsonResponse(
            {"error": "Vui lòng nhập đầy đủ chuyên ngành, lớp/khóa và niên khóa."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if (
        TrainingProgram.objects.filter(major=major, cohort=cohort, academic_year=academic_year)
        .exclude(id=program.id)
        .exists()
    ):
        return JsonResponse(
            {"error": "Ch??ng tr?nh v?i chuy?n ng?nh, l?p/kho? v? ni?n kh?a n?y ?? t?n t?i."},
            status=409,
            json_dumps_params={"ensure_ascii": False},
        )

    if required_credits <= 0 or mandatory_credits <= 0 or elective_credits <= 0 or planned_semesters <= 0:
        return JsonResponse(
            {"error": "Vui lòng nhập đầy đủ các chỉ tiêu lớn hơn 0."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if mandatory_credits + elective_credits > required_credits:
        return JsonResponse(
            {"error": "Tổng tín chỉ bắt buộc và tự chọn không được vượt quá tín chỉ yêu cầu."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    min_elective_credits = min(int(program.min_elective_credits), elective_credits)

    program.required_credits = required_credits
    program.mandatory_credits = mandatory_credits
    program.elective_credits = elective_credits
    program.planned_semesters = planned_semesters
    program.min_elective_credits = min_elective_credits
    program.major = major
    program.cohort = cohort
    program.academic_year = academic_year
    program.save(
        update_fields=[
            "major",
            "cohort",
            "academic_year",
            "required_credits",
            "mandatory_credits",
            "elective_credits",
            "planned_semesters",
            "min_elective_credits",
            "updated_at",
        ]
    )
    _log_training_history(
        request,
        program=program,
        action_key="update_program",
        content=_format_training_program_title(program),
    )

    return JsonResponse(
        {"program": _training_program_to_dict(program)},
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def training_program_publish_api(request, program_id):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        program = TrainingProgram.objects.get(id=program_id)
    except TrainingProgram.DoesNotExist:
        return JsonResponse(
            {"error": "KhÃƒÂ´ng tÃƒÂ¬m thÃ¡ÂºÂ¥y chÃ†Â°Ã†Â¡ng trÃƒÂ¬nh Ã¯Â¿Â½'ÃƒÂ o tÃ¡ÂºÂ¡o."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )

    payload = _build_training_program_payload(program)
    stats = payload.get("stats") or {}
    if not bool(stats.get("is_valid")):
        required_credits = int(stats.get("required_credits") or 0)
        total_actual_credits = int(stats.get("total_actual_credits") or 0)
        mandatory_credits = int(stats.get("mandatory_credits") or 0)
        mandatory_actual_credits = int(stats.get("mandatory_actual_credits") or 0)
        elective_credits = int(stats.get("elective_credits") or 0)
        elective_actual_credits = int(stats.get("elective_actual_credits") or 0)

        if required_credits <= 0 or mandatory_credits <= 0 or elective_credits <= 0:
            return JsonResponse(
                {
                    "error": (
                        "Chương trình chưa thiết lập đầy đủ chỉ tiêu tín chỉ "
                        "(tï¿½.ng, báº¯t buï¿½Tc, tá»± chá»n)."
                    )
                },
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        issues = []
        if total_actual_credits < required_credits:
            issues.append(
                f"Tổng tín chỉ chưa đủ ({total_actual_credits}/{required_credits})."
            )
        if mandatory_actual_credits < mandatory_credits:
            issues.append(
                f"Tín chỉ bắt buộc chưa đủ ({mandatory_actual_credits}/{mandatory_credits})."
            )
        if elective_actual_credits < elective_credits:
            issues.append(
                f"Tín chỉ tự chọn chưa đủ ({elective_actual_credits}/{elective_credits})."
            )
        message = "Chương trình chưa đủ điều kiện công bố."
        if issues:
            message = message + " " + " ".join(issues)
        return JsonResponse(
            {"error": message},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    program.is_published = True
    program.is_restored = False
    program.save(update_fields=["is_published", "is_restored", "updated_at"])
    _log_training_history(
        request,
        program=program,
        action_key="publish_program",
        content=_format_training_program_title(program),
    )
    return JsonResponse(
        {"program": _training_program_to_dict(program)},
        json_dumps_params={"ensure_ascii": False},
    )


# =========================================================
@login_required(login_url="webs:signin")
def subject_management(request):
    if not request.user.is_staff:
        return redirect("webs:signin")

    return render(request, "adminpanel/subject-management/subject-management.html")


def _staff_only(request):
    if not request.user.is_authenticated or not request.user.is_staff:
        return JsonResponse(
            {"error": "Báº¡n khÃ´ng cÃ³ quyá»n thá»±c hi?n thao tÃ¡c nÃ y."},
            status=403,
            json_dumps_params={"ensure_ascii": False},
        )
    return None


def _ensure_training_program_editable(program):
    if not program:
        return JsonResponse(
            {"error": "KhÃƒÂ´ng tÃƒÂ¬m thÃ¡ÂºÂ¥y chÃ†Â°Ã†Â¡ng trÃƒÂ¬nh Ã¯Â¿Â½'ÃƒÂ o tÃ¡ÂºÂ¡o."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    if bool(getattr(program, "is_published", False)):
        return JsonResponse(
            {
                "error": (
                    "Chương trình đang ở trạng thái đã công bố. "
                    "Vui lòng vào Cập nhật lịch sử để Khôi phục về nháp trước khi chỉnh sửa."
                )
            },
            status=409,
            json_dumps_params={"ensure_ascii": False},
        )
    return None


def _subject_to_dict(subject):
    return {
        "id": subject.id,
        "subject_code": subject.subject_code,
        "subject_name": subject.subject_name,
        "credits": subject.credits,
        "total_periods": int(getattr(subject, "total_periods", 0) or 0),
        "course_type": str(getattr(subject, "course_type", Subject.COURSE_TYPE_BB) or Subject.COURSE_TYPE_BB),
        "course_type_display": (
            subject.get_course_type_display()
            if hasattr(subject, "get_course_type_display")
            else "Bắt buộc"
        ),
        "academic_year": subject.academic_year,
        "semester": subject.semester,
        "prerequisites": subject.prerequisites,
        "corequisites": subject.corequisites,
        "knowledge_block": subject.knowledge_block,
        "knowledge_block_display": subject.get_knowledge_block_display(),
        "is_active": bool(subject.is_active),
        "major": subject.major,
        "description": subject.description,
    }


def _normalize_excel_column_name(value):
    text = str(value).strip().lower()
    return re.sub(r"\s+", "_", text)


def _to_int_or_default(value, default):
    try:
        if value is None or str(value).strip() == "":
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _normalize_subject_codes(value):
    if value is None:
        return ""

    text = str(value).strip()
    if not text or text.lower() == "nan":
        return ""

    tokens = re.split(r"[,;\n\r]+", text)
    cleaned = []
    for token in tokens:
        code = token.strip().upper()
        if code and code != "NAN" and code not in cleaned:
            cleaned.append(code)
    return ",".join(cleaned)


def _normalize_subject_course_type(value, default=Subject.COURSE_TYPE_BB):
    text = str(value or "").strip().upper()
    if ":" in text:
        text = text.split(":", 1)[1].strip().upper()
    if not text:
        return default
    if text in {"BB", "BAT_BUOC", "BẮT_BUỘC", "BẮT BUỘC", "BAT BUOC"}:
        return Subject.COURSE_TYPE_BB
    if text in {"TC", "TU_CHON", "TỰ_CHỌN", "TỰ CHỌN", "TU CHON"}:
        return Subject.COURSE_TYPE_TC
    return default


def _normalize_total_periods_value(value, default=0):
    text = str(value or "").strip()
    if not text:
        return int(default or 0)
    if ":" in text:
        text = text.split(":", 1)[1].strip()
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return int(default or 0)
    try:
        return int(float(match.group(0)))
    except (TypeError, ValueError):
        return int(default or 0)


def _normalize_subject_by_code(
    *,
    subject_code,
    subject_name,
    credits,
    total_periods,
    course_type,
    academic_year,
    semester,
    prerequisites,
    corequisites,
    knowledge_block,
    is_active=True,
    major="",
    description="",
    allow_update=False,
):
    """
    Chống tạo duplicate Subject theo mã môn:
    - Mã đã tồn tại: dùng lại Subject hiện có.
    - allow_update=True: cho phép cập nhật metadata chuẩn từ nguồn import.
    """
    normalized_code = str(subject_code or "").strip().upper()
    existing = Subject.objects.filter(subject_code=normalized_code).order_by("id").first()
    if existing is None:
        created = Subject.objects.create(
            subject_code=normalized_code,
            subject_name=str(subject_name or "").strip(),
            credits=int(credits or 0),
            total_periods=max(int(total_periods or 0), 0),
            course_type=_normalize_subject_course_type(course_type),
            academic_year=str(academic_year or "").strip(),
            semester=max(int(semester or 0), 1),
            prerequisites=str(prerequisites or "").strip(),
            corequisites=str(corequisites or "").strip(),
            knowledge_block=str(knowledge_block or Subject.KNOWLEDGE_BLOCK_DAI_CUONG).strip(),
            is_active=bool(is_active),
            major=str(major or "").strip(),
            description=str(description or "").strip(),
        )
        return created, True, False, "created"

    changed = False
    if allow_update:
        update_fields = []
        desired_values = {
            "subject_name": str(subject_name or "").strip(),
            "credits": int(credits or 0),
            "total_periods": max(int(total_periods or 0), 0),
            "course_type": _normalize_subject_course_type(course_type),
            "academic_year": str(academic_year or "").strip(),
            "semester": max(int(semester or 0), 1),
            "prerequisites": str(prerequisites or "").strip(),
            "corequisites": str(corequisites or "").strip(),
            "knowledge_block": str(knowledge_block or Subject.KNOWLEDGE_BLOCK_DAI_CUONG).strip(),
            "is_active": bool(is_active),
            "description": str(description or "").strip(),
        }
        for field_name, desired in desired_values.items():
            if getattr(existing, field_name) != desired:
                setattr(existing, field_name, desired)
                update_fields.append(field_name)
        # Giữ major hiện tại của subject chính để không làm lệch dữ liệu legacy đang dùng.
        if update_fields:
            existing.save(update_fields=update_fields + ["updated_at"])
            changed = True
    return existing, False, changed, "reused"


def _sync_subject_open_sections_status(subject):
    setting = GeneralSetting.objects.order_by("-updated_at", "-id").first()
    if not setting:
        return 0

    academic_year, _year_source, _configured_year = _resolve_effective_current_academic_year(setting)
    semester = int(setting.default_semester or 0)
    if not academic_year or semester <= 0:
        return 0

    next_status = OpenCourseSection.STATUS_OPEN if subject.is_active else OpenCourseSection.STATUS_CLOSED
    return OpenCourseSection.objects.filter(
        subject=subject,
        academic_year=academic_year,
        semester=semester,
    ).exclude(status=next_status).update(status=next_status)


def _subject_has_related_usage(subject):
    """Kiểm tra môn đã từng phát sinh dữ liệu nghiệp vụ liên quan hay chưa."""
    if not subject:
        return False
    for relation in getattr(subject._meta, "related_objects", []):
        accessor_name = relation.get_accessor_name()
        if not accessor_name:
            continue
        related_manager = getattr(subject, accessor_name, None)
        if related_manager is None:
            continue
        try:
            if related_manager.exists():
                return True
        except Exception:
            continue
    return False


def _collect_subject_usage_diagnostics(subject):
    """Thu thập số lượng tham chiếu theo từng quan hệ để hỗ trợ chẩn đoán delete."""
    diagnostics = []
    if not subject:
        return diagnostics

    for relation in getattr(subject._meta, "related_objects", []):
        accessor_name = relation.get_accessor_name()
        if not accessor_name:
            continue
        related_manager = getattr(subject, accessor_name, None)
        if related_manager is None:
            continue

        related_model = getattr(relation, "related_model", None)
        model_label = str(getattr(getattr(related_model, "_meta", None), "label", "") or "")
        table_name = str(getattr(getattr(related_model, "_meta", None), "db_table", "") or "")
        item = {
            "accessor": accessor_name,
            "model": model_label,
            "table": table_name,
            "count": 0,
            "error": "",
        }
        try:
            item["count"] = int(related_manager.count() or 0)
        except Exception as exc:
            item["error"] = str(exc)
        diagnostics.append(item)

    diagnostics.sort(key=lambda row: (str(row.get("table", "")), str(row.get("accessor", ""))))
    return diagnostics


def _deactivate_subject_from_source(subject):
    """Ngưng sử dụng môn khỏi kho nguồn, giữ nguyên dữ liệu đã áp dụng."""
    if bool(subject.is_active):
        subject.is_active = False
        subject.save(update_fields=["is_active", "updated_at"])
        _sync_subject_open_sections_status(subject)
    return subject


@require_http_methods(["GET", "POST"])
@login_required(login_url="webs:signin")
def subjects_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    if request.method == "GET":
        query = request.GET.get("q", "").strip()
        include_inactive = str(request.GET.get("include_inactive", "")).strip().lower() in {"1", "true", "yes"}
        subjects_qs = Subject.objects.all()
        if not include_inactive:
            subjects_qs = subjects_qs.filter(is_active=True)
        if query:
            subjects_qs = subjects_qs.filter(
                Q(subject_code__icontains=query) | Q(subject_name__icontains=query)
            )

        subjects = [_subject_to_dict(subject) for subject in subjects_qs.order_by("subject_code")]
        return JsonResponse(
            {"subjects": subjects, "total": len(subjects)},
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    subject_code = str(payload.get("subject_code", "")).strip().upper()
    subject_name = str(payload.get("subject_name", "")).strip()
    prerequisites = _normalize_subject_codes(payload.get("prerequisites", ""))
    corequisites = _normalize_subject_codes(payload.get("corequisites", ""))
    major = str(payload.get("major", "")).strip()
    description = str(payload.get("description", "")).strip()
    academic_year = str(payload.get("academic_year", "")).strip()
    knowledge_block = str(payload.get("knowledge_block", Subject.KNOWLEDGE_BLOCK_DAI_CUONG)).strip()
    is_active = bool(payload.get("is_active", True))

    try:
        credits = int(payload.get("credits", 0))
    except (TypeError, ValueError):
        credits = 0
    total_periods = _normalize_total_periods_value(payload.get("total_periods", 0), 0)
    try:
        semester = int(payload.get("semester", 1))
    except (TypeError, ValueError):
        semester = 1
    course_type = _normalize_subject_course_type(payload.get("course_type", Subject.COURSE_TYPE_BB))

    if not subject_code or not subject_name or credits <= 0 or semester <= 0:
        return JsonResponse(
            {"error": "Vui lÃ²ng nháº­p ï¿½'áº§y ï¿½'á»§ mÃ£ mÃ´n, tÃªn mÃ´n, tÃ­n ch? vÃ  há»c ká»³ há»£p l?."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if knowledge_block not in dict(Subject.KNOWLEDGE_BLOCK_CHOICES):
        knowledge_block = Subject.KNOWLEDGE_BLOCK_DAI_CUONG

    subject, created, _changed, action = _normalize_subject_by_code(
        subject_code=subject_code,
        subject_name=subject_name,
        credits=credits,
        total_periods=max(int(total_periods or 0), 0),
        course_type=course_type,
        academic_year=academic_year,
        semester=semester,
        prerequisites=prerequisites,
        corequisites=corequisites,
        knowledge_block=knowledge_block,
        is_active=is_active,
        major=major,
        description=description,
        allow_update=False,
    )

    return JsonResponse(
        {
            "subject": _subject_to_dict(subject),
            "created": bool(created),
            "warning": (
                f"Mã môn {subject_code} đã tồn tại (Subject ID {subject.id}), hệ thống dùng lại bản ghi hiện có."
                if action == "reused"
                else ""
            ),
        },
        status=201 if created else 200,
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["PUT", "DELETE"])
@login_required(login_url="webs:signin")
def subject_detail_api(request, subject_id):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        subject = Subject.objects.get(id=subject_id)
    except Subject.DoesNotExist:
        return JsonResponse(
            {"error": "KhÃ´ng tÃ¬m tháº¥y mÃ´n há»c."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )

    if request.method == "DELETE":
        usage_diagnostics = _collect_subject_usage_diagnostics(subject)
        has_related_usage = any(int(item.get("count", 0) or 0) > 0 for item in usage_diagnostics)

        if has_related_usage:
            _deactivate_subject_from_source(subject)
            return JsonResponse(
                {
                    "ok": True,
                    "mode": "deactivated",
                    "message": "Môn học đã được ngưng sử dụng khỏi kho môn học.",
                    "usage_diagnostics": usage_diagnostics,
                },
                json_dumps_params={"ensure_ascii": False},
            )

        try:
            with transaction.atomic():
                subject.delete()
        except IntegrityError as exc:
            _deactivate_subject_from_source(subject)
            return JsonResponse(
                {
                    "ok": True,
                    "mode": "deactivated",
                    "message": "Môn học đã được ngưng sử dụng khỏi kho môn học.",
                    "reason": "delete_integrity_error",
                    "exception": str(exc),
                    "usage_diagnostics": usage_diagnostics,
                },
                json_dumps_params={"ensure_ascii": False},
            )
        except Exception as exc:
            try:
                _deactivate_subject_from_source(subject)
                return JsonResponse(
                    {
                        "ok": True,
                        "mode": "deactivated",
                        "message": "Môn học đã được ngưng sử dụng khỏi kho môn học.",
                        "reason": "delete_exception_fallback_deactivated",
                        "exception": str(exc),
                        "usage_diagnostics": usage_diagnostics,
                    },
                    json_dumps_params={"ensure_ascii": False},
                )
            except Exception as deactivate_exc:
                return JsonResponse(
                    {
                        "error": "Không thể xử lý xóa/ngưng sử dụng môn học.",
                        "reason": "delete_and_deactivate_failed",
                        "delete_exception": str(exc),
                        "deactivate_exception": str(deactivate_exc),
                        "usage_diagnostics": usage_diagnostics,
                    },
                    status=500,
                    json_dumps_params={"ensure_ascii": False},
                )

        return JsonResponse(
            {
                "ok": True,
                "mode": "deleted",
                "message": "Xóa môn học thành công.",
                "usage_diagnostics": usage_diagnostics,
            },
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    subject_code = str(payload.get("subject_code", "")).strip().upper()
    subject_name = str(payload.get("subject_name", "")).strip()
    prerequisites = _normalize_subject_codes(payload.get("prerequisites", ""))
    corequisites = _normalize_subject_codes(payload.get("corequisites", ""))
    major = str(payload.get("major", "")).strip()
    description = str(payload.get("description", "")).strip()
    academic_year = str(payload.get("academic_year", "")).strip()
    knowledge_block = str(payload.get("knowledge_block", Subject.KNOWLEDGE_BLOCK_DAI_CUONG)).strip()
    is_active = bool(payload.get("is_active", subject.is_active))

    try:
        credits = int(payload.get("credits", 0))
    except (TypeError, ValueError):
        credits = 0
    total_periods = _normalize_total_periods_value(
        payload.get("total_periods", getattr(subject, "total_periods", 0) or 0),
        int(getattr(subject, "total_periods", 0) or 0),
    )
    try:
        semester = int(payload.get("semester", 1))
    except (TypeError, ValueError):
        semester = 1
    course_type = _normalize_subject_course_type(
        payload.get("course_type", getattr(subject, "course_type", Subject.COURSE_TYPE_BB))
    )

    if not subject_code or not subject_name or credits <= 0 or semester <= 0:
        return JsonResponse(
            {"error": "Vui lÃ²ng nháº­p ï¿½'áº§y ï¿½'á»§ mÃ£ mÃ´n, tÃªn mÃ´n, tÃ­n ch? vÃ  há»c ká»³ há»£p l?."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if knowledge_block not in dict(Subject.KNOWLEDGE_BLOCK_CHOICES):
        knowledge_block = Subject.KNOWLEDGE_BLOCK_DAI_CUONG

    if Subject.objects.filter(subject_code=subject_code).exclude(id=subject.id).exists():
        return JsonResponse(
            {"error": f"Mã môn {subject_code} đã tồn tại ở Subject khác. Không thể tạo duplicate mới."},
            status=409,
            json_dumps_params={"ensure_ascii": False},
        )

    previous_is_active = bool(subject.is_active)

    subject.subject_code = subject_code
    subject.subject_name = subject_name
    subject.credits = credits
    subject.total_periods = max(int(total_periods or 0), 0)
    subject.course_type = course_type
    subject.academic_year = academic_year
    subject.semester = semester
    subject.prerequisites = prerequisites
    subject.corequisites = corequisites
    subject.knowledge_block = knowledge_block
    subject.is_active = is_active
    subject.major = major
    subject.description = description
    subject.save()
    if previous_is_active != bool(subject.is_active):
        _sync_subject_open_sections_status(subject)

    return JsonResponse(
        {"subject": _subject_to_dict(subject)},
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def subjects_import_excel_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    upload = request.FILES.get("file")
    if not upload:
        return JsonResponse(
            {"error": "Vui lÃ²ng chá»n file Excel ï¿½'ï¿½f nháº­p."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if not upload.name.lower().endswith((".xlsx", ".xls")):
        return JsonResponse(
            {"error": "Äï¿½<nh dáº¡ng file khÃ´ng há»£p l?. Ch? hï¿½- trá»£ .xlsx hoáº·c .xls."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        import pandas as pd
    except ImportError:
        return JsonResponse(
            {"error": "Thiáº¿u thÆ° vi?n pandas/openpyxl ï¿½'ï¿½f ï¿½'á»c Excel."},
            status=500,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        df = pd.read_excel(upload)
    except Exception:
        return JsonResponse(
            {"error": "KhÃ´ng ï¿½'á»c ï¿½'Æ°á»£c file Excel. Vui lÃ²ng kiï¿½fm tra nï¿½Ti dung file."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if df.empty:
        return JsonResponse(
            {"error": "File Excel khÃƒÂ´ng cÃƒÂ³ dÃ¡Â»Â¯ liï¿½?u."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    normalized_columns = {_normalize_excel_column_name(col): col for col in df.columns}

    def pick_column(*aliases):
        for alias in aliases:
            key = _normalize_excel_column_name(alias)
            if key in normalized_columns:
                return normalized_columns[key]
        return None

    col_subject_code = pick_column("subject_code", "ma_mon", "mÃƒÂ£_mÃƒÂ´n", "ma_mon_hoc", "mÃ£_mÃ´n_há»c")
    col_subject_name = pick_column("subject_name", "ten_mon", "tÃƒÂªn_mÃƒÂ´n", "ten_mon_hoc", "tÃªn_mÃ´n_há»c")
    col_credits = pick_column("credits", "tin_chi", "tÃ­n_chï¿½?")
    col_total_periods = pick_column(
        "total_periods",
        "total_hours",
        "tong_so_tiet",
        "tong_tiet",
        "so_tiet",
        "ts",
    )
    col_course_type = pick_column(
        "course_type",
        "component_type",
        "loai_hoc_phan",
        "hoc_phan",
        "hp",
    )
    col_academic_year = pick_column("academic_year", "nam_hoc", "nï¿½fm_há»c")
    col_semester = pick_column("semester", "hoc_ky", "há»c_ká»³")
    col_prerequisites = pick_column("prerequisites", "hoc_truoc", "há»c_trÆ°ï¿½>c")
    col_corequisites = pick_column("corequisites", "song_hanh", "song_hÃƒÂ nh")
    col_knowledge_block = pick_column("knowledge_block", "khoi_kien_thuc", "khÃ¯Â¿Â½'i_kiÃ¡ÂºÂ¿n_thÃ¡Â»Â©c")
    col_major = pick_column("major", "chuyen_nganh", "chuyÃƒÂªn_ngÃƒÂ nh")

    required_missing = []
    if not col_subject_code:
        required_missing.append("subject_code / mÃƒÂ£_mÃƒÂ´n")
    if not col_subject_name:
        required_missing.append("subject_name / tÃƒÂªn_mÃƒÂ´n")
    if not col_credits:
        required_missing.append("credits / tÃ­n_chï¿½?")

    if required_missing:
        return JsonResponse(
            {"error": f"ThiÃ¡ÂºÂ¿u cÃ¯Â¿Â½Tt bÃ¡ÂºÂ¯t buÃ¯Â¿Â½Tc: {', '.join(required_missing)}."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    knowledge_map = {
        "dai_cuong": Subject.KNOWLEDGE_BLOCK_DAI_CUONG,
        "Ã¯Â¿Â½'Ã¡ÂºÂ¡i_cÃ†Â°Ã†Â¡ng": Subject.KNOWLEDGE_BLOCK_DAI_CUONG,
        "dai cuong": Subject.KNOWLEDGE_BLOCK_DAI_CUONG,
        "Ã¯Â¿Â½'Ã¡ÂºÂ¡i cÃ†Â°Ã†Â¡ng": Subject.KNOWLEDGE_BLOCK_DAI_CUONG,
        "co_so_nganh": Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH,
        "cÃ†Â¡_sÃ¯Â¿Â½Y_ngÃƒÂ nh": Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH,
        "co so nganh": Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH,
        "cÃ†Â¡ sÃ¯Â¿Â½Y ngÃƒÂ nh": Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH,
        "chuyen_nganh": Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH,
        "chuyÃƒÂªn_ngÃƒÂ nh": Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH,
        "chuyen nganh": Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH,
        "chuyÃƒÂªn ngÃƒÂ nh": Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH,
    }

    imported_count = 0
    updated_count = 0
    reused_count = 0
    errors = []
    warnings = []

    for index, row in df.iterrows():
        excel_row = index + 2
        subject_code = str(row.get(col_subject_code, "")).strip().upper()
        subject_name = str(row.get(col_subject_name, "")).strip()
        credits = _to_int_or_default(row.get(col_credits), 0)

        if not subject_code or not subject_name or credits <= 0:
            errors.append(f"Dòng {excel_row}: thiÃ¡ÂºÂ¿u mÃƒÂ£ mÃƒÂ´n/tÃƒÂªn mÃƒÂ´n/tÃƒÂ­n chï¿½? hÃ¡Â»Â£p lï¿½?.")
            continue

        academic_year = str(row.get(col_academic_year, "")).strip() if col_academic_year else ""
        semester = _to_int_or_default(row.get(col_semester), 1) if col_semester else 1
        if semester <= 0:
            semester = 1
        total_periods = _normalize_total_periods_value(row.get(col_total_periods), 0) if col_total_periods else 0
        if total_periods < 0:
            total_periods = 0
        course_type = _normalize_subject_course_type(
            row.get(col_course_type, Subject.COURSE_TYPE_BB) if col_course_type else Subject.COURSE_TYPE_BB
        )

        prerequisites = _normalize_subject_codes(row.get(col_prerequisites, "")) if col_prerequisites else ""
        corequisites = _normalize_subject_codes(row.get(col_corequisites, "")) if col_corequisites else ""
        major = str(row.get(col_major, "")).strip() if col_major else ""

        knowledge_block = Subject.KNOWLEDGE_BLOCK_DAI_CUONG
        if col_knowledge_block:
            raw_block = str(row.get(col_knowledge_block, "")).strip()
            normalized_block = _normalize_excel_column_name(raw_block).replace("_", " ")
            knowledge_block = knowledge_map.get(
                normalized_block,
                knowledge_map.get(raw_block.lower(), Subject.KNOWLEDGE_BLOCK_DAI_CUONG),
            )

        subject, created, changed, action = _normalize_subject_by_code(
            subject_code=subject_code,
            subject_name=subject_name,
            credits=credits,
            total_periods=total_periods,
            course_type=course_type,
            academic_year=academic_year,
            semester=semester,
            prerequisites=prerequisites,
            corequisites=corequisites,
            knowledge_block=knowledge_block,
            is_active=True,
            major=major,
            description="",
            allow_update=True,
        )
        if created:
            imported_count += 1
        else:
            if changed:
                updated_count += 1
            else:
                reused_count += 1
            if action == "reused":
                warnings.append(
                    f"Dòng {excel_row}: mã môn {subject_code} đã tồn tại (Subject ID {subject.id}), dùng lại bản ghi hiện có."
                )

    status_code = 200 if not errors else 207
    return JsonResponse(
        {
            "imported": imported_count,
            "updated": updated_count,
            "reused": reused_count,
            "warnings": warnings,
            "errors": errors,
        },
        status=status_code,
        json_dumps_params={"ensure_ascii": False},
    )


# =========================================================
@login_required(login_url="webs:signin")
def student_management(request):
    if not request.user.is_staff:
        return redirect("webs:signin")

    return render(request, "adminpanel/student-management/student-management.html")


# =========================================================
def _format_student_academic_year_display(raw_value):
    normalized = _normalize_academic_year(raw_value)
    matched = re.match(r"^(\d{4})-(\d{4})$", normalized)
    if matched:
        return f"{matched.group(1)} - {matched.group(2)}"
    return str(raw_value or "").strip()


def _resolve_student_academic_year_display(student):
    # Ã†Â¯u tiÃƒÂªn nguÃ¯Â¿Â½"n trÃ¡Â»Â±c tiÃ¡ÂºÂ¿p trÃƒÂªn Student nÃ¡ÂºÂ¿u cÃƒÂ³.
    direct_year = _format_student_academic_year_display(getattr(student, "academic_year", ""))
    if direct_year:
        return direct_year

    # Fallback: lÃ¡ÂºÂ¥y tÃ¡Â»Â« model liÃƒÂªn kÃ¡ÂºÂ¿t (nÃ¡ÂºÂ¿u cÃƒÂ³ FK chÃ¡Â»Â©a academic_year).
    for field in getattr(student._meta, "fields", []):
        if not getattr(field, "is_relation", False) or not getattr(field, "many_to_one", False):
            continue
        related_obj = getattr(student, field.name, None)
        related_year = _format_student_academic_year_display(getattr(related_obj, "academic_year", ""))
        if related_year:
            return related_year

    return ""


def _student_model_has_field(field_name):
    return any(getattr(field, "name", "") == field_name for field in Student._meta.fields)


def _infer_student_class_name(student_code=""):
    code_text = str(student_code or "").strip().upper()
    base_year = 0

    full_match = re.match(r"^20(\d{2})", code_text)
    if full_match:
        base_year = int(full_match.group(1))
    else:
        short_match = re.match(r"^(\d{2})", code_text)
        if short_match:
            base_year = int(short_match.group(1))

    if base_year <= 0:
        return ""

    # Quy Ã†Â°Ã¯Â¿Â½>c nÃ¯Â¿Â½Ti bÃ¯Â¿Â½T: mÃƒÂ£ tuyÃ¯Â¿Â½fn sinh xx -> lÃ¯Â¿Â½>p (xx + 3)TH01 (vÃƒÂ­ dÃ¡Â»Â¥ 25 -> 28TH01).
    cohort = (base_year + 3) % 100
    return f"{cohort:02d}TH01"


def _ensure_student_class_name(student, save_if_missing=False):
    current = str(getattr(student, "class_name", "") or "").strip()
    if current:
        return current
    inferred = _infer_student_class_name(getattr(student, "student_code", ""))
    if inferred and save_if_missing:
        student.class_name = inferred
        student.save(update_fields=["class_name", "updated_at"])
    return inferred


def _infer_student_academic_year(student_code="", class_name=""):
    code_text = str(student_code or "").strip().upper()
    class_text = str(class_name or "").strip().upper()

    start_year = 0

    # Ã†Â¯u tiÃƒÂªn student_code: vÃƒÂ­ dÃ¡Â»Â¥ 25xxxx -> 2025, 2025xxxx -> 2025.
    match_full = re.match(r"^20(\d{2})", code_text)
    if match_full:
        start_year = 2000 + int(match_full.group(1))
    else:
        match_short = re.match(r"^(\d{2})", code_text)
        if match_short:
            start_year = 2000 + int(match_short.group(1))

    # Fallback theo lÃ¯Â¿Â½>p nÃ¡ÂºÂ¿u student_code khÃƒÂ´ng tÃƒÂ¡ch Ã¯Â¿Â½'Ã†Â°Ã¡Â»Â£c.
    if start_year <= 0:
        class_full = re.search(r"\b(20\d{2})\b", class_text)
        if class_full:
            start_year = int(class_full.group(1))
        else:
            class_short = re.search(r"\bK?(\d{2})(?:TH\d{2})?\b", class_text, flags=re.IGNORECASE)
            if class_short:
                start_year = 2000 + int(class_short.group(1))

    if 2000 <= start_year <= 2100:
        return f"{start_year}-{start_year + 4}"
    return ""


def _ensure_student_academic_year(student, save_if_missing=False):
    current = _normalize_academic_year(getattr(student, "academic_year", ""))
    if current:
        return current
    inferred = _infer_student_academic_year(
        student_code=getattr(student, "student_code", ""),
        class_name=getattr(student, "class_name", ""),
    )
    if inferred and save_if_missing and _student_model_has_field("academic_year"):
        student.academic_year = inferred
        student.save(update_fields=["academic_year", "updated_at"])
    return inferred


def _student_to_dict(student):
    published_snapshot_major = ""
    latest_snapshot = (
        MajorSelectionPublishedMajorSnapshot.objects.select_related("period")
        .filter(
            student=student,
            period__status=MajorSelectionPeriod.STATUS_PUBLISHED,
        )
        .exclude(published_major__exact="")
        .order_by("-period__academic_year", "-period__semester", "-updated_at", "-id")
        .first()
    )
    if latest_snapshot:
        published_snapshot_major = str(getattr(latest_snapshot, "published_major", "") or "").strip()
    resolved_major = published_snapshot_major or str(getattr(student, "major", "") or "").strip()

    class _StudentMajorProxy:
        def __init__(self, source_student, major_value):
            self.required_credits = getattr(source_student, "required_credits", 0)
            self.major = major_value
            self.student_code = getattr(source_student, "student_code", "")
            self.class_name = getattr(source_student, "class_name", "")

    student_for_program = _StudentMajorProxy(student, resolved_major)
    matched_program = _resolve_program_for_student(student_for_program)
    cumulative_gpa, earned_credits, required_credits = _calculate_student_metrics_from_scores(
        student,
        program=matched_program,
    )
    graduation_eligible = required_credits > 0 and earned_credits >= required_credits
    normalized_status = (
        Student.ACCOUNT_STATUS_LOCKED
        if str(student.account_status or "").strip() == Student.ACCOUNT_STATUS_LOCKED
        else Student.ACCOUNT_STATUS_ACTIVE
    )
    status_display_map = {
        Student.ACCOUNT_STATUS_ACTIVE: "Äang hoáº¡t ï¿½'ï¿½Tng",
        Student.ACCOUNT_STATUS_LOCKED: "ÄÃ£ khÃ³a",
    }

    return {
        "id": student.id,
        "student_code": student.student_code,
        "full_name": student.full_name,
        "gmail": student.gmail,
        "date_of_birth": student.date_of_birth.isoformat() if student.date_of_birth else "",
        "birth_year": student.date_of_birth.year if student.date_of_birth else None,
        "class_name": _ensure_student_class_name(student),
        "academic_year": _format_student_academic_year_display(_ensure_student_academic_year(student)),
        "major": resolved_major,
        "account_status": normalized_status,
        "account_status_display": status_display_map.get(normalized_status, "Äang hoáº¡t ï¿½'ï¿½Tng"),
        "cumulative_gpa": float(cumulative_gpa),
        "earned_credits": earned_credits,
        "required_credits": required_credits,
        "credits_label": f"{earned_credits}/{required_credits}",
        "is_graduation_eligible": graduation_eligible,
    }


def _extract_student_cohort_hints(student_code, class_name):
    hints = []
    class_text = str(class_name or "").strip()
    if class_text:
        hints.append(class_text)
        upper_class = class_text.upper()
        cohort_match = re.search(r"(\d{2}TH\d{1,2})", upper_class, flags=re.IGNORECASE)
        if cohort_match:
            matched = cohort_match.group(1).upper()
            hints.append(matched)
            short_match = re.fullmatch(r"(\d{2}TH)(\d{1})", matched, flags=re.IGNORECASE)
            long_match = re.fullmatch(r"(\d{2}TH)0(\d{1})", matched, flags=re.IGNORECASE)
            if short_match:
                hints.append(f"{short_match.group(1)}0{short_match.group(2)}".upper())
            if long_match:
                hints.append(f"{long_match.group(1)}{long_match.group(2)}".upper())

    class_match = re.search(r"\bK(\d{2})\b", class_text, flags=re.IGNORECASE)
    if class_match:
        hints.append("K" + class_match.group(1))

    code_match = re.match(r"^20(\d{2})", str(student_code or ""))
    if code_match:
        hints.append("K" + code_match.group(1))

    unique_hints = []
    seen = set()
    for item in hints:
        normalized = str(item or "").strip().lower()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        unique_hints.append(str(item).strip())
    return unique_hints


def _resolve_program_for_student(student):
    major_text = str(student.major or "").strip()
    if not major_text:
        return None

    programs = list(
        TrainingProgram.objects.filter(is_published=True, major__iexact=major_text).order_by("-updated_at", "-id")
    )
    if not programs:
        return None

    selected_program = programs[0]
    cohort_hints = _extract_student_cohort_hints(student.student_code, student.class_name)
    for hint in cohort_hints:
        matched = next(
            (
                program
                for program in programs
                if str(program.cohort or "").strip().lower() == str(hint).strip().lower()
            ),
            None,
        )
        if matched:
            selected_program = matched
            break
    return selected_program


def _score_total(process_score, final_exam_score):
    if process_score is None or final_exam_score is None:
        return None
    return round(float(process_score) * 0.4 + float(final_exam_score) * 0.6, 1)


def _resolve_section_grading_type_map_for_metrics(section_ids):
    normalized_ids = {int(item or 0) for item in (section_ids or []) if int(item or 0) > 0}
    if not normalized_ids:
        return {}

    section_records = defaultdict(list)
    for row in ScoreRecord.objects.filter(section_id__in=normalized_ids).only(
        "section_id",
        "process_score",
        "final_exam_score",
        "published_process_score",
        "published_final_exam_score",
    ):
        section_records[int(row.section_id)].append(row)

    grading_type_map = {}
    for section_id, rows in section_records.items():
        has_final = any(
            item.final_exam_score is not None or item.published_final_exam_score is not None
            for item in rows
        )
        has_process = any(
            item.process_score is not None or item.published_process_score is not None
            for item in rows
        )
        grading_type_map[int(section_id)] = "0_100" if has_final and not has_process else "30_70"
    return grading_type_map


def _calculate_student_metrics_from_scores(student, program=None):
    required_credits = int(getattr(program, "required_credits", 0) or student.required_credits or 0)

    if program:
        courses = list(
            TrainingProgramCourse.objects.filter(program=program).select_related("subject")
        )
        if courses:
            subject_credit_map = {}
            for item in courses:
                subject_credit_map[item.subject_id] = int(item.subject.credits or 0)
            subject_ids = list(subject_credit_map.keys())
            records_qs = (
                ScoreRecord.objects.filter(student=student, section__subject_id__in=subject_ids)
                .select_related("section", "section__subject")
                .order_by("section__subject_id", "-updated_at", "-id")
            )
        else:
            # MÃ¯Â¿Â½Tt sÃ¯Â¿Â½' CTÃ„ÂT published chÃ†Â°a cÃƒÂ³ mapping mÃƒÂ´n.
            # Fallback vÃ¡Â»Â toÃƒÂ n bÃ¯Â¿Â½T Ã¯Â¿Â½'iÃ¯Â¿Â½fm thÃ¡ÂºÂ­t cÃ¡Â»Â§a sinh viÃƒÂªn Ã¯Â¿Â½'Ã¯Â¿Â½f trÃƒÂ¡nh trÃ¡ÂºÂ£ sai 0.00 / 0 TC.
            required_credits = int(student.required_credits or required_credits or 0)
            subject_credit_map = {}
            records_qs = (
                ScoreRecord.objects.filter(student=student)
                .select_related("section", "section__subject")
                .order_by("section__subject_id", "-updated_at", "-id")
            )
    else:
        subject_credit_map = {}
        records_qs = (
            ScoreRecord.objects.filter(student=student)
            .select_related("section", "section__subject")
            .order_by("section__subject_id", "-updated_at", "-id")
        )

    candidate_records = list(records_qs)
    section_grading_type_map = _resolve_section_grading_type_map_for_metrics(
        [int(item.section_id or 0) for item in candidate_records]
    )

    latest_completed_by_subject = {}
    for record in candidate_records:
        subject_id = int(record.section.subject_id or 0)
        if subject_id <= 0 or subject_id in latest_completed_by_subject:
            continue

        grading_type = section_grading_type_map.get(int(record.section_id or 0), "30_70")
        total_score = _score_total_by_grading_type(
            record.process_score,
            record.final_exam_score,
            grading_type=grading_type,
        )
        if total_score is None:
            continue

        credits = subject_credit_map.get(subject_id, int(record.section.subject.credits or 0))
        latest_completed_by_subject[subject_id] = {
            "score": float(total_score),
            "credits": int(max(credits, 0)),
        }

    total_completed_credits = 0
    total_weighted_score = 0.0
    earned_credits = 0
    for item in latest_completed_by_subject.values():
        credits = int(item["credits"] or 0)
        score = float(item["score"] or 0)
        if credits <= 0:
            continue
        total_completed_credits += credits
        total_weighted_score += score * credits
        if score >= 4:
            earned_credits += credits

    cumulative_gpa = round(total_weighted_score / total_completed_credits, 2) if total_completed_credits > 0 else 0.0
    return cumulative_gpa, earned_credits, required_credits


def _calculate_earned_credits_for_program(student, program):
    _, earned_credits, required_credits = _calculate_student_metrics_from_scores(student, program=program)
    return earned_credits, required_credits


def _sync_student_score_metrics(student):
    matched_program = _resolve_program_for_student(student)
    cumulative_gpa, earned_credits, required_credits = _calculate_student_metrics_from_scores(
        student,
        program=matched_program,
    )
    update_fields = []
    if float(student.cumulative_gpa or 0) != float(cumulative_gpa):
        student.cumulative_gpa = cumulative_gpa
        update_fields.append("cumulative_gpa")
    if int(student.earned_credits or 0) != int(earned_credits):
        student.earned_credits = earned_credits
        update_fields.append("earned_credits")
    if int(student.required_credits or 0) != int(required_credits):
        student.required_credits = required_credits
        update_fields.append("required_credits")
    if update_fields:
        student.save(update_fields=update_fields + ["updated_at"])
    return cumulative_gpa, earned_credits, required_credits


def _parse_date_or_none(value):
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _sync_web_student_with_admin_student(student, previous_student_code=""):
    current_code = str(student.student_code or "").strip().upper()
    previous_code = str(previous_student_code or "").strip().upper()

    if not current_code:
        raise ValidationError("MSSV kh?ng h?p l? ?? ??ng b? t?i kho?n ??ng nh?p.")

    web_student = (
        WebStudent.objects.filter(mssv__iexact=current_code)
        .order_by("id")
        .first()
    )
    if web_student is None and previous_code and previous_code != current_code:
        web_student = (
            WebStudent.objects.filter(mssv__iexact=previous_code)
            .order_by("id")
            .first()
        )

    if web_student is None:
        web_student = WebStudent(mssv=current_code)

    web_student.mssv = current_code
    web_student.full_name = student.full_name
    web_student.major = str(student.major or "").strip()
    web_student.date_of_birth = student.date_of_birth
    web_student.email = student.gmail or None

    linked_user = web_student.user
    if linked_user:
        conflict_user = User.objects.filter(username=current_code).exclude(id=linked_user.id).first()
        if conflict_user:
            raise ValidationError(
                f"Kh?ng th? ??ng b? t?i kho?n ??ng nh?p v? MSSV {current_code} ?? ???c d?ng b?i t?i kho?n kh?c."
            )
        user_changed_fields = []
        if linked_user.username != current_code:
            linked_user.username = current_code
            user_changed_fields.append("username")
        normalized_email = student.gmail or ""
        if str(linked_user.email or "") != normalized_email:
            linked_user.email = normalized_email
            user_changed_fields.append("email")
        if user_changed_fields:
            linked_user.save(update_fields=user_changed_fields)
    else:
        existing_user = User.objects.filter(username=current_code, is_staff=False).first()
        if existing_user:
            normalized_email = student.gmail or ""
            if str(existing_user.email or "") != normalized_email:
                existing_user.email = normalized_email
                existing_user.save(update_fields=["email"])
            web_student.user = existing_user

    web_student.save()


def _cleanup_web_student_after_admin_delete(student_code):
    code = str(student_code or "").strip().upper()
    if not code:
        return

    related_students = list(WebStudent.objects.filter(mssv__iexact=code))
    for web_student in related_students:
        linked_user = web_student.user
        web_student.delete()
        if (
            linked_user
            and not linked_user.is_staff
            and str(linked_user.username or "").strip().upper() == code
        ):
            linked_user.delete()

    if not related_students:
        orphan_user = User.objects.filter(username=code, is_staff=False).first()
        if orphan_user:
            orphan_user.delete()


def _build_student_email_from_code(student_code):
    normalized_code = str(student_code or "").strip().lower()
    if not normalized_code:
        return ""
    return f"{normalized_code}@student.bdu.edu.vn"


def _normalize_student_academic_year_input(value):
    text = str(value or "").strip()
    if not text:
        return ""

    start_year_only_match = re.fullmatch(r"(\d{4})", text)
    if start_year_only_match:
        start_year = int(start_year_only_match.group(1))
        return f"{start_year} - {start_year + 4}"

    strict_match = re.fullmatch(r"(\d{4}) - (\d{4})", text)
    if not strict_match:
        loose_match = re.fullmatch(r"(\d{4})\s*-\s*(\d{4})", text)
        if loose_match:
            raise ValidationError("Niên khóa phải theo định dạng YYYY - YYYY (có khoảng trắng hai bên dấu gạch nối).")
        raise ValidationError("Niên khóa phải theo định dạng YYYY - YYYY, ví dụ 2029 - 2033.")

    start_year = int(strict_match.group(1))
    end_year = int(strict_match.group(2))
    if end_year != start_year + 4:
        raise ValidationError("Niên khóa không hợp lệ. Năm kết thúc phải bằng năm bắt đầu + 4.")
    return f"{start_year} - {end_year}"


@require_http_methods(["GET", "POST"])
@login_required(login_url="webs:signin")
def students_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    if request.method == "GET":
        query = request.GET.get("q", "").strip()
        class_name = request.GET.get("class_name", "").strip()
        major = request.GET.get("major", "").strip()

        students_qs = Student.objects.all()
        related_fields = [
            field.name
            for field in Student._meta.fields
            if getattr(field, "is_relation", False) and getattr(field, "many_to_one", False)
        ]
        if related_fields:
            students_qs = students_qs.select_related(*related_fields)
        if query:
            students_qs = students_qs.filter(
                Q(student_code__icontains=query)
                | Q(full_name__icontains=query)
                | Q(gmail__icontains=query)
            )
        if class_name:
            students_qs = students_qs.filter(class_name__iexact=class_name)
        if major:
            students_qs = students_qs.filter(major__iexact=major)

        students_ordered = list(students_qs.order_by("student_code"))
        for student in students_ordered:
            _ensure_student_class_name(student, save_if_missing=True)
            _ensure_student_academic_year(student, save_if_missing=True)
        students = [_student_to_dict(student) for student in students_ordered]
        total = len(students)
        graduation_eligible = sum(1 for student in students if student["is_graduation_eligible"])
        return JsonResponse(
            {
                "students": students,
                "total": total,
                "graduation_eligible": graduation_eligible,
            },
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    student_code = str(payload.get("student_code", "")).strip().upper()
    full_name = str(payload.get("full_name", "")).strip()
    gmail = _build_student_email_from_code(student_code)
    date_of_birth = _parse_date_or_none(payload.get("date_of_birth", ""))
    class_name = str(payload.get("class_name", "")).strip()
    if not class_name:
        class_name = _infer_student_class_name(student_code)
    inferred_academic_year = _infer_student_academic_year(student_code=student_code, class_name=class_name)
    provided_academic_year_raw = str(payload.get("academic_year", "") or "").strip()
    try:
        provided_academic_year = _normalize_student_academic_year_input(provided_academic_year_raw)
    except ValidationError as exc:
        message = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
        return JsonResponse(
            {"error": message},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    resolved_academic_year = provided_academic_year or inferred_academic_year
    major = str(payload.get("major", "")).strip()
    account_status = str(payload.get("account_status", Student.ACCOUNT_STATUS_ACTIVE)).strip()

    try:
        required_credits = int(payload.get("required_credits", 140))
    except (TypeError, ValueError):
        required_credits = 140

    if not student_code or not full_name:
        return JsonResponse(
            {"error": "Vui lòng nhập đầy đủ MSSV và họ tên."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    try:
        validate_email(gmail)
    except ValidationError:
        return JsonResponse(
            {"error": "Email sinh viên được tạo từ MSSV không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if required_credits <= 0:
        return JsonResponse(
            {"error": "Tín chỉ không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if account_status == Student.ACCOUNT_STATUS_PENDING:
        account_status = Student.ACCOUNT_STATUS_ACTIVE
    if account_status not in dict(Student.ACCOUNT_STATUS_CHOICES):
        account_status = Student.ACCOUNT_STATUS_ACTIVE

    if Student.objects.filter(student_code=student_code).exists():
        return JsonResponse(
            {"error": f"MSSV {student_code} đã tồn tại."},
            status=409,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        with transaction.atomic():
            student = Student.objects.create(
                student_code=student_code,
                full_name=full_name,
                gmail=gmail,
                date_of_birth=date_of_birth,
                class_name=class_name,
                academic_year=resolved_academic_year if _student_model_has_field("academic_year") else "",
                major=major,
                account_status=account_status,
                cumulative_gpa=0,
                earned_credits=0,
                required_credits=required_credits,
            )
            _sync_student_score_metrics(student)
            _sync_web_student_with_admin_student(student)
    except IntegrityError:
        return JsonResponse(
            {"error": f"MSSV {student_code} đã tồn tại."},
            status=409,
            json_dumps_params={"ensure_ascii": False},
        )
    except ValidationError as exc:
        message = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
        return JsonResponse(
            {"error": message},
            status=409,
            json_dumps_params={"ensure_ascii": False},
        )

    return JsonResponse(
        {"student": _student_to_dict(student)},
        status=201,
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["PUT", "DELETE"])
@login_required(login_url="webs:signin")
def student_detail_api(request, student_id):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        student = Student.objects.get(id=student_id)
    except Student.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy sinh viên."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )

    if request.method == "DELETE":
        with transaction.atomic():
            student_code_for_cleanup = student.student_code
            student.delete()
            _cleanup_web_student_after_admin_delete(student_code_for_cleanup)
        return JsonResponse({"ok": True})

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    student_code = str(payload.get("student_code", "")).strip().upper()
    full_name = str(payload.get("full_name", "")).strip()
    gmail = _build_student_email_from_code(student_code)
    date_of_birth = _parse_date_or_none(payload.get("date_of_birth", ""))
    class_name = str(payload.get("class_name", "")).strip()
    if not class_name:
        class_name = _infer_student_class_name(student_code)
    inferred_academic_year = _infer_student_academic_year(student_code=student_code, class_name=class_name)
    provided_academic_year_raw = str(payload.get("academic_year", "") or "").strip()
    try:
        provided_academic_year = _normalize_student_academic_year_input(provided_academic_year_raw)
    except ValidationError as exc:
        message = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
        return JsonResponse(
            {"error": message},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    current_academic_year = _normalize_academic_year(getattr(student, "academic_year", ""))
    resolved_academic_year = provided_academic_year or current_academic_year or inferred_academic_year
    major = str(payload.get("major", "")).strip()
    account_status = str(payload.get("account_status", student.account_status)).strip()

    try:
        required_credits = int(payload.get("required_credits", 140))
    except (TypeError, ValueError):
        required_credits = 140

    if not student_code or not full_name:
        return JsonResponse(
            {"error": "Vui lòng nhập đầy đủ MSSV và họ tên."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    try:
        validate_email(gmail)
    except ValidationError:
        return JsonResponse(
            {"error": "Email sinh viên được tạo từ MSSV không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if required_credits <= 0:
        return JsonResponse(
            {"error": "Tín chỉ không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if account_status == Student.ACCOUNT_STATUS_PENDING:
        account_status = Student.ACCOUNT_STATUS_ACTIVE
    if account_status not in dict(Student.ACCOUNT_STATUS_CHOICES):
        account_status = student.account_status

    if Student.objects.filter(student_code=student_code).exclude(id=student.id).exists():
        return JsonResponse(
            {"error": f"MSSV {student_code} đã tồn tại."},
            status=409,
            json_dumps_params={"ensure_ascii": False},
        )

    previous_student_code = student.student_code
    student.student_code = student_code
    student.full_name = full_name
    student.gmail = gmail
    student.date_of_birth = date_of_birth
    student.class_name = class_name
    if _student_model_has_field("academic_year"):
        student.academic_year = resolved_academic_year
    student.major = major
    student.account_status = account_status
    student.required_credits = required_credits
    try:
        with transaction.atomic():
            student.save()
            _sync_student_score_metrics(student)
            _sync_web_student_with_admin_student(student, previous_student_code=previous_student_code)
    except ValidationError as exc:
        message = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
        return JsonResponse(
            {"error": message},
            status=409,
            json_dumps_params={"ensure_ascii": False},
        )

    return JsonResponse(
        {"student": _student_to_dict(student)},
        json_dumps_params={"ensure_ascii": False},
    )


# =========================================================
@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def students_import_excel_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    upload = request.FILES.get("file")
    if not upload:
        return JsonResponse(
            {"error": "Vui lÃ²ng chá»n file Excel ï¿½'ï¿½f nháº­p."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if not upload.name.lower().endswith((".xlsx", ".xls")):
        return JsonResponse(
            {"error": "Äï¿½<nh dáº¡ng file khÃ´ng há»£p l?. Ch? hï¿½- trá»£ .xlsx hoáº·c .xls."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        import pandas as pd
    except ImportError:
        return JsonResponse(
            {"error": "Thiáº¿u thÆ° vi?n pandas/openpyxl ï¿½'ï¿½f ï¿½'á»c Excel."},
            status=500,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        df = pd.read_excel(upload)
    except Exception:
        return JsonResponse(
            {"error": "KhÃ´ng ï¿½'á»c ï¿½'Æ°á»£c file Excel. Vui lÃ²ng kiï¿½fm tra nï¿½Ti dung file."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if df.empty:
        return JsonResponse(
            {"error": "File Excel khÃƒÂ´ng cÃƒÂ³ dÃ¡Â»Â¯ liï¿½?u."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    normalized_columns = {_normalize_excel_column_name(col): col for col in df.columns}

    def pick_column(*aliases):
        for alias in aliases:
            key = _normalize_excel_column_name(alias)
            if key in normalized_columns:
                return normalized_columns[key]
        return None

    def parse_float_or_default(value, default):
        try:
            if value is None:
                return default
            text = str(value).strip()
            if not text or text.lower() == "nan":
                return default
            return float(text)
        except (TypeError, ValueError):
            return default

    def parse_excel_date_or_none(value):
        if value is None:
            return None
        if isinstance(value, date):
            return value if not hasattr(value, "date") else value.date()

        text = str(value).strip()
        if not text or text.lower() == "nan":
            return None

        parsed = _parse_date_or_none(text)
        if parsed:
            return parsed

        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue

        parsed_ts = pd.to_datetime(text, errors="coerce", dayfirst=True)
        if pd.isna(parsed_ts):
            return None
        return parsed_ts.date()

    col_student_code = pick_column(
        "student_code",
        "mssv",
        "ma_sv",
        "mÃƒÂ£_sv",
        "ma_sinh_vien",
        "mã_sinh_viên",
        "mÃƒÂ£_sÃ¯Â¿Â½'_sinh_viÃƒÂªn",
        "ma_so_sinh_vien",
    )
    col_full_name = pick_column(
        "full_name",
        "ho_ten",
        "há»_tÃªn",
        "ho_va_ten",
        "há»_vÃ _tÃªn",
        "ten_sinh_vien",
        "tÃƒÂªn_sinh_viÃƒÂªn",
    )
    col_gmail = pick_column("gmail", "email", "thu_dien_tu", "thÆ°_ï¿½'iï¿½?n_tá»­")
    col_date_of_birth = pick_column(
        "date_of_birth",
        "ngay_sinh",
        "ngÃƒÂ y_sinh",
        "ngay_thang_nam_sinh",
        "ngÃƒÂ y_thÃƒÂ¡ng_nÃ¯Â¿Â½fm_sinh",
    )
    col_class_name = pick_column("class_name", "lop", "lÃ¯Â¿Â½>p", "lop_hoc", "lï¿½>p_há»c")
    col_major = pick_column("major", "chuyen_nganh", "chuyÃƒÂªn_ngÃƒÂ nh", "nganh", "ngÃƒÂ nh")
    col_account_status = pick_column(
        "account_status",
        "trang_thai_tai_khoan",
        "trÃ¡ÂºÂ¡ng_thÃƒÂ¡i_tÃƒÂ i_khoÃ¡ÂºÂ£n",
        "trang_thai",
        "trÃ¡ÂºÂ¡ng_thÃƒÂ¡i",
    )
    col_required_credits = pick_column(
        "required_credits",
        "tong_tin_chi",
        "tï¿½.ng_tÃ­n_chï¿½?",
        "tong_so_tin_chi",
        "tï¿½.ng_sï¿½'_tÃ­n_chï¿½?",
    )

    required_missing = []
    if not col_student_code:
        required_missing.append("student_code / mssv")
    if not col_full_name:
        required_missing.append("full_name / há»_tÃªn")
    if required_missing:
        return JsonResponse(
            {"error": f"ThiÃ¡ÂºÂ¿u cÃ¯Â¿Â½Tt bÃ¡ÂºÂ¯t buÃ¯Â¿Â½Tc: {', '.join(required_missing)}."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    imported_count = 0
    updated_count = 0
    errors = []
    status_map = {
        "active": Student.ACCOUNT_STATUS_ACTIVE,
        "dang_hoat_dong": Student.ACCOUNT_STATUS_ACTIVE,
        "Ã¯Â¿Â½'ang_hoÃ¡ÂºÂ¡t_Ã¯Â¿Â½'Ã¯Â¿Â½Tng": Student.ACCOUNT_STATUS_ACTIVE,
        "locked": Student.ACCOUNT_STATUS_LOCKED,
        "khoa": Student.ACCOUNT_STATUS_LOCKED,
        "khoa_tai_khoan": Student.ACCOUNT_STATUS_LOCKED,
        "khÃƒÂ³a_tÃƒÂ i_khoÃ¡ÂºÂ£n": Student.ACCOUNT_STATUS_LOCKED,
        "pending": Student.ACCOUNT_STATUS_ACTIVE,
        "cho_kich_hoat": Student.ACCOUNT_STATUS_ACTIVE,
        "chá»_kÃ­ch_hoáº¡t": Student.ACCOUNT_STATUS_ACTIVE,
    }

    for index, row in df.iterrows():
        excel_row = index + 2
        student_code = str(row.get(col_student_code, "")).strip().upper()
        full_name = str(row.get(col_full_name, "")).strip()
        gmail = str(row.get(col_gmail, "")).strip().lower() if col_gmail else ""
        if not student_code or not full_name:
            errors.append(f"Dòng {excel_row}: thiÃ¡ÂºÂ¿u MSSV hoÃ¡ÂºÂ·c hÃ¡Â»Â tÃƒÂªn.")
            continue
        if gmail:
            try:
                validate_email(gmail)
            except ValidationError:
                errors.append(f"Dòng {excel_row}: gmail khÃƒÂ´ng hÃ¡Â»Â£p lï¿½?.")
                continue

        raw_date = row.get(col_date_of_birth, "") if col_date_of_birth else ""
        date_of_birth = parse_excel_date_or_none(raw_date)
        raw_date_text = str(raw_date).strip()
        if raw_date_text and raw_date_text.lower() != "nan" and date_of_birth is None:
            errors.append(f"Dòng {excel_row}: ngÃƒÂ y sinh khÃƒÂ´ng hÃ¡Â»Â£p lï¿½?.")
            continue

        class_name = str(row.get(col_class_name, "")).strip() if col_class_name else ""
        if not class_name:
            class_name = _infer_student_class_name(student_code)
        inferred_academic_year = _infer_student_academic_year(student_code=student_code, class_name=class_name)
        major = str(row.get(col_major, "")).strip() if col_major else ""
        account_status = Student.ACCOUNT_STATUS_ACTIVE
        if col_account_status:
            raw_status = str(row.get(col_account_status, "")).strip()
            normalized_status = _normalize_excel_column_name(raw_status)
            account_status = status_map.get(
                normalized_status,
                status_map.get(raw_status.lower(), Student.ACCOUNT_STATUS_ACTIVE),
            )
        required_credits = _to_int_or_default(row.get(col_required_credits), 140) if col_required_credits else 140

        if required_credits <= 0:
            errors.append(f"Dòng {excel_row}: tÃƒÂ­n chï¿½? khÃƒÂ´ng hÃ¡Â»Â£p lï¿½?.")
            continue

        try:
            with transaction.atomic():
                student, created = Student.objects.update_or_create(
                    student_code=student_code,
                    defaults={
                        "full_name": full_name,
                        "gmail": gmail,
                        "date_of_birth": date_of_birth,
                        "class_name": class_name,
                        "academic_year": inferred_academic_year if _student_model_has_field("academic_year") else "",
                        "major": major,
                        "account_status": account_status,
                        "cumulative_gpa": 0,
                        "earned_credits": 0,
                        "required_credits": required_credits,
                    },
                )
                _sync_student_score_metrics(student)
                _sync_web_student_with_admin_student(student)
        except ValidationError as exc:
            message = exc.messages[0] if getattr(exc, "messages", None) else str(exc)
            errors.append(f"Dòng {excel_row}: {message}")
            continue
        if created:
            imported_count += 1
        else:
            updated_count += 1

    status_code = 200 if not errors else 207
    return JsonResponse(
        {
            "imported": imported_count,
            "updated": updated_count,
            "errors": errors,
        },
        status=status_code,
        json_dumps_params={"ensure_ascii": False},
    )


# =========================================================
def _get_or_create_general_setting():
    setting = GeneralSetting.objects.order_by("-updated_at", "-id").first()
    if setting:
        return setting

    return GeneralSetting.objects.create(
        current_academic_year="",
        default_semester=1,
        tuition_per_credit=650000,
        warning_level_3_gpa=1.0,
        warning_level_2_gpa=1.5,
        warning_level_1_gpa=2.0,
        maintenance_mode=False,
        session_timeout_minutes=3,
    )


def _resolve_open_course_system_term():
    setting = _get_or_create_general_setting()
    academic_year, _year_source, _configured_year = _resolve_effective_current_academic_year(setting)
    try:
        semester = int(getattr(setting, "default_semester", 0) or 0)
    except (TypeError, ValueError):
        semester = 0
    if semester not in {1, 2, 3}:
        semester = 1
    return academic_year, semester


def _general_setting_to_dict(setting):
    effective_year, source, configured_year = _resolve_effective_current_academic_year(setting)
    return {
        "id": setting.id,
        "current_academic_year": configured_year,
        "effective_current_academic_year": effective_year,
        "current_academic_year_source": source,
        "default_semester": int(setting.default_semester or 1),
        "semester1_start_date": setting.semester1_start_date.isoformat() if setting.semester1_start_date else "",
        "registration_deadline": setting.registration_deadline.isoformat() if setting.registration_deadline else "",
        "tuition_per_credit": int(setting.tuition_per_credit or 650000),
        "warning_level_3_gpa": float(setting.warning_level_3_gpa or 1.0),
        "warning_level_2_gpa": float(setting.warning_level_2_gpa or 1.5),
        "warning_level_1_gpa": float(setting.warning_level_1_gpa or 2.0),
        "maintenance_mode": bool(setting.maintenance_mode),
        "session_timeout_minutes": int(setting.session_timeout_minutes or 3),
        "updated_at": setting.updated_at.isoformat() if setting.updated_at else None,
    }


def _general_manual_academic_year_options(span=5):
    current_year = int(date.today().year)
    options = []
    for start_year in range(current_year - int(span), current_year + int(span) + 1):
        options.append(f"{start_year}-{start_year + 1}")
    return sorted(set(options), reverse=True)


# =========================================================
def general(request):
    setting = _get_or_create_general_setting()
    payload = _general_setting_to_dict(setting)
    year_options = _general_manual_academic_year_options(span=5)
    effective_year = str(payload.get("effective_current_academic_year") or "").strip()
    configured_year = str(payload.get("current_academic_year") or "").strip()
    for year_value in [configured_year, effective_year]:
        if year_value and year_value not in year_options:
            year_options.insert(0, year_value)
    return render(
        request,
        "adminpanel/general/general.html",
        {
            "general_settings_payload": payload,
            "general_academic_year_options": year_options,
        },
    )


@require_http_methods(["GET", "PUT"])
@login_required(login_url="webs:signin")
def general_settings_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    setting = _get_or_create_general_setting()
    if request.method == "GET":
        return JsonResponse(
            {"settings": _general_setting_to_dict(setting)},
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "D? li?u g?i lên không h?p l?."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        current_academic_year = _validate_strict_academic_year(payload.get("current_academic_year", ""))
    except ValidationError as exc:
        message = exc.messages[0] if getattr(exc, "messages", None) else "Niên khóa không hợp lệ."
        message = _repair_mojibake_text(message)
        return JsonResponse(
            {"error": message},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        default_semester = int(payload.get("default_semester", 1))
    except (TypeError, ValueError):
        default_semester = 0
    if default_semester not in {1, 2, 3}:
        return JsonResponse(
            {"error": "Học kỳ mặc định phải là 1, 2 hoặc 3."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    semester1_start_date = None
    registration_deadline = None
    semester1_start_raw = str(payload.get("semester1_start_date", "") or "").strip()
    registration_deadline_raw = str(payload.get("registration_deadline", "") or "").strip()
    if semester1_start_raw:
        try:
            semester1_start_date = date.fromisoformat(semester1_start_raw)
        except ValueError:
            return JsonResponse(
                {"error": "Ngày bắt đầu HK1 không hợp lệ."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
    if registration_deadline_raw:
        try:
            registration_deadline = date.fromisoformat(registration_deadline_raw)
        except ValueError:
            return JsonResponse(
                {"error": "Hạn cuối đăng ký môn không hợp lệ."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
    if semester1_start_date and registration_deadline and registration_deadline > semester1_start_date:
        return JsonResponse(
            {"error": "Hạn cuối đăng ký môn phải nhỏ hơn hoặc bằng ngày bắt đầu HK1."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        tuition_per_credit = int(payload.get("tuition_per_credit", 650000))
    except (TypeError, ValueError):
        tuition_per_credit = 0
    if tuition_per_credit <= 0:
        return JsonResponse(
            {"error": "Đơn giá 1 tín chỉ phải lớn hơn 0."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if tuition_per_credit > 10000000:
        return JsonResponse(
            {"error": "Đơn giá 1 tín chỉ không được vượt quá 10.000.000 VND."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    def _read_gpa(key, fallback):
        raw_value = payload.get(key, fallback)
        try:
            parsed = float(raw_value)
        except (TypeError, ValueError):
            parsed = fallback
        return round(max(min(parsed, 4.0), 0.0), 1)

    warning_level_3_gpa = _read_gpa("warning_level_3_gpa", 1.0)
    warning_level_2_gpa = _read_gpa("warning_level_2_gpa", 1.5)
    warning_level_1_gpa = _read_gpa("warning_level_1_gpa", 2.0)
    if not (warning_level_3_gpa <= warning_level_2_gpa <= warning_level_1_gpa):
        return JsonResponse(
            {"error": "Ngưỡng cảnh báo phải theo thứ tự Mức 3 <= Mức 2 <= Mức 1."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    maintenance_mode = bool(payload.get("maintenance_mode", False))
    try:
        session_timeout_minutes = int(payload.get("session_timeout_minutes", 3))
    except (TypeError, ValueError):
        session_timeout_minutes = 3
    session_timeout_minutes = max(1, min(session_timeout_minutes, 24 * 60))

    setting.current_academic_year = current_academic_year
    setting.default_semester = default_semester
    setting.semester1_start_date = semester1_start_date
    setting.registration_deadline = registration_deadline
    setting.tuition_per_credit = tuition_per_credit
    setting.warning_level_3_gpa = warning_level_3_gpa
    setting.warning_level_2_gpa = warning_level_2_gpa
    setting.warning_level_1_gpa = warning_level_1_gpa
    setting.maintenance_mode = maintenance_mode
    setting.session_timeout_minutes = session_timeout_minutes
    setting.save()

    return JsonResponse(
        {
            "settings": _general_setting_to_dict(setting),
            "message": "Đã lưu cấu hình hệ thống.",
        },
        json_dumps_params={"ensure_ascii": False},
    )



def _normalize_student_lookup_key(value):
    text = str(value or "").strip().lower()
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", "", text)
    return text


def _normalize_import_student_code(value):
    text = str(value or "").strip()
    if not text or text.lower() == "nan":
        return ""
    # Excel hay trÃ¡ÂºÂ£ MSSV dÃ¡ÂºÂ¡ng sÃ¯Â¿Â½' thÃ¡ÂºÂ­p phÃƒÂ¢n, vÃƒÂ­ dÃ¡Â»Â¥ 25050078.0 -> 25050078
    if re.fullmatch(r"\d+\.0+", text):
        text = text.split(".", 1)[0]
    return text.upper()


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def session_keepalive_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden
    return JsonResponse({"ok": True}, json_dumps_params={"ensure_ascii": False})


def schedule_management(request):
    return render(request, "adminpanel/schedule-management/schedule-management.html")


def exam_schedule_management(request):
    return render(request, "adminpanel/exam-schedule-management/exam-schedule-management.html")


def _exam_schedule_table_columns():
    table_name = "adminpanel_examschedule"
    try:
        with connection.cursor() as cursor:
            description = connection.introspection.get_table_description(cursor, table_name)
        columns = set()
        for column in description or []:
            name = str(getattr(column, "name", "") or "").strip()
            if name:
                columns.add(name)
        if columns:
            return columns
    except Exception:
        pass

    try:
        with connection.cursor() as cursor:
            cursor.execute(f"SHOW COLUMNS FROM {table_name}")
            rows = cursor.fetchall() or []
        return {str(row[0]).strip() for row in rows if row and row[0]}
    except Exception:
        return set()


def _exam_schedule_schema_mode():
    columns = _exam_schedule_table_columns()
    if not columns:
        return "unknown"
    current_required = {"class_name", "subject_id", "academic_year", "semester", "exam_type", "is_published"}
    legacy_required = {"section_id", "exam_format", "status"}
    if current_required.issubset(columns):
        return "current"
    if legacy_required.issubset(columns):
        return "legacy"
    return "unknown"


def _resolve_exam_schedule_term_candidates():
    setting = _get_or_create_general_setting()
    configured_year = _normalize_academic_year(str(getattr(setting, "current_academic_year", "") or ""))
    try:
        configured_semester = int(getattr(setting, "default_semester", 1) or 1)
    except (TypeError, ValueError):
        configured_semester = 1

    term_candidates = []
    if configured_year and configured_semester in {1, 2, 3}:
        term_candidates.append((configured_year, configured_semester))

    published_terms = []
    for year_text, semester_value in SchedulePublication.objects.filter(
        status=SchedulePublication.STATUS_PUBLISHED
    ).values_list("academic_year", "semester"):
        normalized_year = _normalize_academic_year(year_text)
        try:
            normalized_semester = int(semester_value or 0)
        except (TypeError, ValueError):
            normalized_semester = 0
        term_key = _schedule_term_sort_key(normalized_year, normalized_semester)
        if term_key:
            published_terms.append((term_key, normalized_year, normalized_semester))
    published_terms.sort(key=lambda item: item[0], reverse=True)
    for _term_key, year_text, semester_value in published_terms:
        if (year_text, semester_value) not in term_candidates:
            term_candidates.append((year_text, semester_value))
    return term_candidates


def _build_exam_class_variants(class_name=""):
    normalized = str(class_name or "").strip().upper()
    if not normalized:
        return []
    variants = [normalized]
    match = re.fullmatch(r"(\d{2}TH)0*([1-9]\d*)", normalized)
    if match:
        number = int(match.group(2))
        variants.append(f"{match.group(1)}{number}")
        variants.append(f"{match.group(1)}{number:02d}")
    seen = set()
    ordered = []
    for item in variants:
        value = str(item or "").strip().upper()
        if not value or value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return ordered


def _is_section_eligible_for_exam_schedule(section, class_filter="", academic_year="", semester=0):
    if not section or not getattr(section, "subject", None):
        return False
    year_text = _normalize_academic_year(academic_year or getattr(section, "academic_year", ""))
    try:
        semester_value = int(semester or getattr(section, "semester", 0) or 0)
    except (TypeError, ValueError):
        semester_value = 0
    if not year_text or semester_value not in {1, 2, 3}:
        return False
    if _normalize_academic_year(getattr(section, "academic_year", "")) != year_text:
        return False
    if int(getattr(section, "semester", 0) or 0) != semester_value:
        return False
    if not _is_schedule_term_published(year_text, semester_value):
        return False

    normalized_class_filter = str(class_filter or "").strip().upper()
    class_variants = _build_exam_class_variants(normalized_class_filter)
    if class_variants:
        section_cohort = str(getattr(section, "cohort", "") or "").strip().upper()
        section_class_code = str(getattr(section, "class_code", "") or "").strip().upper()
        if section_cohort not in class_variants and section_class_code not in class_variants:
            return False

    if not OpenCourseSession.objects.filter(section=section, is_active=True).exists():
        return False

    registration_qs = SubjectRegistrationItem.objects.filter(
        section=section,
        status=SubjectRegistrationItem.STATUS_ACTIVE,
        registration__status__in=[
            SubjectRegistration.STATUS_PENDING,
            SubjectRegistration.STATUS_CONFIRMED,
        ],
        registration__academic_year=year_text,
        registration__semester=semester_value,
    )
    if class_variants:
        student_class_q = Q()
        for class_value in class_variants:
            student_class_q |= Q(registration__student__class_name__iexact=class_value)
        registration_qs = registration_qs.filter(student_class_q)
    return registration_qs.exists()


def _subject_ids_with_exam_schedule(class_filter, academic_year, semester):
    normalized_class_filter = str(class_filter or "").strip().upper()
    class_variants = _build_exam_class_variants(normalized_class_filter)
    year_text = _normalize_academic_year(academic_year)
    try:
        semester_value = int(semester or 0)
    except (TypeError, ValueError):
        semester_value = 0
    if not class_variants or not year_text or semester_value not in {1, 2, 3}:
        return set()

    schema_mode = _exam_schedule_schema_mode()
    if schema_mode == "legacy":
        try:
            with connection.cursor() as cursor:
                variant_conditions = " OR ".join(
                    ["UPPER(sec.cohort) = %s OR UPPER(sec.class_code) = %s" for _ in class_variants]
                )
                variant_params = []
                for class_value in class_variants:
                    variant_params.extend([class_value, class_value])
                cursor.execute(
                    """
                    SELECT DISTINCT sec.subject_id
                    FROM adminpanel_examschedule es
                    INNER JOIN adminpanel_opencoursesection sec ON sec.id = es.section_id
                    WHERE (
                    """
                    + variant_conditions
                    + """
                    )
                      AND sec.academic_year = %s
                      AND sec.semester = %s
                    """,
                    variant_params + [year_text, semester_value],
                )
                return {
                    int(row[0] or 0)
                    for row in (cursor.fetchall() or [])
                    if int(row[0] or 0) > 0
                }
        except (ProgrammingError, OperationalError, ValueError, TypeError):
            return set()

    try:
        return set(
            ExamSchedule.objects.filter(class_name__in=class_variants, academic_year=year_text, semester=semester_value)
            .values_list("subject_id", flat=True)
        )
    except (ProgrammingError, OperationalError):
        return set()


def _build_exam_eligible_subject_context(class_filter="", include_scheduled=False):
    normalized_class_filter = str(class_filter or "").strip().upper()
    class_variants = _build_exam_class_variants(normalized_class_filter)
    for year_text, semester_value in _resolve_exam_schedule_term_candidates():
        sections_qs = OpenCourseSection.objects.select_related("subject").filter(
            subject__is_active=True,
            academic_year=year_text,
            semester=semester_value,
        )
        if class_variants:
            class_q = Q()
            for class_value in class_variants:
                class_q |= Q(cohort__iexact=class_value) | Q(class_code__iexact=class_value)
            sections_qs = sections_qs.filter(class_q)
        sections = list(sections_qs.order_by("subject__subject_code", "id"))
        if not sections:
            continue
        completed_section_ids = _completed_exam_section_ids([getattr(item, "id", 0) for item in sections])

        scheduled_subject_ids = _subject_ids_with_exam_schedule(
            class_filter=normalized_class_filter,
            academic_year=year_text,
            semester=semester_value,
        )
        rows_all = []
        seen_subject_ids = set()
        for section in sections:
            subject = getattr(section, "subject", None)
            subject_id = int(getattr(subject, "id", 0) or 0)
            if subject_id <= 0 or subject_id in seen_subject_ids:
                continue
            if int(getattr(section, "id", 0) or 0) in completed_section_ids:
                continue
            if not _is_section_eligible_for_exam_schedule(
                section=section,
                class_filter=normalized_class_filter,
                academic_year=year_text,
                semester=semester_value,
            ):
                continue
            has_schedule = subject_id in scheduled_subject_ids
            seen_subject_ids.add(subject_id)
            rows_all.append(
                {
                    "id": subject_id,
                    "subject_code": str(getattr(subject, "subject_code", "") or "").strip(),
                    "subject_name": str(getattr(subject, "subject_name", "") or "").strip(),
                    "schedule_status_label": "Ðã có l?ch h?c",
                    "academic_year": year_text,
                    "semester": semester_value,
                    "has_exam_schedule": bool(has_schedule),
                }
            )
        if rows_all:
            if include_scheduled:
                return rows_all
            return [item for item in rows_all if not bool(item.get("has_exam_schedule"))]
    return []


def _build_exam_subject_options(class_filter=""):
    if not str(class_filter or "").strip():
        return []
    return _build_exam_eligible_subject_context(class_filter=class_filter, include_scheduled=False)


def _count_registered_students_for_exam_subject(class_filter="", subject_id=0):
    normalized_class_filter = str(class_filter or "").strip().upper()
    class_variants = _build_exam_class_variants(normalized_class_filter)
    try:
        normalized_subject_id = int(subject_id or 0)
    except (TypeError, ValueError):
        normalized_subject_id = 0
    if not class_variants or normalized_subject_id <= 0:
        return 0

    for year_text, semester_value in _resolve_exam_schedule_term_candidates():
        sections_qs = OpenCourseSection.objects.filter(
            subject_id=normalized_subject_id,
            academic_year=year_text,
            semester=semester_value,
        )
        section_class_q = Q()
        for class_value in class_variants:
            section_class_q |= Q(cohort__iexact=class_value) | Q(class_code__iexact=class_value)
        sections_qs = sections_qs.filter(section_class_q)
        section_ids = list(sections_qs.values_list("id", flat=True))
        if not section_ids:
            continue
        registration_qs = SubjectRegistrationItem.objects.filter(
            section_id__in=section_ids,
            status=SubjectRegistrationItem.STATUS_ACTIVE,
            registration__status__in=[
                SubjectRegistration.STATUS_PENDING,
                SubjectRegistration.STATUS_CONFIRMED,
            ],
            registration__academic_year=year_text,
            registration__semester=semester_value,
        )
        student_class_q = Q()
        for class_value in class_variants:
            student_class_q |= Q(registration__student__class_name__iexact=class_value)
        registration_qs = registration_qs.filter(student_class_q)
        return registration_qs.values("registration__student_id").distinct().count()
    return 0


def _count_registered_students_for_exam_schedule_scope(scope_items, class_filter=""):
    normalized_class_filter = str(class_filter or "").strip().upper()
    section_ids = set()
    for item in list(scope_items or []):
        scope_class_name = str((item or {}).get("class_name", "")).strip().upper()
        try:
            scope_subject_id = int((item or {}).get("subject_id", 0) or 0)
        except (TypeError, ValueError):
            scope_subject_id = 0
        scope_year = _normalize_academic_year((item or {}).get("academic_year", ""))
        try:
            scope_semester = int((item or {}).get("semester", 0) or 0)
        except (TypeError, ValueError):
            scope_semester = 0
        if not scope_class_name or scope_subject_id <= 0 or not scope_year or scope_semester not in {1, 2, 3}:
            continue
        section_qs = OpenCourseSection.objects.filter(
            subject_id=scope_subject_id,
            academic_year=scope_year,
            semester=scope_semester,
        ).filter(Q(cohort__iexact=scope_class_name) | Q(class_code__iexact=scope_class_name))
        section_ids.update(int(value) for value in section_qs.values_list("id", flat=True))

    if not section_ids:
        return 0

    registration_qs = SubjectRegistrationItem.objects.filter(
        section_id__in=list(section_ids),
        status=SubjectRegistrationItem.STATUS_ACTIVE,
        registration__status__in=[
            SubjectRegistration.STATUS_PENDING,
            SubjectRegistration.STATUS_CONFIRMED,
        ],
    )
    if normalized_class_filter:
        registration_qs = registration_qs.filter(registration__student__class_name__iexact=normalized_class_filter)
    return registration_qs.values("registration__student_id").distinct().count()


def _exam_score_completion_q():
    return (
        Q(published_at__isnull=False)
        | Q(published_process_score__isnull=False)
        | Q(published_final_exam_score__isnull=False)
        | (Q(process_score__isnull=False) & Q(final_exam_score__isnull=False))
    )


def _is_exam_section_completed_by_scores(section):
    section_id = int(getattr(section, "id", 0) or 0)
    if section_id <= 0:
        return False
    return ScoreRecord.objects.filter(section_id=section_id).filter(_exam_score_completion_q()).exists()


def _completed_exam_section_ids(section_ids):
    normalized_ids = []
    for raw_id in list(section_ids or []):
        try:
            parsed = int(raw_id or 0)
        except (TypeError, ValueError):
            parsed = 0
        if parsed > 0:
            normalized_ids.append(parsed)
    if not normalized_ids:
        return set()
    return set(
        ScoreRecord.objects.filter(section_id__in=normalized_ids)
        .filter(_exam_score_completion_q())
        .values_list("section_id", flat=True)
    )


def _is_exam_scope_completed_by_scores(class_name="", subject_id=0, academic_year="", semester=0):
    normalized_class_name = str(class_name or "").strip().upper()
    normalized_year = _normalize_academic_year(academic_year)
    try:
        normalized_subject_id = int(subject_id or 0)
    except (TypeError, ValueError):
        normalized_subject_id = 0
    try:
        normalized_semester = int(semester or 0)
    except (TypeError, ValueError):
        normalized_semester = 0
    if not normalized_class_name or normalized_subject_id <= 0:
        return False

    section_qs = OpenCourseSection.objects.filter(subject_id=normalized_subject_id).filter(
        Q(cohort__iexact=normalized_class_name) | Q(class_code__iexact=normalized_class_name)
    )
    if normalized_year:
        section_qs = section_qs.filter(academic_year=normalized_year)
    if normalized_semester in {1, 2, 3}:
        section_qs = section_qs.filter(semester=normalized_semester)
    section_ids = list(section_qs.values_list("id", flat=True))
    if not section_ids:
        return False
    return bool(_completed_exam_section_ids(section_ids))


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def exam_schedule_dashboard_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    class_filter = str(request.GET.get("class_name", "")).strip().upper()
    class_variants = _build_exam_class_variants(class_filter)
    subject_filter = str(request.GET.get("subject_id", "")).strip()
    has_class_filter = bool(class_variants)

    schema_mode = _exam_schedule_schema_mode()
    if schema_mode == "legacy":
        try:
            class_options = sorted(
                {
                    str(value).strip().upper()
                    for value in (
                        list(
                            OpenCourseSection.objects.exclude(cohort__isnull=True)
                            .exclude(cohort__exact="")
                            .values_list("cohort", flat=True)
                        )
                        + list(Student.objects.values_list("class_name", flat=True))
                    )
                    if str(value or "").strip()
                }
            )
            subjects = _build_exam_subject_options(class_filter=class_filter)
            where_sql = []
            where_params = []
            if has_class_filter:
                variant_sql = " OR ".join(
                    ["UPPER(sec.cohort) = %s OR UPPER(sec.class_code) = %s" for _ in class_variants]
                )
                where_sql.append(f"({variant_sql})")
                for class_value in class_variants:
                    where_params.extend([class_value, class_value])
            else:
                where_sql.append("1=0")
            if subject_filter.isdigit():
                where_sql.append("sec.subject_id = %s")
                where_params.append(int(subject_filter))
            where_clause = ("WHERE " + " AND ".join(where_sql)) if where_sql else ""

            schedule_rows = []
            hidden_completed_count = 0
            summary_scope_rows = []
            with connection.cursor() as cursor:
                cursor.execute(
                    f"""
                    SELECT
                        es.id,
                        es.section_id,
                        COALESCE(NULLIF(sec.cohort, ''), sec.class_code, '') AS class_name,
                        sec.subject_id,
                        sec.academic_year,
                        sec.semester,
                        COALESCE(sub.subject_code, '') AS subject_code,
                        COALESCE(sub.subject_name, '') AS subject_name,
                        es.exam_date,
                        COALESCE(es.exam_shift, '') AS exam_shift,
                        COALESCE(es.exam_room, '') AS exam_room,
                        COALESCE(es.exam_format, '') AS exam_format,
                        COALESCE(es.status, '') AS status,
                        es.published_at
                    FROM adminpanel_examschedule es
                    INNER JOIN adminpanel_opencoursesection sec ON sec.id = es.section_id
                    LEFT JOIN adminpanel_subject sub ON sub.id = sec.subject_id
                    {where_clause}
                    ORDER BY es.exam_date DESC, es.updated_at DESC, es.id DESC
                    LIMIT 500
                    """,
                    where_params,
                )
                raw_rows = cursor.fetchall() or []
                cursor.execute(
                    """
                    SELECT
                        es.section_id,
                        COALESCE(NULLIF(sec.cohort, ''), sec.class_code, '') AS class_name,
                        sec.subject_id,
                        sec.academic_year,
                        sec.semester,
                        es.exam_date,
                        COALESCE(es.exam_shift, '') AS exam_shift,
                        COALESCE(es.exam_room, '') AS exam_room
                    FROM adminpanel_examschedule es
                    INNER JOIN adminpanel_opencoursesection sec ON sec.id = es.section_id
                    """
                )
                summary_raw_rows = cursor.fetchall() or []

                completed_section_ids = _completed_exam_section_ids([item[1] for item in raw_rows])
                summary_completed_section_ids = _completed_exam_section_ids([item[0] for item in summary_raw_rows])
                for (
                    row_id,
                    row_section_id,
                    row_class_name,
                    row_subject_id,
                    row_academic_year,
                    row_semester,
                    row_subject_code,
                    row_subject_name,
                    row_exam_date,
                    row_exam_shift,
                    row_exam_room,
                    row_exam_format,
                    row_status,
                    row_published_at,
                ) in raw_rows:
                    if int(row_section_id or 0) in completed_section_ids:
                        hidden_completed_count += 1
                        continue
                    format_text = str(row_exam_format or "").strip().lower()
                    exam_type = (
                        ExamSchedule.EXAM_TYPE_MULTIPLE_CHOICE
                        if ("tr?c" in format_text or "multiple" in format_text)
                        else ExamSchedule.EXAM_TYPE_ESSAY
                    )
                    exam_type_label = "Tr?c nghi?m" if exam_type == ExamSchedule.EXAM_TYPE_MULTIPLE_CHOICE else "T? lu?n"
                    status_text = str(row_status or "").strip().lower()
                    is_published = status_text == "published" or bool(row_published_at)
                    schedule_rows.append(
                        {
                            "id": int(row_id or 0),
                            "class_name": str(row_class_name or ""),
                            "subject_id": int(row_subject_id or 0),
                            "academic_year": str(row_academic_year or ""),
                            "semester": int(row_semester or 0),
                            "subject_code": str(row_subject_code or ""),
                            "subject_name": str(row_subject_name or ""),
                            "exam_date": row_exam_date.isoformat() if row_exam_date else "",
                            "exam_shift": str(row_exam_shift or ""),
                            "exam_room": str(row_exam_room or ""),
                            "exam_type": exam_type,
                            "exam_type_label": exam_type_label,
                            "is_published": bool(is_published),
                            "published_at_text": (
                                (
                                    timezone.localtime(row_published_at)
                                    if timezone.is_aware(row_published_at)
                                    else row_published_at
                                ).strftime("%d/%m/%Y %H:%M")
                                if row_published_at
                                else ""
                            ),
                        }
                    )
                for (
                    summary_section_id,
                    summary_class_name,
                    summary_subject_id,
                    summary_academic_year,
                    summary_semester,
                    summary_exam_date,
                    summary_exam_shift,
                    summary_exam_room,
                ) in summary_raw_rows:
                    if int(summary_section_id or 0) in summary_completed_section_ids:
                        continue
                    summary_scope_rows.append(
                        {
                            "class_name": str(summary_class_name or ""),
                            "subject_id": int(summary_subject_id or 0),
                            "academic_year": str(summary_academic_year or ""),
                            "semester": int(summary_semester or 0),
                            "exam_date": summary_exam_date.isoformat() if summary_exam_date else "",
                            "exam_shift": str(summary_exam_shift or ""),
                            "exam_room": str(summary_exam_room or ""),
                        }
                    )
            schedule_rows = schedule_rows[:200]
            total_subject_count = len(
                {
                    int(item.get("subject_id") or 0)
                    for item in summary_scope_rows
                    if int(item.get("subject_id") or 0) > 0
                }
            )
            arranged_count = len(
                {
                    (
                        str(item.get("exam_date") or "").strip(),
                        str(item.get("exam_room") or "").strip().upper(),
                        str(item.get("exam_shift") or "").strip().upper(),
                    )
                    for item in summary_scope_rows
                    if str(item.get("exam_date") or "").strip()
                    and str(item.get("exam_room") or "").strip()
                    and str(item.get("exam_shift") or "").strip()
                }
            )
            shift_count = len(
                {
                    (
                        str(item.get("exam_date") or "").strip(),
                        str(item.get("exam_shift") or "").strip().upper(),
                    )
                    for item in summary_scope_rows
                    if str(item.get("exam_date") or "").strip()
                    and str(item.get("exam_shift") or "").strip()
                }
            )
            total_students = _count_registered_students_for_exam_schedule_scope(
                summary_scope_rows,
            )
            return JsonResponse(
                {
                    "summary": {
                        "total_students": int(total_students),
                        "total_subject_count": int(total_subject_count),
                        "arranged_count": int(arranged_count),
                        "shift_count": int(shift_count),
                    },
                    "class_options": class_options,
                    "subject_options": subjects,
                    "shift_options": [
                        "Ca 1 (07:30 - 09:15)",
                        "Ca 2 (09:30 - 11:15)",
                        "Ca 3 (13:30 - 15:15)",
                    ],
                    "rows": schedule_rows,
                    "hidden_completed_count": int(hidden_completed_count),
                },
                json_dumps_params={"ensure_ascii": False},
            )
        except (ProgrammingError, OperationalError):
            return JsonResponse(
                {"error": "Không th? t?i d? li?u l?ch thi do c?u trúc b?ng hi?n t?i chua h? tr?."},
                status=500,
                json_dumps_params={"ensure_ascii": False},
            )

    try:
        class_options = sorted(
            {
                str(value).strip().upper()
                for value in (
                    list(
                        Student.objects.exclude(class_name__isnull=True)
                        .exclude(class_name__exact="")
                        .values_list("class_name", flat=True)
                    )
                    + list(
                        OpenCourseSection.objects.exclude(cohort__isnull=True)
                        .exclude(cohort__exact="")
                        .values_list("cohort", flat=True)
                    )
                    + list(
                        OpenCourseSection.objects.exclude(class_code__isnull=True)
                        .exclude(class_code__exact="")
                        .values_list("class_code", flat=True)
                    )
                    + list(
                        ExamSchedule.objects.exclude(class_name__isnull=True)
                        .exclude(class_name__exact="")
                        .values_list("class_name", flat=True)
                    )
                )
                if str(value or "").strip()
            }
        )
        subjects = _build_exam_subject_options(class_filter=class_filter)
        schedule_qs_all = ExamSchedule.objects.select_related("subject", "published_by").all()
        schedule_qs = schedule_qs_all
        if has_class_filter:
            schedule_qs = schedule_qs.filter(class_name__in=class_variants)
        else:
            schedule_qs = schedule_qs.none()
        if subject_filter.isdigit():
            schedule_qs = schedule_qs.filter(subject_id=int(subject_filter))

        filtered_rows = []
        hidden_completed_count = 0
        for row in schedule_qs.order_by("-exam_date", "-updated_at", "-id")[:500]:
            if _is_exam_scope_completed_by_scores(
                class_name=getattr(row, "class_name", ""),
                subject_id=getattr(row, "subject_id", 0),
                academic_year=getattr(row, "academic_year", ""),
                semester=getattr(row, "semester", 0),
            ):
                hidden_completed_count += 1
                continue
            filtered_rows.append(row)

        summary_scope_rows = []
        summary_scope_qs = schedule_qs_all
        if has_class_filter:
            summary_scope_qs = summary_scope_qs.filter(class_name__in=class_variants)
        else:
            summary_scope_qs = summary_scope_qs.none()
        for row in summary_scope_qs.only(
            "id",
            "class_name",
            "subject_id",
            "academic_year",
            "semester",
            "exam_date",
            "exam_shift",
            "exam_room",
        ):
            if _is_exam_scope_completed_by_scores(
                class_name=getattr(row, "class_name", ""),
                subject_id=getattr(row, "subject_id", 0),
                academic_year=getattr(row, "academic_year", ""),
                semester=getattr(row, "semester", 0),
            ):
                continue
            summary_scope_rows.append(
                {
                    "class_name": str(getattr(row, "class_name", "") or ""),
                    "subject_id": int(getattr(row, "subject_id", 0) or 0),
                    "academic_year": str(getattr(row, "academic_year", "") or ""),
                    "semester": int(getattr(row, "semester", 0) or 0),
                    "exam_date": row.exam_date.isoformat() if getattr(row, "exam_date", None) else "",
                    "exam_shift": str(getattr(row, "exam_shift", "") or ""),
                    "exam_room": str(getattr(row, "exam_room", "") or ""),
                }
            )

        schedule_rows = []
        for row in filtered_rows[:200]:
            exam_type = str(getattr(row, "exam_type", "") or "")
            exam_type_label = "T? lu?n" if exam_type == ExamSchedule.EXAM_TYPE_ESSAY else "Tr?c nghi?m"
            schedule_rows.append(
                {
                    "id": int(row.id),
                    "class_name": str(row.class_name or ""),
                    "subject_id": int(getattr(row, "subject_id", 0) or 0),
                    "academic_year": str(getattr(row, "academic_year", "") or ""),
                    "semester": int(getattr(row, "semester", 0) or 0),
                    "subject_code": str(getattr(row.subject, "subject_code", "") or ""),
                    "subject_name": str(getattr(row.subject, "subject_name", "") or ""),
                    "exam_date": row.exam_date.isoformat() if row.exam_date else "",
                    "exam_shift": str(row.exam_shift or ""),
                    "exam_room": str(row.exam_room or ""),
                    "exam_type": exam_type,
                    "exam_type_label": exam_type_label,
                    "is_published": bool(getattr(row, "is_published", False)),
                    "published_at_text": (
                        (
                            timezone.localtime(row.published_at)
                            if timezone.is_aware(row.published_at)
                            else row.published_at
                        ).strftime("%d/%m/%Y %H:%M")
                        if getattr(row, "published_at", None)
                        else ""
                    ),
                }
            )

        total_students = _count_registered_students_for_exam_schedule_scope(
            summary_scope_rows,
        )
        total_subject_count = len(
            {
                int(item.get("subject_id") or 0)
                for item in summary_scope_rows
                if int(item.get("subject_id") or 0) > 0
            }
        )
        arranged_count = len(
            {
                (
                    str(item.get("exam_date") or "").strip(),
                    str(item.get("exam_room") or "").strip().upper(),
                    str(item.get("exam_shift") or "").strip().upper(),
                )
                for item in summary_scope_rows
                if str(item.get("exam_date") or "").strip()
                and str(item.get("exam_room") or "").strip()
                and str(item.get("exam_shift") or "").strip()
            }
        )
        shift_count = len(
            {
                (
                    str(item.get("exam_date") or "").strip(),
                    str(item.get("exam_shift") or "").strip().upper(),
                )
                for item in summary_scope_rows
                if str(item.get("exam_date") or "").strip()
                and str(item.get("exam_shift") or "").strip()
            }
        )
    except (ProgrammingError, OperationalError):
        return JsonResponse(
            {"error": "C?u trúc d? li?u l?ch thi chua d?ng b?. Vui lòng ch?y migrate cho h? th?ng."},
            status=500,
            json_dumps_params={"ensure_ascii": False},
        )

    return JsonResponse(
        {
            "summary": {
                "total_students": int(total_students),
                "total_subject_count": int(total_subject_count),
                "arranged_count": int(arranged_count),
                "shift_count": int(shift_count),
            },
            "class_options": class_options,
            "subject_options": subjects,
            "shift_options": [
                "Ca 1 (07:30 - 09:15)",
                "Ca 2 (09:30 - 11:15)",
                "Ca 3 (13:30 - 15:15)",
            ],
            "rows": schedule_rows,
            "hidden_completed_count": int(hidden_completed_count),
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def exam_schedule_save_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        payload = json.loads(request.body or "{}")
    except (TypeError, ValueError):
        return JsonResponse(
            {"error": "D? li?u g?i lên không h?p l?."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    class_name = str(payload.get("class_name", "")).strip().upper()
    subject_id_raw = str(payload.get("subject_id", "")).strip()
    exam_room = str(payload.get("exam_room", "")).strip()
    exam_date_text = str(payload.get("exam_date", "")).strip()
    exam_shift = str(payload.get("exam_shift", "")).strip()
    exam_type = str(payload.get("exam_type", "")).strip()

    if not class_name:
        return JsonResponse({"error": "Vui lòng ch?n khóa/l?p sinh viên."}, status=400, json_dumps_params={"ensure_ascii": False})
    if not subject_id_raw.isdigit():
        return JsonResponse({"error": "H?c ph?n không h?p l?."}, status=400, json_dumps_params={"ensure_ascii": False})
    if not exam_room:
        return JsonResponse({"error": "Vui lòng nh?p phòng thi."}, status=400, json_dumps_params={"ensure_ascii": False})
    if not exam_date_text:
        return JsonResponse({"error": "Vui lòng ch?n ngày thi d? ki?n."}, status=400, json_dumps_params={"ensure_ascii": False})
    if not exam_shift:
        return JsonResponse({"error": "Vui lòng ch?n ca thi."}, status=400, json_dumps_params={"ensure_ascii": False})
    if exam_type not in {ExamSchedule.EXAM_TYPE_ESSAY, ExamSchedule.EXAM_TYPE_MULTIPLE_CHOICE}:
        return JsonResponse({"error": "Hình th?c t? ch?c không h?p l?."}, status=400, json_dumps_params={"ensure_ascii": False})

    try:
        exam_date_value = date.fromisoformat(exam_date_text)
    except ValueError:
        return JsonResponse({"error": "Ngày thi không dúng d?nh d?ng."}, status=400, json_dumps_params={"ensure_ascii": False})

    schema_mode = _exam_schedule_schema_mode()
    try:
        subject = Subject.objects.filter(id=int(subject_id_raw), is_active=True).first()
    except (ProgrammingError, OperationalError):
        return JsonResponse(
            {"error": "Không th? t?i d? li?u h?c ph?n lúc này."},
            status=500,
            json_dumps_params={"ensure_ascii": False},
        )
    if subject is None:
        return JsonResponse({"error": "Không tìm th?y h?c ph?n dã ch?n."}, status=404, json_dumps_params={"ensure_ascii": False})

    eligible_subject_options = _build_exam_eligible_subject_context(
        class_filter=class_name,
        include_scheduled=True,
    )
    allowed_subject_ids = {
        int(item.get("id") or 0)
        for item in eligible_subject_options
        if int(item.get("id") or 0) > 0
    }
    if int(subject.id) not in allowed_subject_ids:
        return JsonResponse(
            {"error": "H?c ph?n chua d? di?u ki?n l?p l?ch thi (chua có l?ch h?c công b? ho?c chua có sinh viên dang ký)."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    selected_option = next(
        (
            item
            for item in eligible_subject_options
            if int(item.get("id") or 0) == int(subject_id_raw)
        ),
        None,
    )
    setting = _get_or_create_general_setting()
    academic_year = _normalize_academic_year(
        str(
            (selected_option or {}).get("academic_year")
            or getattr(setting, "current_academic_year", "")
            or ""
        )
    )
    semester = 1
    option_semester_raw = (selected_option or {}).get("semester")
    try:
        option_semester = int(option_semester_raw or 0)
    except (TypeError, ValueError):
        option_semester = 0
    if option_semester in {1, 2, 3}:
        semester = option_semester
    else:
        try:
            configured_semester = int(getattr(setting, "default_semester", 1) or 1)
        except (TypeError, ValueError):
            configured_semester = 1
        semester = configured_semester if configured_semester in {1, 2, 3} else 1

    if schema_mode == "legacy":
        section_qs = OpenCourseSection.objects.filter(subject_id=int(subject_id_raw)).filter(
            Q(cohort__iexact=class_name) | Q(class_code__iexact=class_name)
        )
        if academic_year:
            section_qs = section_qs.filter(academic_year=academic_year)
        if semester > 0:
            section_qs = section_qs.filter(semester=semester)
        section = section_qs.order_by("-updated_at", "-id").first()
        if section is None:
            section = (
                OpenCourseSection.objects.filter(subject_id=int(subject_id_raw))
                .filter(Q(cohort__iexact=class_name) | Q(class_code__iexact=class_name))
                .order_by("-updated_at", "-id")
                .first()
            )
        if section is None:
            return JsonResponse(
                {"error": "Không tìm th?y l?p m? phù h?p cho khóa/l?p và h?c ph?n dã ch?n."},
                status=404,
                json_dumps_params={"ensure_ascii": False},
            )
        if _is_exam_section_completed_by_scores(section):
            return JsonResponse(
                {"error": "H?c ph?n dã có di?m/t?ng k?t, không th? ch?nh s?a l?ch thi."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        exam_format_text = "Tr?c nghi?m" if exam_type == ExamSchedule.EXAM_TYPE_MULTIPLE_CHOICE else "T? lu?n"
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO adminpanel_examschedule
                    (section_id, exam_date, exam_start_time, exam_end_time, exam_shift, exam_room, exam_format, note, status, published_at, published_by_id, created_at, updated_at)
                    VALUES (%s, %s, NULL, NULL, %s, %s, %s, %s, %s, NULL, NULL, NOW(), NOW())
                    ON DUPLICATE KEY UPDATE
                      exam_date = VALUES(exam_date),
                      exam_shift = VALUES(exam_shift),
                      exam_room = VALUES(exam_room),
                      exam_format = VALUES(exam_format),
                      note = VALUES(note),
                      status = VALUES(status),
                      published_at = NULL,
                      published_by_id = NULL,
                      updated_at = NOW()
                    """,
                    [
                        int(section.id),
                        exam_date_value,
                        exam_shift,
                        exam_room,
                        exam_format_text,
                        "",
                        "draft",
                    ],
                )
            return JsonResponse(
                {
                    "message": "Luu c?u hình l?ch thi thành công.",
                    "id": int(section.id),
                    "total_students": int(
                        _count_registered_students_for_exam_subject(
                            class_filter=class_name,
                            subject_id=int(subject_id_raw),
                        )
                    ),
                },
                json_dumps_params={"ensure_ascii": False},
            )
        except (ProgrammingError, OperationalError):
            return JsonResponse(
                {"error": "Không th? luu l?ch thi theo c?u trúc d? li?u hi?n t?i."},
                status=500,
                json_dumps_params={"ensure_ascii": False},
            )

    if _is_exam_scope_completed_by_scores(
        class_name=class_name,
        subject_id=int(subject_id_raw),
        academic_year=academic_year,
        semester=semester,
    ):
        return JsonResponse(
            {"error": "H?c ph?n dã có di?m/t?ng k?t, không th? ch?nh s?a l?ch thi."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        with transaction.atomic():
            row, _created = ExamSchedule.objects.update_or_create(
                class_name=class_name,
                subject=subject,
                academic_year=academic_year,
                semester=semester,
                exam_date=exam_date_value,
                exam_shift=exam_shift,
                defaults={
                    "exam_room": exam_room,
                    "exam_type": exam_type,
                    "is_published": False,
                    "published_at": None,
                    "published_by": None,
                },
            )
    except (ProgrammingError, OperationalError):
        return JsonResponse(
            {"error": "Không th? luu l?ch thi do d? li?u chua d?ng b?. Vui lòng ch?y migrate."},
            status=500,
            json_dumps_params={"ensure_ascii": False},
        )

    return JsonResponse(
        {
            "message": "Luu c?u hình l?ch thi thành công.",
            "id": int(row.id),
            "total_students": int(
                _count_registered_students_for_exam_subject(
                    class_filter=class_name,
                    subject_id=int(subject_id_raw),
                )
            ),
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def exam_schedule_publish_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        payload = json.loads(request.body or "{}")
    except (TypeError, ValueError):
        return JsonResponse(
            {"error": "D? li?u g?i lên không h?p l?."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    class_name = str(payload.get("class_name", "")).strip().upper()
    schema_mode = _exam_schedule_schema_mode()
    if schema_mode == "legacy":
        where_sql = ""
        where_params = []
        if class_name:
            where_sql = "WHERE (UPPER(sec.cohort) = %s OR UPPER(sec.class_code) = %s)"
            where_params.extend([class_name, class_name])
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"""
                    SELECT es.id, es.section_id
                    FROM adminpanel_examschedule es
                    INNER JOIN adminpanel_opencoursesection sec ON sec.id = es.section_id
                    {where_sql}
                    """,
                    where_params,
                )
                target_rows = cursor.fetchall() or []
                completed_ids = _completed_exam_section_ids([item[1] for item in target_rows])
                publishable_row_ids = [
                    int(item[0] or 0) for item in target_rows if int(item[1] or 0) not in completed_ids
                ]
                if not publishable_row_ids:
                    return JsonResponse(
                        {"error": "H?c ph?n dã có di?m/t?ng k?t, không th? ch?nh s?a l?ch thi."},
                        status=400,
                        json_dumps_params={"ensure_ascii": False},
                    )
                cursor.execute(
                    f"""
                    UPDATE adminpanel_examschedule
                    SET status = 'published',
                        published_at = NOW(),
                        published_by_id = %s,
                        updated_at = NOW()
                    WHERE id IN ({", ".join(["%s"] * len(publishable_row_ids))})
                    """,
                    [int(request.user.id or 0), *publishable_row_ids],
                )
                updated = int(cursor.rowcount or 0)
        except (ProgrammingError, OperationalError):
            return JsonResponse(
                {"error": "Không th? công b? l?ch thi theo c?u trúc d? li?u hi?n t?i."},
                status=500,
                json_dumps_params={"ensure_ascii": False},
            )
    else:
        queryset = ExamSchedule.objects.all()
        if class_name:
            queryset = queryset.filter(class_name__iexact=class_name)
        publishable_ids = []
        for row in queryset.only("id", "class_name", "subject_id", "academic_year", "semester"):
            if _is_exam_scope_completed_by_scores(
                class_name=getattr(row, "class_name", ""),
                subject_id=getattr(row, "subject_id", 0),
                academic_year=getattr(row, "academic_year", ""),
                semester=getattr(row, "semester", 0),
            ):
                continue
            publishable_ids.append(int(row.id))
        if not publishable_ids:
            return JsonResponse(
                {"error": "H?c ph?n dã có di?m/t?ng k?t, không th? ch?nh s?a l?ch thi."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        try:
            updated = queryset.filter(id__in=publishable_ids).update(
                is_published=True,
                published_at=timezone.now(),
                published_by=request.user,
            )
        except (ProgrammingError, OperationalError):
            return JsonResponse(
                {"error": "Không th? công b? l?ch thi do d? li?u chua d?ng b?. Vui lòng ch?y migrate."},
                status=500,
                json_dumps_params={"ensure_ascii": False},
            )
    return JsonResponse(
        {"message": f"Đã công bố {updated} lịch thi.", "published_count": int(updated)},
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def exam_schedule_delete_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        payload = json.loads(request.body or "{}")
    except (TypeError, ValueError):
        return JsonResponse(
            {"error": "D? li?u g?i lên không h?p l?."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        row_id = int(payload.get("id", 0) or 0)
    except (TypeError, ValueError):
        row_id = 0
    if row_id <= 0:
        return JsonResponse(
            {"error": "B?n ghi l?ch thi không h?p l?."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    schema_mode = _exam_schedule_schema_mode()
    if schema_mode == "legacy":
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT section_id FROM adminpanel_examschedule WHERE id = %s", [row_id])
                row_data = cursor.fetchone()
                if not row_data:
                    return JsonResponse(
                        {"error": "Không tìm th?y b?n ghi l?ch thi c?n xóa."},
                        status=404,
                        json_dumps_params={"ensure_ascii": False},
                    )
                section_id = int((row_data or [0])[0] or 0)
                if section_id > 0 and section_id in _completed_exam_section_ids([section_id]):
                    return JsonResponse(
                        {"error": "H?c ph?n dã có di?m/t?ng k?t, không th? ch?nh s?a l?ch thi."},
                        status=400,
                        json_dumps_params={"ensure_ascii": False},
                    )
                cursor.execute(
                    "DELETE FROM adminpanel_examschedule WHERE id = %s",
                    [row_id],
                )
                deleted = int(cursor.rowcount or 0)
        except (ProgrammingError, OperationalError):
            return JsonResponse(
                {"error": "Không th? xóa l?ch thi theo c?u trúc d? li?u hi?n t?i."},
                status=500,
                json_dumps_params={"ensure_ascii": False},
            )
        if deleted <= 0:
            return JsonResponse(
                {"error": "Không tìm th?y b?n ghi l?ch thi c?n xóa."},
                status=404,
                json_dumps_params={"ensure_ascii": False},
            )
        return JsonResponse(
            {"message": "Ðã xóa l?ch thi thành công.", "deleted_count": deleted},
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        row = ExamSchedule.objects.filter(id=row_id).only(
            "id", "class_name", "subject_id", "academic_year", "semester"
        ).first()
        if row is None:
            return JsonResponse(
                {"error": "Không tìm th?y b?n ghi l?ch thi c?n xóa."},
                status=404,
                json_dumps_params={"ensure_ascii": False},
            )
        if _is_exam_scope_completed_by_scores(
            class_name=getattr(row, "class_name", ""),
            subject_id=getattr(row, "subject_id", 0),
            academic_year=getattr(row, "academic_year", ""),
            semester=getattr(row, "semester", 0),
        ):
            return JsonResponse(
                {"error": "H?c ph?n dã có di?m/t?ng k?t, không th? ch?nh s?a l?ch thi."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        deleted, _detail = ExamSchedule.objects.filter(id=row_id).delete()
    except (ProgrammingError, OperationalError):
        return JsonResponse(
            {"error": "Không th? xóa l?ch thi do d? li?u chua d?ng b?."},
            status=500,
            json_dumps_params={"ensure_ascii": False},
        )
    if int(deleted or 0) <= 0:
        return JsonResponse(
            {"error": "Không tìm th?y b?n ghi l?ch thi c?n xóa."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    return JsonResponse(
        {"message": "Ðã xóa l?ch thi thành công.", "deleted_count": int(deleted or 0)},
        json_dumps_params={"ensure_ascii": False},
    )


@login_required(login_url="webs:signin")
def schedule_update_history(request):
    if not request.user.is_staff:
        return redirect("webs:signin")

    q = str(request.GET.get("q", "")).strip()
    academic_year = _normalize_academic_year(str(request.GET.get("academic_year", "")).strip())
    semester_raw = str(request.GET.get("semester", "")).strip()
    def _normalize_cohort_value(value):
        text = _repair_mojibake_text(value).strip().upper()
        if not text:
            return ""
        match = re.fullmatch(r"(\d{2}TH)0*([1-9]\d*)", text)
        if match:
            return f"{match.group(1)}{int(match.group(2))}"
        return text

    cohort = _normalize_cohort_value(str(request.GET.get("cohort", "")).strip())
    major = _repair_mojibake_text(str(request.GET.get("major", "")).strip())
    subject_or_section = str(request.GET.get("subject_or_section", "")).strip()
    actor_name = str(request.GET.get("actor", "")).strip()
    date_from_raw = str(request.GET.get("date_from", "")).strip()
    date_to_raw = str(request.GET.get("date_to", "")).strip()
    page_number = str(request.GET.get("page", "1")).strip() or "1"

    try:
        semester = int(semester_raw) if semester_raw else 0
    except (TypeError, ValueError):
        semester = 0

    date_from = _parse_filter_date(date_from_raw)
    date_to = _parse_filter_date(date_to_raw)
    if date_from and date_to and date_from > date_to:
        date_from, date_to = date_to, date_from

    base_qs = ScheduleSessionHistory.objects.select_related("actor").all()
    entries_qs = base_qs.order_by("-created_at", "-id")

    if academic_year:
        entries_qs = entries_qs.filter(section_academic_year=academic_year)
    if semester > 0:
        entries_qs = entries_qs.filter(section_semester=semester)
    if cohort:
        cohort_variants = {cohort}
        match = re.fullmatch(r"(\d{2}TH)([1-9]\d*)", cohort)
        if match and int(match.group(2)) < 10:
            cohort_variants.add(f"{match.group(1)}0{int(match.group(2))}")
        entries_qs = entries_qs.filter(section_cohort__iregex=r"^\s*(" + "|".join(re.escape(item) for item in cohort_variants) + r")\s*$")
    student_major_qs = Student.objects.all()
    if cohort:
        student_major_qs = student_major_qs.filter(class_name__iexact=cohort)
    active_student_majors = {
        _normalize_open_course_major_label(_repair_mojibake_text(value).strip())
        for value in student_major_qs.values_list("major", flat=True)
        if str(value or "").strip()
    }
    if major and active_student_majors and major not in active_student_majors:
        major = ""

    if major:
        major_variants = {
            str(value).strip()
            for value in [
                major,
                _normalize_open_course_major_label(major),
                str(_normalize_open_course_major_label(major)).replace("&", "và"),
                str(_normalize_open_course_major_label(major)).replace("và", "&"),
            ]
            if str(value).strip()
        }
        common_major_labels = {
            "Môn h?c chung",
            "Mon hoc chung",
            "Chuong trình chung",
            "Chuong trinh chung",
        }
        major_filter_q = Q()
        for value in major_variants | common_major_labels:
            major_filter_q |= Q(section_major__iexact=value)
        entries_qs = entries_qs.filter(major_filter_q)
    if subject_or_section:
        entries_qs = entries_qs.filter(
            Q(subject_name__icontains=subject_or_section)
            | Q(subject_code__icontains=subject_or_section)
            | Q(section_class_code__icontains=subject_or_section)
            | Q(note__icontains=subject_or_section)
        )
    if actor_name:
        entries_qs = entries_qs.filter(actor_name__icontains=actor_name)
    if date_from:
        entries_qs = entries_qs.filter(created_at__date__gte=date_from)
    if date_to:
        entries_qs = entries_qs.filter(created_at__date__lte=date_to)
    if q:
        entries_qs = entries_qs.filter(
            Q(actor_name__icontains=q)
            | Q(subject_name__icontains=q)
            | Q(subject_code__icontains=q)
            | Q(section_class_code__icontains=q)
            | Q(section_cohort__icontains=q)
            | Q(section_major__icontains=q)
            | Q(note__icontains=q)
            | Q(action_label__icontains=q)
        )

    paginator = Paginator(entries_qs, 15)
    page_obj = paginator.get_page(page_number)
    canonical_action_label_map = {
        "created": "Tạo buổi học",
        "updated": "Cập nhật buổi học",
        "deleted": "Xóa bu?i h?c",
        "moved": "Chuyển lớp học phần",
        "publication_updated": "Cập nhật công bố lịch học",
    }

    history_entries = []
    for item in page_obj.object_list:
        local_time = timezone.localtime(item.created_at) if item.created_at else None
        raw_changes = item.changes if isinstance(item.changes, list) else []
        changes = []
        for change in raw_changes:
            if not isinstance(change, dict):
                continue
            changes.append(
                {
                    "field": str(change.get("field") or "").strip(),
                    "label": _repair_mojibake_text(change.get("label") or "").strip() or "--",
                    "before": _normalize_schedule_history_change_text(change.get("before") or ""),
                    "after": _normalize_schedule_history_change_text(change.get("after") or ""),
                }
            )
        history_entries.append(
            {
                "id": int(item.id or 0),
                "actor_name": _repair_mojibake_text(item.actor_name or "").strip() or "Admin",
                "actor_initial": _repair_mojibake_text(item.actor_initial or "").strip() or "A",
                "subject_name": _repair_mojibake_text(item.subject_name or "").strip() or "--",
                "subject_code": _repair_mojibake_text(item.subject_code or "").strip() or "--",
                "class_code": _repair_mojibake_text(item.section_class_code or "").strip() or "--",
                "cohort": _repair_mojibake_text(item.section_cohort or "").strip() or "--",
                "major": _repair_mojibake_text(item.section_major or "").strip() or "--",
                "academic_year": str(item.section_academic_year or "").strip() or "--",
                "semester": int(item.section_semester or 0),
                "action_key": str(item.action_key or "").strip(),
                "action_label": (
                    canonical_action_label_map.get(str(item.action_key or "").strip().lower())
                    or _repair_mojibake_text(item.action_label or "").strip()
                    or "C?p nh?t"
                ),
                "changes": changes,
                "note": _repair_mojibake_text(item.note or "").strip(),
                "updated_at": item.created_at,
                "updated_at_text": local_time.strftime("%d/%m/%Y %H:%M") if local_time else "--",
            }
        )

    year_options = sorted(
        {
            str(value).strip()
            for value in base_qs.values_list("section_academic_year", flat=True)
            if str(value or "").strip()
        },
        reverse=True,
    )
    semester_options = sorted(
        {
            int(value)
            for value in base_qs.values_list("section_semester", flat=True)
            if int(value or 0) > 0
        }
    )
    valid_cohorts = {
        _normalize_cohort_value(value)
        for value in TrainingProgram.objects.values_list("cohort", flat=True)
        if str(value or "").strip()
    }
    cohort_options = sorted(
        {
            normalized
            for value in base_qs.values_list("section_cohort", flat=True)
            for normalized in [_normalize_cohort_value(value)]
            if normalized and (not valid_cohorts or normalized in valid_cohorts)
        },
        key=lambda value: value.lower(),
    )
    if cohort and active_student_majors:
        major_options = sorted(active_student_majors, key=lambda value: value.lower())
    else:
        major_options = sorted(
            {
                normalized
                for value in base_qs.values_list("section_major", flat=True)
                for normalized in [_normalize_open_course_major_label(_repair_mojibake_text(value).strip())]
                if normalized and (not active_student_majors or normalized in active_student_majors)
            },
            key=lambda value: value.lower(),
        )
    actor_options = sorted(
        {
            _repair_mojibake_text(value).strip()
            for value in base_qs.values_list("actor_name", flat=True)
            if str(value or "").strip()
        },
        key=lambda value: value.lower(),
    )

    context = {
        "history_entries": history_entries,
        "page_obj": page_obj,
        "total_count": paginator.count,
        "start_index": page_obj.start_index() if paginator.count else 0,
        "end_index": page_obj.end_index() if paginator.count else 0,
        "q": q,
        "academic_year": academic_year,
        "semester": semester,
        "cohort": cohort,
        "major": major,
        "subject_or_section": subject_or_section,
        "actor_name": actor_name,
        "date_from": date_from_raw,
        "date_to": date_to_raw,
        "year_options": year_options,
        "semester_options": semester_options,
        "cohort_options": cohort_options,
        "major_options": major_options,
        "actor_options": actor_options,
    }
    return render(request, "adminpanel/schedule-management/update-history.html", context)


# =========================================================
def _normalize_schedule_day(day_raw):
    text = str(day_raw or "").strip().lower()
    if not text:
        return 0
    if "chu nhat" in text or "chủ nhật" in text or text == "cn":
        return 7
    if text.isdigit():
        value = int(text)
        if value == 8:
            return 7
        if 2 <= value <= 7:
            return value - 1
        if 1 <= value <= 7:
            return value
    return 0


def _extract_schedule_slot(schedule_text):
    text = str(schedule_text or "").strip()
    if not text:
        return {"day_of_week": 0, "period_start": 0, "period_end": 0}

    normalized = text.lower()
    day_value = 0

    sunday_match = re.search(r"(chu\s*nhat|chủ\s*nhật|cn)", normalized)
    if sunday_match:
        day_value = 7
    else:
        day_match = re.search(r"thu\s*(\d+)|thứ\s*(\d+)", normalized)
        if day_match:
            day_number = day_match.group(1) or day_match.group(2) or ""
            day_value = _normalize_schedule_day(day_number)

    period_start = 0
    period_end = 0
    range_match = re.search(r"(\d+)\s*[-–—]\s*(\d+)", normalized)
    if range_match:
        period_start = int(range_match.group(1))
        period_end = int(range_match.group(2))
    else:
        period_match = re.search(r"tiết\s*(\d+)", normalized)
        if period_match:
            period_start = int(period_match.group(1))
            period_end = period_start

    if period_start <= 0:
        period_start = 0
    if period_end < period_start:
        period_end = period_start
    if period_end > 10:
        period_end = 10
    if period_start > 10:
        period_start = 0
        period_end = 0

    return {
        "day_of_week": day_value,
        "period_start": period_start,
        "period_end": period_end,
    }


def _parse_time_text(raw_value):
    text = str(raw_value or "").strip()
    if not text:
        return None
    try:
        return time.fromisoformat(text)
    except ValueError:
        return None


def _minutes_from_time(value):
    if not value:
        return 0
    return (int(value.hour) * 60) + int(value.minute)


def _time_from_minutes(total_minutes):
    minutes = max(int(total_minutes or 0), 0)
    hours = (minutes // 60) % 24
    mins = minutes % 60
    return time(hour=hours, minute=mins)


SCHEDULE_PERIOD_SLOTS = [
    (420, 465),   # 07:00 - 07:45
    (470, 515),   # 07:50 - 08:35
    (535, 580),   # 08:55 - 09:40
    (585, 630),   # 09:45 - 10:30
    (635, 680),   # 10:35 - 11:20
    (780, 825),   # 13:00 - 13:45
    (830, 875),   # 13:50 - 14:35
    (895, 940),   # 14:55 - 15:40
    (945, 990),   # 15:45 - 16:30
    (995, 1040),  # 16:35 - 17:20
]


def _time_to_period_start(value):
    if not value:
        return 0
    start_minutes = _minutes_from_time(value)
    for index, (slot_start, slot_end) in enumerate(SCHEDULE_PERIOD_SLOTS, start=1):
        if slot_start <= start_minutes < slot_end:
            return index
    return 0


def _time_to_period_end(value):
    if not value:
        return 0
    end_minutes = _minutes_from_time(value)
    for index, (slot_start, slot_end) in enumerate(SCHEDULE_PERIOD_SLOTS, start=1):
        if slot_start < end_minutes <= slot_end:
            return index
    return 0


def _period_to_time_range(period_start, period_end):
    start = int(period_start or 0)
    end = int(period_end or 0)
    if start <= 0 or end < start:
        return None, None
    if start > len(SCHEDULE_PERIOD_SLOTS) or end > len(SCHEDULE_PERIOD_SLOTS):
        return None, None
    start_time = _time_from_minutes(SCHEDULE_PERIOD_SLOTS[start - 1][0])
    end_time = _time_from_minutes(SCHEDULE_PERIOD_SLOTS[end - 1][1])
    return start_time, end_time


def _build_schedule_text(day_of_week, period_start, period_end):
    day_number = int(day_of_week or 0)
    if day_number < 1 or day_number > 7:
        return ""
    thu = day_number + 1 if day_number < 7 else 8
    if int(period_start or 0) > 0 and int(period_end or 0) >= int(period_start or 0):
        return f"Thứ {thu} - Tiết {int(period_start)}-{int(period_end)}"
    return f"Thứ {thu}"


def _sync_section_schedule_summary(section):
    if not section:
        return
    sessions = list(
        OpenCourseSession.objects.filter(section=section, is_active=True)
        .order_by("day_of_week", "period_start", "id")
    )
    if not sessions:
        section.schedule_text = ""
        section.save(update_fields=["schedule_text", "updated_at"])
        return

    first = sessions[0]
    summary = _build_schedule_text(first.day_of_week, first.period_start, first.period_end)
    if len(sessions) > 1:
        summary = f"{summary} (+{len(sessions) - 1} buổi)"
    section.schedule_text = summary
    section.room = str(first.room or "").strip()
    section.instructor_name = str(first.instructor_name or "").strip()
    section.save(update_fields=["schedule_text", "room", "instructor_name", "updated_at"])


def _serialize_session_row(session_obj):
    section = session_obj.section
    subject = section.subject
    start_time = session_obj.start_time
    end_time = session_obj.end_time
    if not start_time or not end_time:
        inferred_start, inferred_end = _period_to_time_range(session_obj.period_start, session_obj.period_end)
        start_time = start_time or inferred_start
        end_time = end_time or inferred_end

    return {
        "id": session_obj.id,
        "section_id": section.id,
        "class_code": section.class_code,
        "subject_code": subject.subject_code,
        "subject_name": subject.subject_name,
        "instructor_name": session_obj.instructor_name or section.instructor_name,
        "room": session_obj.room or section.room,
        "major": subject.major,
        "academic_year": section.academic_year,
        "semester": section.semester,
        "schedule_text": _build_schedule_text(
            session_obj.day_of_week,
            session_obj.period_start,
            session_obj.period_end,
        ),
        "status": section.status,
        "day_of_week": int(session_obj.day_of_week or 0),
        "period_start": int(session_obj.period_start or 0),
        "period_end": int(session_obj.period_end or 0),
        "start_time": start_time.strftime("%H:%M") if start_time else "",
        "end_time": end_time.strftime("%H:%M") if end_time else "",
        "start_date": session_obj.start_date.isoformat() if session_obj.start_date else "",
        "end_date": session_obj.end_date.isoformat() if session_obj.end_date else "",
    }


def _schedule_actor_info(request):
    user = getattr(request, "user", None)
    actor_name = ""
    if user is not None and getattr(user, "is_authenticated", False):
        actor_name = str(user.get_full_name() or "").strip() or str(getattr(user, "username", "") or "").strip()
    if not actor_name:
        actor_name = "Admin"
    actor_initial = (actor_name[:1] or "A").upper()
    return actor_name, actor_initial, user if (user is not None and getattr(user, "is_authenticated", False)) else None


def _snapshot_session_state(session_obj, section_override=None):
    section = section_override or session_obj.section
    subject = section.subject
    start_time = session_obj.start_time
    end_time = session_obj.end_time
    if not start_time or not end_time:
        inferred_start, inferred_end = _period_to_time_range(session_obj.period_start, session_obj.period_end)
        start_time = start_time or inferred_start
        end_time = end_time or inferred_end

    return {
        "section_id": int(section.id or 0),
        "class_code": str(section.class_code or "").strip(),
        "subject_code": str(subject.subject_code or "").strip(),
        "subject_name": str(subject.subject_name or "").strip(),
        "major": str(subject.major or "").strip(),
        "academic_year": str(section.academic_year or "").strip(),
        "semester": int(section.semester or 0),
        "room": str(session_obj.room or "").strip(),
        "instructor_name": str(session_obj.instructor_name or "").strip(),
        "day_of_week": int(session_obj.day_of_week or 0),
        "period_start": int(session_obj.period_start or 0),
        "period_end": int(session_obj.period_end or 0),
        "start_time": start_time.strftime("%H:%M") if start_time else "",
        "end_time": end_time.strftime("%H:%M") if end_time else "",
        "start_date": session_obj.start_date.isoformat() if session_obj.start_date else "",
        "end_date": session_obj.end_date.isoformat() if session_obj.end_date else "",
    }


def _format_schedule_period_text(snapshot):
    if not snapshot:
        return "--"
    day_value = int(snapshot.get("day_of_week") or 0)
    start = int(snapshot.get("period_start") or 0)
    end = int(snapshot.get("period_end") or 0)
    label = _build_schedule_text(day_value, start, end)
    return label or "--"


def _format_schedule_date_range_text(snapshot):
    if not snapshot:
        return "--"
    start_raw = str(snapshot.get("start_date") or "").strip()
    end_raw = str(snapshot.get("end_date") or "").strip()
    start_label = "--"
    end_label = "--"
    if start_raw:
        try:
            start_label = date.fromisoformat(start_raw).strftime("%d/%m/%Y")
        except ValueError:
            start_label = start_raw
    if end_raw:
        try:
            end_label = date.fromisoformat(end_raw).strftime("%d/%m/%Y")
        except ValueError:
            end_label = end_raw

    if start_raw and end_raw:
        return start_label + " - " + end_label
    if start_raw:
        return "Từ " + start_label
    if end_raw:
        return "Đến " + end_label
    return "--"


def _normalize_schedule_history_change_text(value):
    text = _repair_mojibake_text(value or "").strip()
    if not text:
        return "--"
    text = text.replace(" ? ", " - ").replace("T? ", "Từ ").replace("D?n ", "Đến ")
    return text or "--"


def _format_schedule_time_range_text(snapshot):
    if not snapshot:
        return "--"
    start = str(snapshot.get("start_time") or "").strip()
    end = str(snapshot.get("end_time") or "").strip()
    if start and end:
        return start + " - " + end
    if start:
        return start
    if end:
        return end
    return "--"


def _format_schedule_publication_status(snapshot):
    if not snapshot:
        return "--"
    status_key = str(snapshot.get("publication_status") or "").strip().lower()
    if status_key == SchedulePublication.STATUS_PUBLISHED:
        return "Đã công bố"
    if status_key == SchedulePublication.STATUS_DRAFT:
        return "Nháp"
    return "--"


def _build_schedule_history_changes(before_snapshot, after_snapshot):
    before = before_snapshot or {}
    after = after_snapshot or {}
    changes = []

    def add_change(field_key, label, before_value, after_value):
        if str(before_value or "") == str(after_value or ""):
            return
        changes.append(
            {
                "field": field_key,
                "label": label,
                "before": str(before_value or "--"),
                "after": str(after_value or "--"),
            }
        )

    before_section = (str(before.get("class_code") or "").strip() + " . " + str(before.get("subject_name") or "").strip()).strip(" .")
    after_section = (str(after.get("class_code") or "").strip() + " . " + str(after.get("subject_name") or "").strip()).strip(" .")
    add_change("section", "Lớp học phần", before_section or "--", after_section or "--")
    add_change("room", "Phòng học", str(before.get("room") or "").strip() or "--", str(after.get("room") or "").strip() or "--")
    add_change(
        "instructor",
        "Giảng viên",
        str(before.get("instructor_name") or "").strip() or "--",
        str(after.get("instructor_name") or "").strip() or "--",
    )
    add_change("period", "Tiết học", _format_schedule_period_text(before), _format_schedule_period_text(after))
    add_change("time", "Giờ học", _format_schedule_time_range_text(before), _format_schedule_time_range_text(after))
    add_change("date_range", "Ngày học", _format_schedule_date_range_text(before), _format_schedule_date_range_text(after))
    add_change(
        "publication_status",
        "Trạng thái công bố",
        _format_schedule_publication_status(before),
        _format_schedule_publication_status(after),
    )

    return changes


def _log_schedule_session_history(
    request,
    section,
    session_obj,
    action_key,
    before_snapshot=None,
    after_snapshot=None,
    note="",
    cohort="",
):
    action_key_text = str(action_key or "").strip().lower()
    if not section and action_key_text != "publication_updated":
        return

    action_label_map = {
        "create": "Tạo buổi học",
        "created": "Tạo buổi học",
        "update": "Cập nhật buổi học",
        "updated": "Cập nhật buổi học",
        "delete": "Xóa buổi học",
        "deleted": "Xóa buổi học",
        "move": "Chuyển lớp học phần",
        "moved": "Chuyển lớp học phần",
        "publication_update": "Cập nhật công bố lịch học",
        "publication_updated": "Cập nhật công bố lịch học",
    }
    action_label = action_label_map.get(action_key_text, "Cập nhật buổi học")
    changes = _build_schedule_history_changes(before_snapshot, after_snapshot)
    if action_key_text == "updated" and not changes:
        return

    subject_obj = section.subject if section and getattr(section, "subject", None) else None
    snapshot_subject_name = str((after_snapshot or {}).get("subject_name") or (before_snapshot or {}).get("subject_name") or "").strip()
    snapshot_class_code = str((after_snapshot or {}).get("class_code") or (before_snapshot or {}).get("class_code") or "").strip()
    snapshot_subject_code = str((after_snapshot or {}).get("subject_code") or (before_snapshot or {}).get("subject_code") or "").strip()
    snapshot_major = str((after_snapshot or {}).get("major") or (before_snapshot or {}).get("major") or "").strip()
    snapshot_year = str((after_snapshot or {}).get("academic_year") or (before_snapshot or {}).get("academic_year") or "").strip()
    snapshot_semester = int((after_snapshot or {}).get("semester") or (before_snapshot or {}).get("semester") or 0)
    cohort_value = str(cohort or (after_snapshot or {}).get("cohort") or (before_snapshot or {}).get("cohort") or "").strip()

    actor_name, actor_initial, actor_user = _schedule_actor_info(request)
    ScheduleSessionHistory.objects.create(
        section=section,
        session=session_obj,
        actor=actor_user,
        actor_name=actor_name,
        actor_initial=actor_initial,
        action_key=(
            action_key_text
            if action_key_text in {"created", "updated", "deleted", "moved", "publication_updated"}
            else "updated"
        ),
        action_label=action_label,
        section_class_code=str(section.class_code or "").strip() if section else snapshot_class_code,
        subject_code=str(subject_obj.subject_code or "").strip() if subject_obj else snapshot_subject_code,
        subject_name=str(subject_obj.subject_name or "").strip() if subject_obj else snapshot_subject_name,
        section_cohort=cohort_value,
        section_major=str(subject_obj.major or "").strip() if subject_obj else snapshot_major,
        section_academic_year=str(section.academic_year or "").strip() if section else snapshot_year,
        section_semester=int(section.semester or 0) if section else snapshot_semester,
        changes=changes,
        note=str(note or "").strip(),
    )


def _log_schedule_publication_history(request, academic_year, semester, before_status, after_status, cohort=""):
    before_key = str(before_status or "").strip().lower()
    after_key = str(after_status or "").strip().lower()
    if before_key == after_key:
        return
    _log_schedule_session_history(
        request=request,
        section=None,
        session_obj=None,
        action_key="publication_updated",
        before_snapshot={
            "publication_status": before_key,
            "academic_year": str(academic_year or "").strip(),
            "semester": int(semester or 0),
        },
        after_snapshot={
            "publication_status": after_key,
            "academic_year": str(academic_year or "").strip(),
            "semester": int(semester or 0),
        },
        cohort=str(cohort or "").strip(),
        note=f"Năm học {academic_year} - Học kỳ {semester}",
    )


def _repair_mojibake_text(value):
    text = str(value or "")
    if not text:
        return ""
    repaired = text
    for _ in range(3):
        candidate = None
        for source_encoding in ("cp1252", "latin1"):
            try:
                candidate = repaired.encode(source_encoding).decode("utf-8")
                break
            except (UnicodeEncodeError, UnicodeDecodeError):
                candidate = None
        if candidate is None:
            break
        if not candidate or candidate == repaired:
            break
        repaired = candidate

    cleaned = repaired.replace("\ufeff", "").strip()
    mojibake_fixes = {
        "ChuyÃƒÂªn ngÃƒÂ nh": "Chuyên ngành",
        "ChuyÃªn ngÃ nh": "Chuyên ngành",
        "BÃ¡ÂºÂ¯t buÃ¯Â¿Â½Tc": "Bắt buộc",
        "Tá»± chá»n": "Tự chọn",
        "MÃƒÂ´n": "Môn",
        "NhÃƒÂ³m tÃ¡Â»Â± chÃ¡Â»Ân": "Nhóm tự chọn",
        "LÃ¯Â¿Â½>p/khoÃƒÂ¡": "Lớp/khóa",
        "L�>p/khoá": "Lớp/khóa",
        "ï¿½?ï¿½ NiÃƒÂªn khÃƒÂ³a": "| Niên khóa",
        "�?�� Niên khóa": "| Niên khóa",
        "Đã công b�'": "Đã công bố",
        "MÃƒÂ´n": "Môn",
        "XÃƒÂ³a mÃƒÂ´n": "Xóa môn",
        "XÃƒã mÃƒÂ´n": "Xóa môn",
        "NhÃƒÂ³m tÃ¡Â»Â± chÃ¡Â»Ân": "Nhóm tự chọn",
        "XÃƒÂ³a nhÃƒÂ³m tÃ¡Â»Â± chÃ¡Â»Ân": "Xóa nhóm tự chọn",
        "NhÃƒÂ³m bÃ¡ÂºÂ¯t buÃ¯Â¿Â½Tc": "Nhóm bắt buộc",
        "XÃƒÂ³a nhÃƒÂ³m bÃ¡ÂºÂ¯t buÃ¯Â¿Â½Tc": "Xóa nhóm bắt buộc",
        "BÃ¡ÂºÂ¯t buÃ¯Â¿Â½Tc": "Bắt buộc",
        "Tá»± chá»n": "Tự chọn",
    }
    for broken_text, fixed_text in mojibake_fixes.items():
        if broken_text in cleaned:
            cleaned = cleaned.replace(broken_text, fixed_text)

    return cleaned or text


def _serialize_legacy_section_row(section):
    slot = _extract_schedule_slot(section.schedule_text)
    return {
        "id": f"legacy-{section.id}",
        "section_id": section.id,
        "class_code": section.class_code,
        "subject_code": section.subject.subject_code,
        "subject_name": section.subject.subject_name,
        "instructor_name": section.instructor_name,
        "room": section.room,
        "major": _normalize_open_course_major_label(section.subject.major),
        "academic_year": section.academic_year,
        "semester": section.semester,
        "schedule_text": section.schedule_text,
        "status": section.status,
        "day_of_week": slot["day_of_week"],
        "period_start": slot["period_start"],
        "period_end": slot["period_end"],
        "start_time": "",
        "end_time": "",
        "start_date": "",
        "end_date": "",
    }


def _compact_section_class_code(class_code, subject_code=""):
    raw_code = str(class_code or "").strip()
    if not raw_code:
        return ""

    parts = [str(part or "").strip() for part in raw_code.split(".") if str(part or "").strip()]
    if len(parts) >= 3 and re.fullmatch(r"(?:\d{6,8}|\d{4}-\d{4}|\d{4})", str(parts[0] or "")):
        parts = parts[1:]

    compact = ".".join(parts) if parts else raw_code
    normalized_subject_code = str(subject_code or "").strip().upper()
    compact_parts = [str(part or "").strip() for part in compact.split(".") if str(part or "").strip()]
    if (
        normalized_subject_code
        and len(compact_parts) >= 2
        and compact_parts[0].isdigit()
        and str(compact_parts[1] or "").strip().upper() == normalized_subject_code
    ):
        compact = ".".join(compact_parts[1:])

    return compact or raw_code


SCHEDULE_VALID_ROOM_CODES = {
    "AI.1", "AI.2", "AI.3", "AI.4", "AI.5",
    "AII.1", "AII.2", "AII.3", "AII.4", "AII.5",
    "AIII.1", "AIII.2", "AIII.3", "AIII.4", "AIII.5",
    "BI.1", "BI.2", "BI.3", "BI.4", "BI.5", "BI.6",
    "BII.7", "BII.8", "BII.9", "BII.10",
    "BIII.11", "BIII.12", "BIII.13", "BIII.14", "BIII.15",
    "E1.1", "E1.2", "E1.3", "E1.4", "E1.5",
    "E2.6", "E2.7", "E2.8", "E2.9", "E2.10",
    "E3.11", "E3.12", "E3.13", "E3.14", "E3.15",
}


def _parse_schedule_session_payload(payload):
    section_id = int(payload.get("section_id") or 0)
    day_of_week = int(payload.get("day_of_week") or 0)
    room = str(payload.get("room") or "").strip()
    instructor_name = str(payload.get("instructor_name") or "").strip()
    start_date_text = str(payload.get("start_date") or "").strip()
    end_date_text = str(payload.get("end_date") or "").strip()
    use_period_mode = bool(payload.get("use_period_mode"))

    if section_id <= 0:
        raise ValueError("Vui lòng chọn lớp học phần.")
    if day_of_week < 1 or day_of_week > 7:
        raise ValueError("Vui lòng chọn thứ hợp lệ.")
    if not room:
        raise ValueError("Vui lòng chọn phòng học trong danh sách.")
    normalized_room = room.upper()
    if normalized_room not in SCHEDULE_VALID_ROOM_CODES:
        raise ValueError("Vui lòng chọn phòng học trong danh sách.")
    room = normalized_room
    if not instructor_name:
        raise ValueError("Vui lòng nhập giảng viên.")

    start_date = None
    end_date = None
    if start_date_text:
        try:
            start_date = date.fromisoformat(start_date_text)
        except ValueError as exc:
            raise ValueError("Ngày bắt đầu không hợp lệ.") from exc
    if end_date_text:
        try:
            end_date = date.fromisoformat(end_date_text)
        except ValueError as exc:
            raise ValueError("Ngày kết thúc không hợp lệ.") from exc
    if start_date and end_date and end_date < start_date:
        raise ValueError("Ngày kết thúc phải lớn hơn hoặc bằng ngày bắt đầu.")

    if use_period_mode:
        period_start = int(payload.get("period_start") or 0)
        duration = int(payload.get("period_duration") or 0)
        if period_start <= 0:
            raise ValueError("Vui lòng nhập tiết bắt đầu.")
        if duration <= 0:
            raise ValueError("Vui lòng nhập số tiết.")
        period_end = period_start + duration - 1
        if period_end > 10:
            raise ValueError("Khoảng tiết vượt quá khung 10 tiết.")
        start_time, end_time = _period_to_time_range(period_start, period_end)
    else:
        start_time = _parse_time_text(payload.get("start_time"))
        end_time = _parse_time_text(payload.get("end_time"))
        if not start_time or not end_time:
            raise ValueError("Vui lòng nhập giờ bắt đầu và giờ kết thúc.")
        if _minutes_from_time(end_time) <= _minutes_from_time(start_time):
            raise ValueError("Giờ kết thúc phải lớn hơn giờ bắt đầu.")
        period_start = _time_to_period_start(start_time)
        period_end = _time_to_period_end(end_time)
        if period_start <= 0 or period_end <= 0 or period_end > 10:
            raise ValueError(
                "Khung giờ không khớp quy ước tiết học hỗ trợ "
                "(07:00-11:20, 13:00-17:20)."
            )

    return {
        "section_id": section_id,
        "day_of_week": day_of_week,
        "period_start": period_start,
        "period_end": period_end,
        "start_time": start_time,
        "end_time": end_time,
        "room": room,
        "instructor_name": instructor_name,
        "start_date": start_date,
        "end_date": end_date,
    }


def _resolve_schedule_publication(academic_year, semester, create_if_missing=False):
    year_text = _normalize_academic_year(academic_year)
    semester_value = int(semester or 0)
    if not year_text or semester_value <= 0:
        return None
    publication = SchedulePublication.objects.filter(
        academic_year=year_text,
        semester=semester_value,
    ).first()
    if publication is None and create_if_missing:
        publication = SchedulePublication.objects.create(
            academic_year=year_text,
            semester=semester_value,
            status=SchedulePublication.STATUS_DRAFT,
        )
    return publication


def _is_schedule_term_published(academic_year, semester):
    publication = _resolve_schedule_publication(academic_year, semester, create_if_missing=False)
    return bool(publication and publication.status == SchedulePublication.STATUS_PUBLISHED)


def _resolve_schedule_scope_publication_status(academic_year, semester, cohort=""):
    normalized_year = _normalize_academic_year(academic_year)
    semester_value = int(semester or 0)
    normalized_cohort = str(cohort or "").strip().upper()
    if not normalized_year or semester_value <= 0:
        return SchedulePublication.STATUS_DRAFT
    if not normalized_cohort:
        return SchedulePublication.STATUS_DRAFT

    latest_entry = (
        ScheduleSessionHistory.objects.filter(
            action_key=ScheduleSessionHistory.ACTION_PUBLICATION_UPDATED,
            section_academic_year=normalized_year,
            section_semester=semester_value,
            section_cohort__iexact=normalized_cohort,
        )
        .order_by("-created_at", "-id")
        .first()
    )
    if not latest_entry:
        return SchedulePublication.STATUS_DRAFT

    raw_changes = latest_entry.changes if isinstance(latest_entry.changes, list) else []
    for item in raw_changes:
        if not isinstance(item, dict):
            continue
        if str(item.get("field") or "").strip().lower() != "publication_status":
            continue
        after_text = str(item.get("after") or "").strip().lower()
        if after_text in {"đã công bố", "dã công b?"}:
            return SchedulePublication.STATUS_PUBLISHED
        if after_text == "nháp":
            return SchedulePublication.STATUS_DRAFT
    return SchedulePublication.STATUS_DRAFT


def _is_schedule_scope_published(academic_year, semester, cohort=""):
    if _resolve_schedule_scope_publication_status(academic_year, semester, cohort=cohort) != SchedulePublication.STATUS_PUBLISHED:
        return False

    section_qs = OpenCourseSection.objects.filter(
        academic_year=_normalize_academic_year(academic_year),
        semester=int(semester or 0),
    )
    normalized_cohort = str(cohort or "").strip().upper()
    if normalized_cohort:
        section_qs = section_qs.filter(cohort__iexact=normalized_cohort)

    section_ids = list(section_qs.values_list("id", flat=True))
    if not section_ids:
        return False

    return OpenCourseSession.objects.filter(
        section_id__in=section_ids,
        is_active=True,
    ).exists()


def _is_schedule_scope_hard_locked_by_scores(academic_year, semester, cohort=""):
    normalized_year = _normalize_academic_year(academic_year)
    semester_value = int(semester or 0)
    normalized_cohort = str(cohort or "").strip().upper()
    if not normalized_year or semester_value <= 0 or not normalized_cohort:
        return False

    section_ids = list(
        OpenCourseSection.objects.filter(
            academic_year=normalized_year,
            semester=semester_value,
            cohort__iexact=normalized_cohort,
        ).values_list("id", flat=True)
    )
    if not section_ids:
        return False

    # Khóa c?ng n?u dã có di?m công b? ho?c dã có d? li?u t?ng k?t di?m ? l?p/k? này.
    return ScoreRecord.objects.filter(section_id__in=section_ids).filter(
        Q(published_at__isnull=False)
        | Q(published_process_score__isnull=False)
        | Q(published_final_exam_score__isnull=False)
        | (Q(process_score__isnull=False) & Q(final_exam_score__isnull=False))
    ).exists()


def _schedule_term_sort_key(year_text, semester_value):
    match = re.match(r"^\s*(\d{4})-(\d{4})\s*$", str(year_text or "").strip())
    if not match:
        return None
    try:
        semester_int = int(semester_value or 0)
    except (TypeError, ValueError):
        return None
    if semester_int not in {1, 2, 3}:
        return None
    return int(match.group(1)), int(match.group(2)), semester_int


def _resolve_latest_open_course_term(cohort=""):
    normalized_cohort = str(cohort or "").strip().upper()
    if normalized_cohort:
        latest_year, latest_semester = _resolve_latest_open_course_term_for_cohort(normalized_cohort)
        if latest_year and int(latest_semester or 0) > 0:
            return latest_year, int(latest_semester or 0)

    term_keys = set()
    for year_text, semester_value in OpenCourseRegistrationLimit.objects.values_list("academic_year", "semester"):
        term_key = _open_course_term_sort_key(_normalize_academic_year(year_text), semester_value)
        if term_key:
            term_keys.add(term_key)
    for year_text, semester_value in OpenCourseSection.objects.values_list("academic_year", "semester"):
        term_key = _open_course_term_sort_key(_normalize_academic_year(year_text), semester_value)
        if term_key:
            term_keys.add(term_key)
    if term_keys:
        latest_year_start, latest_year_end, latest_semester = max(term_keys)
        return f"{latest_year_start}-{latest_year_end}", int(latest_semester or 0)

    system_year, system_semester = _resolve_open_course_system_term()
    return _normalize_academic_year(system_year), int(system_semester or 0)


def _is_schedule_past_term(academic_year="", semester=0, cohort=""):
    selected_key = _schedule_term_sort_key(_normalize_academic_year(academic_year), semester)
    if not selected_key:
        return False
    # M?c "k? hi?n t?i" uu tiên d? an toàn nghi?p v?:
    # - Luôn có m?c k? h? th?ng (General Setting).
    # - N?u có L?p/Khóa, l?y thêm m?c k? d? li?u th?c t? c?a chính l?p dó.
    # Dùng m?c l?n hon gi?a 2 ngu?n d? tránh tru?ng h?p c?u hình k? h? th?ng ch?m c?p nh?t
    # làm k? quá kh? không b? khóa.
    system_year, system_semester = _resolve_open_course_system_term()
    system_key = _schedule_term_sort_key(_normalize_academic_year(system_year), system_semester)
    reference_key = system_key

    normalized_cohort = str(cohort or "").strip().upper()
    if normalized_cohort:
        cohort_year, cohort_semester = _resolve_latest_open_course_term_for_cohort(normalized_cohort)
        cohort_key = _schedule_term_sort_key(_normalize_academic_year(cohort_year), cohort_semester)
        if cohort_key and (reference_key is None or cohort_key > reference_key):
            reference_key = cohort_key

    if not reference_key:
        return False
    return selected_key < reference_key


def _can_manage_schedule_for_term(academic_year, semester, cohort=""):
    normalized_year = _normalize_academic_year(academic_year)
    try:
        normalized_semester = int(semester or 0)
    except (TypeError, ValueError):
        normalized_semester = 0
    normalized_cohort = str(cohort or "").strip().upper()

    if not normalized_year or normalized_semester <= 0:
        return False, "Thiếu năm học hoặc học kỳ để xếp lịch."

    if _is_registration_window_closed_by_time(
        academic_year=normalized_year,
        semester=normalized_semester,
        cohort=normalized_cohort,
    ):
        return True, ""

    if not normalized_cohort:
        return (
            False,
            "Vui lòng chọn Khóa/Lớp và chốt đăng ký trước khi xếp thời khóa biểu.",
        )

    limit_record = _resolve_open_course_registration_limit_record(
        academic_year=normalized_year,
        semester=normalized_semester,
        cohort=normalized_cohort,
    )
    status_value = (
        str(
            getattr(
                limit_record,
                "registration_status",
                OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN,
            )
            or OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN
        )
        .strip()
        .lower()
    )
    is_closed = status_value == OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED
    if is_closed:
        return True, ""

    return False, "Chưa chốt đăng ký học phần. Hãy chốt môn mở lớp trước khi xếp lịch."


def _is_schedule_edit_override_enabled(academic_year="", semester=0, cohort=""):
    # Không cho phép bypass c?ng theo t?ng l?p/k? d? d?m b?o nghi?p v? nh?t quán.
    return False


def _build_schedule_conflicts(rows):
    room_slot_counter = defaultdict(int)
    instructor_slot_counter = defaultdict(int)
    class_slot_counter = defaultdict(int)
    for item in rows:
        if item["day_of_week"] <= 0 or item["period_start"] <= 0 or item["period_end"] <= 0:
            continue
        room_key = str(item["room"] or "").strip().lower()
        instructor_key = str(item["instructor_name"] or "").strip().lower()
        class_key = str(item["class_code"] or "").strip().lower()
        for period in range(item["period_start"], item["period_end"] + 1):
            if room_key:
                room_slot_counter[(room_key, item["day_of_week"], period)] += 1
            if instructor_key:
                instructor_slot_counter[(instructor_key, item["day_of_week"], period)] += 1
            if class_key:
                class_slot_counter[(class_key, item["day_of_week"], period)] += 1

    for item in rows:
        item["is_conflict"] = False
        item["conflicts"] = []
        if item["day_of_week"] <= 0 or item["period_start"] <= 0 or item["period_end"] <= 0:
            continue
        room_key = str(item["room"] or "").strip().lower()
        instructor_key = str(item["instructor_name"] or "").strip().lower()
        class_key = str(item["class_code"] or "").strip().lower()
        for period in range(item["period_start"], item["period_end"] + 1):
            if room_key and room_slot_counter[(room_key, item["day_of_week"], period)] > 1:
                item["is_conflict"] = True
                if "room" not in item["conflicts"]:
                    item["conflicts"].append("room")
            if instructor_key and instructor_slot_counter[(instructor_key, item["day_of_week"], period)] > 1:
                item["is_conflict"] = True
                if "instructor" not in item["conflicts"]:
                    item["conflicts"].append("instructor")
            if class_key and class_slot_counter[(class_key, item["day_of_week"], period)] > 1:
                item["is_conflict"] = True
                if "class" not in item["conflicts"]:
                    item["conflicts"].append("class")


def _detect_session_conflict(
    section,
    day_of_week,
    period_start,
    period_end,
    room,
    instructor_name,
    start_date=None,
    end_date=None,
    exclude_session_id=0,
):
    same_term_sessions = OpenCourseSession.objects.filter(
        section__academic_year=section.academic_year,
        section__semester=section.semester,
        day_of_week=int(day_of_week),
        is_active=True,
    ).select_related("section")
    if int(exclude_session_id or 0) > 0:
        same_term_sessions = same_term_sessions.exclude(id=int(exclude_session_id))

    normalized_room = str(room or "").strip()
    normalized_instructor = str(instructor_name or "").strip()
    candidate_period_start = int(period_start or 0)
    candidate_period_end = int(period_end or 0)
    if (
        candidate_period_start <= 0
        or candidate_period_end < candidate_period_start
        or candidate_period_end > len(SCHEDULE_PERIOD_SLOTS)
    ):
        return ""
    candidate_start_minutes = int(SCHEDULE_PERIOD_SLOTS[candidate_period_start - 1][0])
    candidate_end_minutes = int(SCHEDULE_PERIOD_SLOTS[candidate_period_end - 1][1])
    candidate_start_date = start_date if isinstance(start_date, date) else None
    candidate_end_date = end_date if isinstance(end_date, date) else None
    candidate_effective_start = candidate_start_date or date.min
    candidate_effective_end = candidate_end_date or date.max

    def _find_actual_overlap(target_qs):
        for session_obj in target_qs:
            other_period_start = int(getattr(session_obj, "period_start", 0) or 0)
            other_period_end = int(getattr(session_obj, "period_end", 0) or 0)
            if (
                other_period_start <= 0
                or other_period_end < other_period_start
                or other_period_end > len(SCHEDULE_PERIOD_SLOTS)
            ):
                continue
            other_start_minutes = int(SCHEDULE_PERIOD_SLOTS[other_period_start - 1][0])
            other_end_minutes = int(SCHEDULE_PERIOD_SLOTS[other_period_end - 1][1])
            # overlap th?i gian chu?n: cho phép ch?m biên (end == start) mà không báo trùng.
            time_overlapped = (
                candidate_start_minutes < other_end_minutes
                and candidate_end_minutes > other_start_minutes
            )
            if not time_overlapped:
                continue

            other_start_date = getattr(session_obj, "start_date", None) or None
            other_end_date = getattr(session_obj, "end_date", None) or None
            other_effective_start = other_start_date or date.min
            other_effective_end = other_end_date or date.max
            date_overlapped = (
                candidate_effective_start <= other_effective_end
                and candidate_effective_end >= other_effective_start
            )
            if date_overlapped:
                return session_obj
        return None

    def _build_conflict_payload(conflict_type, session_obj):
        if not session_obj:
            return {}
        subject_obj = getattr(getattr(session_obj, "section", None), "subject", None)
        return {
            "conflict_type": str(conflict_type or "").strip().lower(),
            "conflicting_session_id": int(getattr(session_obj, "id", 0) or 0),
            "subject_code": str(getattr(subject_obj, "subject_code", "") or "").strip(),
            "subject_name": str(getattr(subject_obj, "subject_name", "") or "").strip(),
            "class_code": str(getattr(getattr(session_obj, "section", None), "class_code", "") or "").strip(),
            "academic_year": str(getattr(getattr(session_obj, "section", None), "academic_year", "") or "").strip(),
            "semester": int(getattr(getattr(session_obj, "section", None), "semester", 0) or 0),
            "day_of_week": int(getattr(session_obj, "day_of_week", 0) or 0),
            "period_start": int(getattr(session_obj, "period_start", 0) or 0),
            "period_end": int(getattr(session_obj, "period_end", 0) or 0),
            "start_time": (
                getattr(session_obj, "start_time", None).isoformat()
                if getattr(session_obj, "start_time", None)
                else ""
            ),
            "end_time": (
                getattr(session_obj, "end_time", None).isoformat()
                if getattr(session_obj, "end_time", None)
                else ""
            ),
            "start_date": (
                getattr(session_obj, "start_date", None).isoformat()
                if getattr(session_obj, "start_date", None)
                else ""
            ),
            "end_date": (
                getattr(session_obj, "end_date", None).isoformat()
                if getattr(session_obj, "end_date", None)
                else ""
            ),
            "instructor_name": str(getattr(session_obj, "instructor_name", "") or "").strip(),
            "room": str(getattr(session_obj, "room", "") or "").strip(),
        }

    room_session = (
        _find_actual_overlap(same_term_sessions.filter(room__iexact=normalized_room))
        if normalized_room
        else None
    )
    if room_session and int(getattr(room_session, "id", 0) or 0) > 0:
        return {
            "error": "Trùng phòng học trong cùng khung giờ.",
            "debug": _build_conflict_payload("room", room_session),
        }

    instructor_session = (
        _find_actual_overlap(same_term_sessions.filter(instructor_name__iexact=normalized_instructor))
        if normalized_instructor
        else None
    )
    if instructor_session and int(getattr(instructor_session, "id", 0) or 0) > 0:
        return {
            "error": "Giảng viên đã có lớp trong cùng khung giờ.",
            "debug": _build_conflict_payload("instructor", instructor_session),
        }

    class_session = _find_actual_overlap(same_term_sessions.filter(section_id=section.id))
    if class_session and int(getattr(class_session, "id", 0) or 0) > 0:
        return {
            "error": "Lớp học phần bị trùng lịch với buổi đã có.",
            "debug": _build_conflict_payload("class", class_session),
        }

    return {}


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def schedule_dashboard_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    academic_year = str(request.GET.get("academic_year", "")).strip()
    semester_raw = str(request.GET.get("semester", "")).strip()
    major = _normalize_open_course_major_label(str(request.GET.get("major", "")).strip())
    if _is_all_filter_value(major) or _is_common_subject_major_label(major):
        major = ""
    cohort = str(request.GET.get("cohort", "")).strip()
    # Backward compatibility: frontend cÃ…Â© cÃƒÂ³ thÃ¯Â¿Â½f vÃ¡ÂºÂ«n gÃ¡Â»Â­i class_code.
    if not cohort:
        cohort = str(request.GET.get("class_code", "")).strip()
    normalized_cohort = str(cohort or "").strip().upper()

    semester = 0
    try:
        semester = int(semester_raw) if semester_raw else 0
    except (TypeError, ValueError):
        semester = 0
    has_explicit_academic_year_filter = bool(academic_year)
    has_explicit_semester_filter = bool(semester_raw.isdigit() and semester > 0)

    system_academic_year, system_semester = _resolve_open_course_system_term()
    if not academic_year:
        academic_year = system_academic_year
    if semester <= 0:
        semester = int(system_semester or 1)

    sections_qs = OpenCourseSection.objects.select_related("subject").all()
    if academic_year:
        sections_qs = sections_qs.filter(academic_year=academic_year)
    if semester > 0:
        sections_qs = sections_qs.filter(semester=semester)

    sections_scope_qs = sections_qs

    if major:
        normalized_major = _normalize_open_course_major_label(major)
        major_variants = {
            str(value).strip()
            for value in [
                major,
                normalized_major,
                str(normalized_major).replace("&", "và"),
                str(normalized_major).replace("và", "&"),
            ]
            if str(value).strip()
        }
        major_match_q = Q()
        for major_value in major_variants:
            major_match_q |= Q(major__iexact=major_value)

        # MÃƒÂ´n cÃƒÂ³ thÃ¯Â¿Â½f Ã¯Â¿Â½'Ã†Â°Ã¡Â»Â£c mÃ¯Â¿Â½Y dÃƒÂ¹ng chung cho nhiÃ¡Â»Âu chuyÃƒÂªn ngÃƒÂ nh nhÃ†Â°ng section chï¿½? trÃ¡Â»Â tÃ¯Â¿Â½>i 1 Subject row.
        # VÃƒÂ¬ vÃ¡ÂºÂ­y khi lÃ¡Â»Âc theo chuyÃƒÂªn ngÃƒÂ nh, ngoÃƒÂ i subject.major trÃ¡Â»Â±c tiÃ¡ÂºÂ¿p cÃ¡ÂºÂ§n match thÃƒÂªm theo subject_code
        # thuÃ¯Â¿Â½Tc chuyÃƒÂªn ngÃƒÂ nh Ã¯Â¿Â½'ang chÃ¡Â»Ân Ã¯Â¿Â½'Ã¯Â¿Â½f khÃƒÂ´ng lÃƒÂ m rÃ†Â¡i lÃ¯Â¿Â½>p hÃ¡Â»Âc phÃ¡ÂºÂ§n dÃƒÂ¹ng chung (vd: INF1063).
        selected_major_codes = list(
            Subject.objects.filter(major_match_q)
            .values_list("subject_code", flat=True)
            .distinct()
        )
        common_major_labels = [
            "Môn học chung",
            "Mon hoc chung",
            "Chương trình chung",
            "Chuong trinh chung",
            "MÃ¯Â¿Â½n h?c chung",
            "ChÃ†Â°Ã†Â¡ng trÃƒÂ¬nh chung",
        ]
        major_scope_q = Q()
        for common_label in common_major_labels:
            major_scope_q |= Q(subject__major__iexact=common_label)
        for major_value in major_variants:
            major_scope_q |= Q(subject__major__iexact=major_value)
        if selected_major_codes:
            major_scope_q |= Q(subject__subject_code__in=selected_major_codes)
        sections_qs = sections_qs.filter(major_scope_q).distinct()

    can_manage_schedule, schedule_block_reason = _can_manage_schedule_for_term(
        academic_year=academic_year,
        semester=semester,
        cohort=normalized_cohort,
    )

    if cohort:
        # Scope lÃ¯Â¿Â½>p/khoÃƒÂ¡ phÃ¡ÂºÂ£i bÃƒÂ¡m theo dÃ¡Â»Â¯ liï¿½?u lÃ¯Â¿Â½>p hÃ¡Â»Âc phÃ¡ÂºÂ§n Ã¯Â¿Â½'ÃƒÂ£ mÃ¯Â¿Â½Y/chÃ¯Â¿Â½'t,
        # khÃƒÂ´ng phÃ¡Â»Â¥ thuÃ¯Â¿Â½Tc trÃ¡ÂºÂ¡ng thÃƒÂ¡i Ã¯Â¿Â½'Ã¯Â¿Â½fng kÃƒÂ½ sinh viÃƒÂªn Ã¯Â¿Â½'Ã¯Â¿Â½f trÃƒÂ¡nh rÃ†Â¡i mÃƒÂ´n.
        sections_qs = sections_qs.filter(cohort__iexact=cohort)
        sections_scope_qs = sections_scope_qs.filter(cohort__iexact=cohort)

    # Chï¿½? hiÃ¯Â¿Â½fn thÃ¯Â¿Â½< lÃ¯Â¿Â½>p hÃ¡Â»Âc phÃ¡ÂºÂ§n Ã¯Â¿Â½'Ã¯Â¿Â½f xÃ¡ÂºÂ¿p lÃ¯Â¿Â½<ch khi Ã¯Â¿Â½'Ã¡Â»Â£t Ã¯Â¿Â½'Ã¯Â¿Â½fng kÃƒÂ½ cÃ¡Â»Â§a Ã¯Â¿Â½'ÃƒÂºng
    # nÃ¯Â¿Â½fm hÃ¡Â»Âc + hÃ¡Â»Âc kÃ¡Â»Â³ + lÃ¯Â¿Â½>p/khoÃƒÂ¡ Ã¯Â¿Â½'ÃƒÂ£ chÃ¯Â¿Â½'t hoÃ¡ÂºÂ·c Ã¯Â¿Â½'ÃƒÂ£ hÃ¡ÂºÂ¿t hÃ¡ÂºÂ¡n.
    term_published_global = _is_schedule_term_published(academic_year, semester)
    registration_closed_for_term = False
    if academic_year and semester > 0 and normalized_cohort:
        limit_record = _resolve_open_course_registration_limit_record(
            academic_year=academic_year,
            semester=semester,
            cohort=normalized_cohort,
        )
        status_value = (
            str(
                getattr(
                    limit_record,
                    "registration_status",
                    OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN,
                )
                or OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN
            )
            .strip()
            .lower()
        )
        registration_closed_for_term = (
            status_value == OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED
            or _is_registration_window_closed_by_time(
                academic_year=academic_year,
                semester=semester,
                cohort=normalized_cohort,
            )
        )

    if not registration_closed_for_term and not term_published_global:
        scoped_section_ids = list(sections_qs.values_list("id", flat=True))
        has_existing_sessions = False
        if scoped_section_ids:
            has_existing_sessions = OpenCourseSession.objects.filter(
                section_id__in=scoped_section_ids,
                is_active=True,
            ).exists()
        if not has_existing_sessions:
            sections_qs = sections_qs.none()
            sections_scope_qs = sections_scope_qs.none()

    # Uu tiên hi?n th? l?p h?c ph?n dã có sinh viên dang ký th?c t?
    # (active + pending/confirmed) d? dashboard g?n hon.
    # Tuy nhiên n?u không có dang ký nào thì v?n ph?i cho phép admin x?p l?ch
    # trên các l?p h?c ph?n dã m? dúng k?/l?p (tránh ch?n thao tác c?a l?p m?i).
    registered_section_ids = list(
        SubjectRegistrationItem.objects.filter(
            section_id__in=sections_qs.values_list("id", flat=True),
            status=SubjectRegistrationItem.STATUS_ACTIVE,
            registration__status__in=[
                SubjectRegistration.STATUS_PENDING,
                SubjectRegistration.STATUS_CONFIRMED,
            ],
            registration__academic_year=F("section__academic_year"),
            registration__semester=F("section__semester"),
        )
        .values_list("section_id", flat=True)
        .distinct()
    )
    if registered_section_ids:
        sections_qs = sections_qs.filter(id__in=registered_section_ids)
        sections_scope_qs = sections_scope_qs.filter(id__in=registered_section_ids)

    if major and cohort:
        candidate_rows = SubjectRegistrationItem.objects.filter(
            section_id__in=sections_qs.values_list("id", flat=True),
            status=SubjectRegistrationItem.STATUS_ACTIVE,
            registration__status__in=[
                SubjectRegistration.STATUS_PENDING,
                SubjectRegistration.STATUS_CONFIRMED,
            ],
            registration__academic_year=F("section__academic_year"),
            registration__semester=F("section__semester"),
            registration__student__class_name__iexact=cohort,
        ).values_list("section_id", "registration__student__major")
        matched_section_ids = {
            int(section_id)
            for section_id, student_major in candidate_rows
            if int(section_id or 0) > 0 and _major_matches_filter(student_major, major)
        }
        if matched_section_ids:
            sections_qs = sections_qs.filter(id__in=matched_section_ids)
            sections_scope_qs = sections_scope_qs.filter(id__in=matched_section_ids)
        else:
            sections_qs = sections_qs.none()
            sections_scope_qs = sections_scope_qs.none()

    # KhÃƒÂ´ng chÃ¡ÂºÂ·n dÃ¡Â»Â¯ liï¿½?u hiÃ¯Â¿Â½fn thÃ¯Â¿Â½< khi chÃ†Â°a Ã¯Â¿Â½'Ã¡Â»Â§ Ã¯Â¿Â½'iÃ¡Â»Âu kiï¿½?n "quÃ¡ÂºÂ£n lÃƒÂ½/xÃ¡ÂºÂ¿p lÃ¯Â¿Â½<ch".
    # Admin vÃ¡ÂºÂ«n phÃ¡ÂºÂ£i xem Ã¯Â¿Â½'Ã†Â°Ã¡Â»Â£c lÃ¯Â¿Â½<ch cÃ¡Â»Â§a cÃƒÂ¡c hÃ¡Â»Âc kÃ¡Â»Â³ cÃ…Â© nÃ¡ÂºÂ¿u dÃ¡Â»Â¯ liï¿½?u tÃ¯Â¿Â½"n tÃ¡ÂºÂ¡i.
    # QuyÃ¡Â»Ân chï¿½?nh sÃ¡Â»Â­a vÃ¡ÂºÂ«n Ã¯Â¿Â½'Ã†Â°Ã¡Â»Â£c khÃƒÂ³a bÃ¯Â¿Â½Yi `can_edit` Ã¯Â¿Â½Y phÃ¡ÂºÂ§n response.

    sections = list(sections_qs.order_by("class_code"))
    section_ids = [item.id for item in sections]
    sessions_qs = OpenCourseSession.objects.select_related("section", "section__subject").filter(
        section_id__in=section_ids,
        is_active=True,
    )
    session_map = defaultdict(list)
    for session_obj in sessions_qs:
        session_map[int(session_obj.section_id)].append(session_obj)

    rows = []
    for section in sections:
        current_sessions = sorted(
            session_map.get(int(section.id), []),
            key=lambda item: (int(item.day_of_week or 0), int(item.period_start or 0), int(item.id or 0)),
        )
        if current_sessions:
            rows.extend(_serialize_session_row(item) for item in current_sessions)

    _build_schedule_conflicts(rows)

    all_sections_qs = OpenCourseSection.objects.select_related("subject").all()
    major_pool = {}

    # Uu tiên chuyên ngành dã công b? chính th?c theo dúng l?p/khoá + nam h?c + h?c k?.
    published_major_values = []
    if normalized_cohort and academic_year and semester > 0:
        published_major_values = list(
            MajorSelectionPublishedMajorSnapshot.objects.select_related("period", "student")
            .filter(
                period__academic_year=academic_year,
                period__semester=semester,
                period__class_name__iexact=normalized_cohort,
                period__status=MajorSelectionPeriod.STATUS_PUBLISHED,
            )
            .exclude(published_major__exact="")
            .values_list("published_major", flat=True)
            .distinct()
        )
    for major_value in published_major_values:
        normalized_major = _normalize_open_course_major_label(major_value)
        if not normalized_major or _is_common_subject_major_label(normalized_major):
            continue
        major_pool[normalized_major.lower()] = normalized_major

    # Fallback: chuyên ngành th?c t? trên h? so sinh viên theo l?p/khoá dã ch?n.
    if normalized_cohort:
        student_major_values = Student.objects.filter(
            class_name__iexact=normalized_cohort
        ).values_list("major", flat=True)
        for major_value in student_major_values:
            normalized_major = _normalize_open_course_major_label(major_value)
            if not normalized_major or _is_common_subject_major_label(normalized_major):
                continue
            major_pool[normalized_major.lower()] = normalized_major

    # Ch? fallback t? section khi chua có ngu?n chuyên ngành chu?n theo cohort.
    # Tránh hi?n th? ngành "rác" không còn thu?c sinh viên/cohort hi?n t?i.
    has_authoritative_cohort_majors = bool(normalized_cohort and major_pool)
    if not has_authoritative_cohort_majors:
        for item in sections_scope_qs:
            normalized_major = _normalize_open_course_major_label(getattr(item.subject, "major", ""))
            if not normalized_major or _is_common_subject_major_label(normalized_major):
                continue
            major_pool[normalized_major.lower()] = normalized_major

    majors = sorted(
        major_pool.values(),
        key=lambda value: str(value or "").strip().lower(),
    )
    # ?n l?a ch?n "MÃ¯Â¿Â½n h?c chung/Chuong trÃ¯Â¿Â½nh chung" kh?i dropdown chuyÃ¯Â¿Â½n ngÃ¯Â¿Â½nh.
    # MÃ¯Â¿Â½n chung v?n du?c phÃ¯Â¿Â½n tÃ¯Â¿Â½n vÃ¯Â¿Â½o t?ng chuyÃ¯Â¿Â½n ngÃ¯Â¿Â½nh qua major_scope_q ? trÃ¯Â¿Â½n.
    majors = [
        item
        for item in majors
        if not _is_common_subject_major_label(item)
        and str(item or "").strip().lower() not in {
            "môn học chung",
            "mon hoc chung",
            "chương trình chung",
            "chuong trinh chung",
            "mÃ¯Â¿Â½n h?c chung",
            "chuong trÃ¯Â¿Â½nh chung",
        }
    ]
    if _is_common_subject_major_label(major):
        major = ""
    cohort_program_years = set()
    if normalized_cohort:
        cohort_programs_qs = TrainingProgram.objects.filter(
            is_published=True,
            cohort__iexact=normalized_cohort,
        )
        for program in cohort_programs_qs:
            expanded_years = _expand_academic_year_span(str(getattr(program, "academic_year", "") or "").strip())
            if expanded_years:
                cohort_program_years.update(expanded_years)
            else:
                normalized_program_year = _normalize_academic_year(str(getattr(program, "academic_year", "") or "").strip())
                if normalized_program_year:
                    cohort_program_years.add(normalized_program_year)

    if normalized_cohort:
        cohort_section_years = {
            _normalize_academic_year(str(value or "").strip())
            for value in OpenCourseSection.objects.filter(cohort__iexact=normalized_cohort).values_list(
                "academic_year", flat=True
            )
            if str(value or "").strip()
        }
        cohort_section_years = {value for value in cohort_section_years if value}
        inferred_span = ""
        cohort_match = re.search(r"\b(\d{2})TH\d{1,2}\b", normalized_cohort, flags=re.IGNORECASE)
        if cohort_match:
            cohort_year = int(cohort_match.group(1))
            start_year = 2000 + ((cohort_year - 3) % 100)
            inferred_span = f"{start_year}-{start_year + 4}"
        if not inferred_span:
            inferred_span = _infer_student_academic_year(class_name=normalized_cohort)
        inferred_cohort_years = {
            _normalize_academic_year(value)
            for value in _expand_academic_year_span(inferred_span)
            if _normalize_academic_year(value)
        }
        # Khi đã chọn cohort cụ thể, dropdown năm học phải bám đúng niên khóa cohort,
        # không trộn thêm năm từ nguồn dữ liệu khác.
        if inferred_cohort_years:
            academic_years = sorted(inferred_cohort_years, reverse=True)
        else:
            academic_years = sorted(cohort_program_years | cohort_section_years, reverse=True)
    else:
        academic_years = sorted(
            {str(item.academic_year).strip() for item in all_sections_qs if str(item.academic_year or "").strip()},
            reverse=True,
        )
    semesters = sorted({int(item.semester) for item in all_sections_qs if int(item.semester or 0) > 0})
    cohort_values = sorted(
        {
            str(value).strip()
            for value in Student.objects.values_list("class_name", flat=True)
            if str(value or "").strip()
        },
        key=lambda x: x.lower(),
    )
    # Chï¿½? trÃ¡ÂºÂ£ vÃ¡Â»Â lÃ¯Â¿Â½>p hÃ¡Â»Âc phÃ¡ÂºÂ§n theo Ã¯Â¿Â½'ÃƒÂºng scope filter hiï¿½?n tÃ¡ÂºÂ¡i Ã¯Â¿Â½'Ã¯Â¿Â½f
    # trÃƒÂ¡nh lÃ†Â°u session vÃƒÂ o lÃ¯Â¿Â½>p ngoÃƒÂ i phÃ¡ÂºÂ¡m vi Ã¯Â¿Â½'ang xem rÃ¯Â¿Â½"i UI tÃ†Â°Ã¯Â¿Â½Yng "khÃƒÂ´ng lÃ†Â°u".
    section_options = [
        {
            "id": item.id,
            "class_code": item.class_code,
            "class_code_short": _compact_section_class_code(
                item.class_code,
                item.subject.subject_code,
            ),
            "subject_code": item.subject.subject_code,
            "subject_name": item.subject.subject_name,
            "total_periods": int(getattr(item.subject, "total_periods", 0) or 0),
            "major": item.subject.major,
            "academic_year": item.academic_year,
            "semester": item.semester,
        }
        for item in sorted(sections, key=lambda row: (str(row.class_code or "").lower(), int(row.id or 0)))
    ]

    term_published = _is_schedule_scope_published(
        academic_year=academic_year,
        semester=semester,
        cohort=normalized_cohort,
    )
    hard_locked_by_scores = _is_schedule_scope_hard_locked_by_scores(
        academic_year=academic_year,
        semester=semester,
        cohort=normalized_cohort,
    )
    override_edit = _is_schedule_edit_override_enabled(
        academic_year=academic_year,
        semester=semester,
        cohort=normalized_cohort,
    )
    can_edit = bool(can_manage_schedule and not hard_locked_by_scores and (override_edit or not term_published))

    return JsonResponse(
        {
            "filters": {
                "academic_years": academic_years,
                "semesters": semesters,
                "majors": majors,
                "cohorts": cohort_values,
                "selected": {
                    "academic_year": academic_year,
                    "semester": semester,
                    "major": major,
                    "cohort": cohort,
                },
            },
            "rows": rows,
            "section_options": section_options,
            "publication": {
                "status": SchedulePublication.STATUS_PUBLISHED if term_published else SchedulePublication.STATUS_DRAFT,
                "can_edit": can_edit,
            },
            "meta": {
                "total_sections": len(rows),
                "total_conflicts": sum(1 for item in rows if item["is_conflict"]),
                "publication_action_locked": bool(hard_locked_by_scores),
                "publication_action_locked_reason": (
                    "Học kỳ đã kết thúc. Không thể chỉnh sửa lịch học."
                    if hard_locked_by_scores
                    else ""
                ),
                "edit_block_reason": (
                    (
                        "Học kỳ đã công bố. Chỉ có thể xem lịch."
                        if term_published and not override_edit
                        else (
                            "Học kỳ đã kết thúc. Không thể chỉnh sửa lịch học."
                            if hard_locked_by_scores
                            else (schedule_block_reason if not can_manage_schedule else "")
                        )
                    )
                ),
            },
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST", "PUT", "DELETE"])
@login_required(login_url="webs:signin")
def schedule_session_save_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        payload = json.loads(request.body.decode("utf-8")) if request.body else {}
    except (TypeError, ValueError):
        payload = {}

    if request.method == "DELETE":
        session_id = 0
        try:
            session_id = int(payload.get("session_id") or 0)
        except (TypeError, ValueError):
            session_id = 0
        if session_id <= 0:
            return JsonResponse(
                {"error": "Thiếu session_id để xóa buổi học."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        session_obj = (
            OpenCourseSession.objects.select_related("section")
            .filter(id=session_id, is_active=True)
            .first()
        )
        if not session_obj:
            return JsonResponse(
                {"error": "Không tìm thấy buổi học để xóa."},
                status=404,
                json_dumps_params={"ensure_ascii": False},
            )
        cohort = str(payload.get("cohort") or "").strip().upper()
        if _is_schedule_scope_hard_locked_by_scores(
            session_obj.section.academic_year,
            session_obj.section.semester,
            cohort=cohort or getattr(session_obj.section, "cohort", ""),
        ):
            return JsonResponse(
                {"error": "Học kỳ đã kết thúc. Không thể chỉnh sửa lịch học."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        override_edit = _is_schedule_edit_override_enabled(
            academic_year=session_obj.section.academic_year,
            semester=session_obj.section.semester,
            cohort=cohort or getattr(session_obj.section, "cohort", ""),
        )
        if _is_schedule_scope_published(
            session_obj.section.academic_year,
            session_obj.section.semester,
            cohort=cohort or getattr(session_obj.section, "cohort", ""),
        ) and not override_edit:
            return JsonResponse(
                {"error": "Học kỳ đã công bố. Không thể xóa buổi học."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        can_manage_schedule, schedule_block_reason = _can_manage_schedule_for_term(
            academic_year=session_obj.section.academic_year,
            semester=session_obj.section.semester,
            cohort=cohort,
        )
        if not can_manage_schedule:
            return JsonResponse(
                {"error": schedule_block_reason or "Chưa đủ điều kiện để xóa buổi học."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        with transaction.atomic():
            before_snapshot = _snapshot_session_state(session_obj)
            session_obj.is_active = False
            session_obj.save(update_fields=["is_active", "updated_at"])
            _log_schedule_session_history(
                request=request,
                section=session_obj.section,
                session_obj=session_obj,
                action_key="deleted",
                before_snapshot=before_snapshot,
                after_snapshot=None,
                cohort=cohort,
            )

        return JsonResponse(
            {"message": "Đã xóa buổi học."},
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        parsed = _parse_schedule_session_payload(payload)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400, json_dumps_params={"ensure_ascii": False})

    section = (
        OpenCourseSection.objects.select_related("subject")
        .filter(id=int(parsed["section_id"]))
        .first()
    )
    if not section:
        return JsonResponse({"error": "Không tìm thấy lớp học phần."}, status=404, json_dumps_params={"ensure_ascii": False})
    cohort = str(payload.get("cohort") or "").strip().upper()
    if _is_schedule_scope_hard_locked_by_scores(
        section.academic_year,
        section.semester,
        cohort=cohort or getattr(section, "cohort", ""),
    ):
        return JsonResponse(
            {"error": "Học kỳ đã kết thúc. Không thể chỉnh sửa lịch học."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    override_edit = _is_schedule_edit_override_enabled(
        academic_year=section.academic_year,
        semester=section.semester,
        cohort=cohort or getattr(section, "cohort", ""),
    )
    if _is_schedule_scope_published(
        section.academic_year,
        section.semester,
        cohort=cohort or getattr(section, "cohort", ""),
    ) and not override_edit:
        return JsonResponse(
            {"error": "Học kỳ đã công bố. Không thể chỉnh sửa thời khóa biểu."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    can_manage_schedule, schedule_block_reason = _can_manage_schedule_for_term(
        academic_year=section.academic_year,
        semester=section.semester,
        cohort=cohort,
    )
    if not can_manage_schedule:
        return JsonResponse(
            {"error": schedule_block_reason or "Chưa đủ điều kiện để lưu buổi học."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    session_obj = None
    exclude_session_id = 0
    old_section = None
    if request.method == "PUT":
        session_id = 0
        try:
            session_id = int(payload.get("session_id") or 0)
        except (TypeError, ValueError):
            session_id = 0
        if session_id <= 0:
            return JsonResponse(
                {"error": "Thiếu session_id để cập nhật buổi học."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        session_obj = (
            OpenCourseSession.objects.select_related("section")
            .filter(id=session_id, is_active=True)
            .first()
        )
        if not session_obj:
            return JsonResponse(
                {"error": "Không tìm thấy buổi học để cập nhật."},
                status=404,
                json_dumps_params={"ensure_ascii": False},
            )
        exclude_session_id = session_obj.id
        old_section = session_obj.section

    period_start = int(parsed["period_start"])
    period_end = int(parsed["period_end"])
    conflict_result = _detect_session_conflict(
        section=section,
        day_of_week=int(parsed["day_of_week"]),
        period_start=period_start,
        period_end=period_end,
        room=str(parsed["room"]).strip(),
        instructor_name=str(parsed["instructor_name"]).strip(),
        start_date=parsed.get("start_date"),
        end_date=parsed.get("end_date"),
        exclude_session_id=exclude_session_id,
    )
    if conflict_result:
        debug_payload = dict(conflict_result.get("debug") or {})
        debug_payload["current_payload"] = {
            "section_id": int(parsed["section_id"]),
            "class_code": str(getattr(section, "class_code", "") or "").strip(),
            "academic_year": str(getattr(section, "academic_year", "") or "").strip(),
            "semester": int(getattr(section, "semester", 0) or 0),
            "day_of_week": int(parsed["day_of_week"]),
            "period_start": int(period_start),
            "period_end": int(period_end),
            "start_time": parsed.get("start_time").isoformat() if parsed.get("start_time") else "",
            "end_time": parsed.get("end_time").isoformat() if parsed.get("end_time") else "",
            "start_date": parsed.get("start_date").isoformat() if parsed.get("start_date") else "",
            "end_date": parsed.get("end_date").isoformat() if parsed.get("end_date") else "",
            "instructor_name": str(parsed.get("instructor_name") or "").strip(),
            "room": str(parsed.get("room") or "").strip(),
            "cohort": str(cohort or "").strip().upper(),
        }
        return JsonResponse(
            {
                "error": str(conflict_result.get("error") or "Không thể lưu buổi học do xung đột lịch."),
                "conflict_debug": debug_payload,
            },
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    with transaction.atomic():
        if request.method == "PUT" and session_obj is not None:
            before_snapshot = _snapshot_session_state(session_obj)
            session_obj.section = section
            session_obj.day_of_week = int(parsed["day_of_week"])
            session_obj.period_start = period_start
            session_obj.period_end = period_end
            session_obj.start_time = parsed.get("start_time")
            session_obj.end_time = parsed.get("end_time")
            session_obj.room = str(parsed.get("room") or "").strip()
            session_obj.instructor_name = str(parsed.get("instructor_name") or "").strip()
            session_obj.start_date = parsed.get("start_date")
            session_obj.end_date = parsed.get("end_date")
            session_obj.save()
            after_snapshot = _snapshot_session_state(session_obj)
            action_key = "moved" if old_section and old_section.id != section.id else "updated"
            _log_schedule_session_history(
                request=request,
                section=section,
                session_obj=session_obj,
                action_key=action_key,
                before_snapshot=before_snapshot,
                after_snapshot=after_snapshot,
                cohort=cohort,
            )
        else:
            created_session = OpenCourseSession.objects.create(
                section=section,
                day_of_week=int(parsed["day_of_week"]),
                period_start=period_start,
                period_end=period_end,
                start_time=parsed.get("start_time"),
                end_time=parsed.get("end_time"),
                room=str(parsed.get("room") or "").strip(),
                instructor_name=str(parsed.get("instructor_name") or "").strip(),
                start_date=parsed.get("start_date"),
                end_date=parsed.get("end_date"),
            )
            _log_schedule_session_history(
                request=request,
                section=section,
                session_obj=created_session,
                action_key="created",
                before_snapshot=None,
                after_snapshot=_snapshot_session_state(created_session),
                cohort=cohort,
            )

    return JsonResponse(
        {
            "message": "Đã cập nhật buổi học." if request.method == "PUT" else "Đã lưu buổi học.",
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def schedule_session_history_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    section_id_raw = str(request.GET.get("section_id", "")).strip()
    try:
        section_id = int(section_id_raw) if section_id_raw else 0
    except (TypeError, ValueError):
        section_id = 0
    if section_id <= 0:
        return JsonResponse(
            {"error": "Thiếu section_id để xem lịch sử."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    section = (
        OpenCourseSection.objects.select_related("subject")
        .filter(id=section_id)
        .first()
    )
    if not section:
        return JsonResponse(
            {"error": "Không tìm thấy lớp học phần."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )

    entries_qs = (
        ScheduleSessionHistory.objects.filter(section_id=section_id)
        .order_by("-created_at", "-id")[:50]
    )
    action_label_map = {
        "created": "Tạo buổi học",
        "updated": "Cập nhật buổi học",
        "deleted": "Xóa buổi học",
        "moved": "Chuyển lớp học phần",
        "publication_updated": "Cập nhật công bố lịch học",
    }
    entries = []
    for item in entries_qs:
        local_time = timezone.localtime(item.created_at) if item.created_at else None
        action_key = str(item.action_key or "").strip().lower()
        canonical_action_label = action_label_map.get(action_key, "")
        raw_changes = item.changes if isinstance(item.changes, list) else []
        normalized_changes = []
        for change in raw_changes:
            if not isinstance(change, dict):
                continue
            normalized_changes.append(
                {
                    "field": str(change.get("field") or "").strip(),
                    "label": _repair_mojibake_text(change.get("label") or "").strip() or "--",
                    "before": _normalize_schedule_history_change_text(change.get("before") or ""),
                    "after": _normalize_schedule_history_change_text(change.get("after") or ""),
                }
            )
        entries.append(
            {
                "id": item.id,
                "action_key": str(item.action_key or "").strip(),
                "action_label": canonical_action_label or _repair_mojibake_text(item.action_label or "").strip() or "Cập nhật buổi học",
                "actor_name": str(item.actor_name or "").strip() or "Admin",
                "actor_initial": str(item.actor_initial or "").strip() or "A",
                "changed_at": item.created_at.isoformat() if item.created_at else "",
                "changed_at_text": local_time.strftime("%d/%m/%Y %H:%M") if local_time else "--",
                "changes": normalized_changes,
                "note": _repair_mojibake_text(item.note or "").strip(),
            }
        )

    return JsonResponse(
        {
            "section": {
                "id": section.id,
                "class_code": str(section.class_code or "").strip(),
                "subject_code": str(section.subject.subject_code or "").strip(),
                "subject_name": str(section.subject.subject_name or "").strip(),
            },
            "entries": entries,
            "meta": {
                "total": len(entries),
            },
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST", "PUT"])
@login_required(login_url="webs:signin")
def schedule_publication_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        payload = json.loads(request.body.decode("utf-8")) if request.body else {}
    except (TypeError, ValueError):
        payload = {}

    academic_year = _normalize_academic_year(str(payload.get("academic_year") or "").strip())
    semester_raw = str(payload.get("semester") or "").strip()
    try:
        semester = int(semester_raw)
    except (TypeError, ValueError):
        semester = 0
    if not academic_year or semester <= 0:
        return JsonResponse(
            {"error": "Thiếu năm học hoặc học kỳ để cập nhật trạng thái."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    cohort = str(payload.get("cohort") or "").strip().upper()
    if _is_schedule_scope_hard_locked_by_scores(academic_year, semester, cohort=cohort):
        return JsonResponse(
            {"error": "Học kỳ đã kết thúc. Không thể chỉnh sửa lịch học."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    publication = _resolve_schedule_publication(academic_year, semester, create_if_missing=True)
    # Trạng thái trên màn schedule-management là theo đúng scope cohort + năm học + học kỳ.
    before_status = _resolve_schedule_scope_publication_status(
        academic_year=academic_year,
        semester=semester,
        cohort=cohort,
    )

    if request.method == "PUT":
        after_status = SchedulePublication.STATUS_DRAFT
        publication.status = SchedulePublication.STATUS_DRAFT
        publication.published_at = None
        publication.published_by = None
        publication.save(update_fields=["status", "published_at", "published_by", "updated_at"])
        _log_schedule_publication_history(
            request=request,
            academic_year=academic_year,
            semester=semester,
            before_status=before_status,
            after_status=after_status,
            cohort=cohort,
        )
        return JsonResponse(
            {
                "message": "Đã về trạng thái nháp. Vui lòng công bố lại sau khi chỉnh sửa.",
                "publication": {
                    "status": after_status,
                    "can_edit": True,
                },
            },
            json_dumps_params={"ensure_ascii": False},
        )

    after_status = SchedulePublication.STATUS_PUBLISHED
    publication.status = SchedulePublication.STATUS_PUBLISHED
    publication.published_at = timezone.now()
    publication.published_by = request.user if getattr(request, "user", None) else None
    publication.save(update_fields=["status", "published_at", "published_by", "updated_at"])
    _log_schedule_publication_history(
        request=request,
        academic_year=academic_year,
        semester=semester,
        before_status=before_status,
        after_status=after_status,
        cohort=cohort,
    )

    return JsonResponse(
        {
            "message": "Đã công bố thời khóa biểu học kỳ.",
            "publication": {
                "status": after_status,
                "can_edit": False,
            },
        },
        json_dumps_params={"ensure_ascii": False},
    )


# =========================================================
def alert_management(request):
    return render(request, "adminpanel/alert-management/alert-management.html")


def _alert_reason_catalog():
    return [
        {"key": "gpa_low", "label": "GPA tích lũy thấp"},
        {"key": "failed_some", "label": "Môn học chưa đạt"},
        {"key": "failed_many", "label": "Môn học chưa đạt"},
        {"key": "credit_backlog", "label": "Tín chỉ nợ"},
    ]


def _alert_reason_filter_catalog():
    return [
        {"key": "gpa_low", "label": "GPA tích lũy thấp"},
        {"key": "failed", "label": "Môn học chưa đạt"},
        {"key": "credit_backlog", "label": "Tín chỉ nợ"},
    ]


def _reason_filter_matches(reason_filter, reason_keys):
    filter_value = str(reason_filter or "").strip().lower()
    if not filter_value:
        return True

    reason_key_set = set(reason_keys or [])
    if filter_value == "gpa_low":
        return bool({"gpa_low", "gpa_critical"} & reason_key_set)
    if filter_value == "failed":
        return bool({"failed_some", "failed_many"} & reason_key_set)
    if filter_value == "credit_backlog":
        return "credit_backlog" in reason_key_set
    return False


def _alert_reason_detail(reason_key, effective_gpa, failed_count, earned_credits, required_credits):
    failed_count_value = max(int(failed_count or 0), 0)
    if reason_key == "gpa_low":
        return "GPA tích lũy hiện tại dưới ngưỡng cảnh báo học vụ."
    if reason_key == "failed_many":
        return f"Sinh viên có {failed_count_value} học phần chưa đạt cần ưu tiên học lại."
    if reason_key == "failed_some":
        return f"Sinh viên có {failed_count_value} học phần chưa đạt cần ưu tiên học lại."
    if reason_key == "credit_backlog":
        return "Sinh viên còn tín chỉ chưa hoàn thành."
    return "Chưa xác định"


def _alert_primary_reason(reason_keys):
    priority = ["gpa_low", "failed_many", "failed_some", "credit_backlog"]
    for key in priority:
        if key in reason_keys:
            return key
    return reason_keys[0] if reason_keys else ""


def _alert_level_from_warning_level(warning_level):
    level_value = int(warning_level or 0)
    if level_value >= 3:
        return "danger", "NGUY HIỂM"
    if level_value == 2:
        return "risk", "NGUY CƠ"
    if level_value == 1:
        return "watch", "CẦN THEO DÕI"
    return "normal", "BÌNH THƯỜNG"


def _safe_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def alert_dashboard_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    academic_year = str(request.GET.get("academic_year", "")).strip()
    semester_raw = str(request.GET.get("semester", "")).strip()
    level = str(request.GET.get("level", "")).strip().lower()
    reason = str(request.GET.get("reason", "")).strip().lower()
    cohort = str(request.GET.get("major", "")).strip().upper()
    page_raw = str(request.GET.get("page", "1")).strip()

    semester = 0
    try:
        semester = int(semester_raw) if semester_raw else 0
    except (TypeError, ValueError):
        semester = 0
    has_explicit_academic_year_filter = bool(str(academic_year or "").strip())
    has_explicit_semester_filter = bool(semester_raw.isdigit() and semester > 0)

    page_number = 1
    try:
        page_number = int(page_raw) if page_raw else 1
    except (TypeError, ValueError):
        page_number = 1
    page_number = max(page_number, 1)

    all_sections_qs = OpenCourseSection.objects.select_related("subject").all()
    scoped_sections_qs = all_sections_qs
    if academic_year:
        scoped_sections_qs = scoped_sections_qs.filter(academic_year=academic_year)
    if semester > 0:
        scoped_sections_qs = scoped_sections_qs.filter(semester=semester)
    if cohort:
        scoped_sections_qs = scoped_sections_qs.filter(cohort__iexact=cohort)
    scoped_section_ids = list(scoped_sections_qs.values_list("id", flat=True))

    students_qs = Student.objects.all().order_by("student_code")
    if cohort:
        students_qs = students_qs.filter(class_name__iexact=cohort)
    students = list(students_qs)
    student_by_id = {item.id: item for item in students}
    student_ids = [int(item.id) for item in students if int(getattr(item, "id", 0) or 0) > 0]
    students_with_completed_scores = set(
        ScoreRecord.objects.filter(
            student_id__in=student_ids,
            published_process_score__isnull=False,
            published_final_exam_score__isnull=False,
        ).values_list("student_id", flat=True)
    ) if student_ids else set()
    completed_terms_by_student = defaultdict(set)
    if student_ids:
        for student_id, term_year, term_semester in (
            ScoreRecord.objects.filter(
                student_id__in=student_ids,
                published_process_score__isnull=False,
                published_final_exam_score__isnull=False,
            )
            .select_related("section")
            .values_list("student_id", "section__academic_year", "section__semester")
        ):
            year_text = _normalize_academic_year(term_year)
            semester_value = int(term_semester or 0)
            if year_text and semester_value in {1, 2, 3}:
                completed_terms_by_student[int(student_id)].add((year_text, semester_value))

    def _term_sort_key(year_text, semester_value):
        normalized = _normalize_academic_year(year_text)
        match = re.fullmatch(r"(\d{4})-(\d{4})", normalized or "")
        start_year = int(match.group(1)) if match else 0
        return (start_year, int(semester_value or 0))

    def _latest_completed_term(student_id):
        terms = sorted(
            list(completed_terms_by_student.get(int(student_id or 0), set())),
            key=lambda item: _term_sort_key(item[0], item[1]),
            reverse=True,
        )
        if not terms:
            return "", 0
        year_text, sem = terms[0]
        return _normalize_academic_year(year_text), int(sem or 0)

    def _resolve_student_stage(student, term_year="", term_semester=0):
        eval_year = _normalize_academic_year(term_year)
        eval_semester = int(term_semester or 0)
        if not eval_year or eval_semester not in {1, 2, 3}:
            eval_year, eval_semester = _latest_completed_term(student.id)

        student_year = _normalize_academic_year(_ensure_student_academic_year(student, save_if_missing=False))
        student_match = re.fullmatch(r"(\d{4})-(\d{4})", student_year or "")
        eval_match = re.fullmatch(r"(\d{4})-(\d{4})", eval_year or "")
        if student_match and eval_match and eval_semester in {1, 2, 3}:
            start_year = int(student_match.group(1))
            current_year = int(eval_match.group(1))
            study_year = current_year - start_year + 1
            if study_year == 1:
                if eval_semester == 1:
                    return "NO_EVAL"
                return "EARLY"
            if study_year == 2:
                return "MID"
            if study_year >= 3:
                return "LATE"

        completed_count = len(completed_terms_by_student.get(int(student.id or 0), set()))
        if completed_count <= 0:
            return "NO_EVAL"
        if completed_count <= 3:
            if completed_count == 1 and eval_semester == 1:
                return "NO_EVAL"
            return "EARLY"
        if completed_count <= 6:
            return "MID"
        return "LATE"

    def _classify_alert_by_stage(stage, gpa_value, failed_count, earned_credits, required_credits):
        if stage == "NO_EVAL":
            return [], ""

        reason_keys = []
        failed_count_value = int(failed_count or 0)

        if stage == "EARLY":
            if gpa_value is not None and float(gpa_value) < 2.0:
                reason_keys.append("gpa_low")
            if failed_count_value >= 3:
                reason_keys.append("failed_many")
            elif failed_count_value >= 1:
                reason_keys.append("failed_some")
            return (reason_keys, "risk") if reason_keys else ([], "")

        if gpa_value is not None:
            if float(gpa_value) < 1.0:
                reason_keys.append("gpa_critical")
            elif float(gpa_value) < 2.0:
                reason_keys.append("gpa_low")

        if failed_count_value >= 3:
            reason_keys.append("failed_many")
        elif failed_count_value >= 1:
            reason_keys.append("failed_some")

        if int(required_credits or 0) > 0 and int(earned_credits or 0) > 0:
            backlog_threshold = int(int(required_credits or 0) * 0.35)
            if int(earned_credits or 0) < backlog_threshold:
                reason_keys.append("credit_backlog")

        if not reason_keys:
            return [], ""
        severity = "danger" if ("gpa_critical" in reason_keys or "failed_many" in reason_keys) else "risk"
        return reason_keys, severity

    student_metric_by_id = {}
    for student in students:
        computed_gpa, earned_credits, required_credits = _calculate_student_metrics_from_scores(
            student,
            program=_resolve_program_for_student(student),
        )
        student_metric_by_id[student.id] = (
            float(computed_gpa or 0.0),
            int(earned_credits or 0),
            int(required_credits or 0),
        )
    setting = GeneralSetting.objects.first()
    warning_thresholds = warning_thresholds_from_values(
        level_3=getattr(setting, "warning_level_3_gpa", 1.0),
        level_2=getattr(setting, "warning_level_2_gpa", 1.5),
        level_1=getattr(setting, "warning_level_1_gpa", 2.0),
    )

    records_qs = ScoreRecord.objects.select_related("student", "section", "section__subject").all()
    if scoped_section_ids:
        records_qs = records_qs.filter(section_id__in=scoped_section_ids)
    elif academic_year or semester > 0 or major:
        records_qs = records_qs.none()

    score_agg_by_student = {}
    for record in records_qs.order_by("-updated_at"):
        student = student_by_id.get(record.student_id)
        if not student:
            continue

        agg = score_agg_by_student.setdefault(
            record.student_id,
            {
                "total_score_sum": 0.0,
                "completed_count": 0,
                "failed_count": 0,
                "latest_updated_at": None,
                "record_count": 0,
            },
        )

        process_score = _safe_float(record.process_score, default=None)
        final_exam_score = _safe_float(record.final_exam_score, default=None)
        total_score = None
        if process_score is not None and final_exam_score is not None:
            total_score = round(process_score * 0.4 + final_exam_score * 0.6, 1)
            agg["total_score_sum"] += total_score
            agg["completed_count"] += 1
            if total_score < 4:
                agg["failed_count"] += 1

        agg["record_count"] += 1
        if agg["latest_updated_at"] is None or record.updated_at > agg["latest_updated_at"]:
            agg["latest_updated_at"] = record.updated_at

    def _build_alert_snapshot(section_ids, term_year="", term_semester=0):
        if not section_ids:
            return {}

        scoped_records_qs = (
            ScoreRecord.objects.select_related("section", "section__subject")
            .filter(section_id__in=section_ids)
            .order_by("-updated_at")
        )
        score_agg = {}
        for record in scoped_records_qs:
            student = student_by_id.get(record.student_id)
            if not student:
                continue
            agg = score_agg.setdefault(record.student_id, {"failed_count": 0, "record_count": 0})
            process_score = _safe_float(record.process_score, default=None)
            final_exam_score = _safe_float(record.final_exam_score, default=None)
            if process_score is not None and final_exam_score is not None:
                total_score = round(process_score * 0.4 + final_exam_score * 0.6, 1)
                if total_score < 4:
                    agg["failed_count"] += 1
            agg["record_count"] += 1

        snapshot = {}
        term_gpa_by_student = _build_term_gpa_by_student(section_ids)
        for student in students:
            if int(student.id or 0) not in students_with_completed_scores:
                continue

            agg = score_agg.get(student.id, {"failed_count": 0, "record_count": 0})
            effective_gpa, earned_credits, required_credits = student_metric_by_id.get(student.id, (0.0, 0, 0))
            failed_count = int(agg.get("failed_count", 0))
            stage = _resolve_student_stage(student, term_year=term_year, term_semester=term_semester)
            term_gpa = term_gpa_by_student.get(int(student.id or 0))
            gpa_for_alert = term_gpa if stage == "EARLY" else effective_gpa
            if stage == "EARLY" and term_gpa is None:
                continue

            reason_keys, _severity_for_reason = _classify_alert_by_stage(
                stage=stage,
                gpa_value=gpa_for_alert,
                failed_count=failed_count,
                earned_credits=earned_credits,
                required_credits=required_credits,
            )
            warning_info = normalize_warning_summary(
                cumulative_gpa=float(gpa_for_alert or 0.0),
                thresholds=warning_thresholds,
                failed_courses=failed_count,
                failed_credits=0,
                has_enough_data=(int(student.id or 0) in students_with_completed_scores),
            )
            warning_level = int(warning_info.get("warning_level") or 0)
            severity, _severity_label = _alert_level_from_warning_level(warning_level)
            if warning_level <= 0:
                continue

            snapshot[student.id] = {
                "reason_keys": reason_keys,
                "severity": severity,
                "warning_level": warning_level,
                "has_records": int(agg.get("record_count", 0)) > 0,
            }

        return snapshot

    def _build_term_gpa_by_student(section_ids):
        if not section_ids:
            return {}

        term_records_qs = (
            ScoreRecord.objects.select_related("section", "section__subject")
            .filter(section_id__in=section_ids)
            .order_by("student_id", "section__subject_id", "-updated_at", "-id")
        )

        latest_by_student_subject = {}
        for record in term_records_qs:
            student = student_by_id.get(record.student_id)
            if not student:
                continue

            process_score = _safe_float(record.process_score, default=None)
            final_exam_score = _safe_float(record.final_exam_score, default=None)
            if process_score is None or final_exam_score is None:
                continue

            subject_id = int(getattr(record.section, "subject_id", 0) or 0)
            if subject_id <= 0:
                continue

            key = (int(record.student_id), subject_id)
            if key in latest_by_student_subject:
                continue

            credits = int(getattr(record.section.subject, "credits", 0) or 0)
            if credits <= 0:
                continue

            total_score = round(process_score * 0.4 + final_exam_score * 0.6, 2)
            latest_by_student_subject[key] = {"total_score": total_score, "credits": credits}

        weighted_by_student = defaultdict(lambda: {"weighted": 0.0, "credits": 0})
        for (student_id, _subject_id), item in latest_by_student_subject.items():
            weighted_by_student[int(student_id)]["weighted"] += float(item["total_score"]) * int(item["credits"])
            weighted_by_student[int(student_id)]["credits"] += int(item["credits"])

        gpa_by_student = {}
        for student_id, agg in weighted_by_student.items():
            credits = int(agg.get("credits", 0))
            if credits <= 0:
                continue
            gpa_by_student[int(student_id)] = round(float(agg.get("weighted", 0.0)) / credits, 2)

        return gpa_by_student

    normalized_year = _normalize_academic_year(academic_year)
    normalized_semester = semester if semester in {1, 2, 3} else 0

    reason_catalog = _alert_reason_catalog()
    reason_label_map = {item["key"]: item["label"] for item in reason_catalog}
    reason_filter_catalog = _alert_reason_filter_catalog()
    reason_filter_label_map = {item["key"]: item["label"] for item in reason_filter_catalog}
    if reason and reason not in reason_filter_label_map:
        reason = ""
    current_term_gpa_by_student = _build_term_gpa_by_student(scoped_section_ids)
    failed_subject_count_by_student, _scored_student_ids = _build_failed_subject_count_by_student(student_ids)
    entries = []
    early_watch_entries = []

    for student in students:
        if int(student.id or 0) not in students_with_completed_scores:
            continue

        agg = score_agg_by_student.get(
            student.id,
            {
                "total_score_sum": 0.0,
                "completed_count": 0,
                "failed_count": 0,
                "latest_updated_at": student.updated_at,
                "record_count": 0,
            },
        )

        effective_gpa, earned_credits, required_credits = student_metric_by_id.get(student.id, (0.0, 0, 0))
        failed_count = int(failed_subject_count_by_student.get(int(student.id or 0), 0) or 0)
        stage = _resolve_student_stage(student, term_year=normalized_year, term_semester=normalized_semester)
        term_gpa = current_term_gpa_by_student.get(int(student.id or 0))
        gpa_for_alert = term_gpa if stage == "EARLY" else effective_gpa
        if stage == "EARLY" and term_gpa is None:
            continue

        if stage == "NO_EVAL" and failed_count > 0:
            latest_updated_at = agg.get("latest_updated_at") or student.updated_at
            early_watch_entries.append(
                {
                    "student_id": student.id,
                    "student_code": student.student_code,
                    "full_name": student.full_name,
                    "class_name": str(getattr(student, "class_name", "") or "").strip(),
                    "major": student.major,
                    "stage": stage,
                    "reason_key": "failed_some" if failed_count < 3 else "failed_many",
                    "reason_label": "Cần hỗ trợ học tập sớm",
                    "reason_detail": f"Đã có {failed_count} môn chưa đạt trong giai đoạn năm 1 HK1 (theo dõi sớm).",
                    "updated_at": latest_updated_at.isoformat() if latest_updated_at else None,
                }
            )

        warning_info = normalize_warning_summary(
            cumulative_gpa=float(gpa_for_alert or 0.0),
            thresholds=warning_thresholds,
            failed_courses=failed_count,
            failed_credits=0,
            has_enough_data=(int(student.id or 0) in students_with_completed_scores),
        )
        warning_level = int(warning_info.get("warning_level") or 0)
        severity, severity_label = _alert_level_from_warning_level(warning_level)
        if warning_level <= 0:
            continue

        reason_keys = []
        for reason_item in list(warning_info.get("warning_reasons") or []):
            key = str(reason_item.get("key") or "").strip().lower()
            if key == "gpa_low":
                reason_keys.append("gpa_low")
            elif key == "failed_courses":
                reason_keys.append("failed_some" if failed_count < 3 else "failed_many")
            elif key == "failed_credits":
                reason_keys.append("credit_backlog")
        if not reason_keys and warning_level > 0:
            reason_keys = ["gpa_low"]

        if level in {"watch", "danger", "risk"} and severity != level:
            continue
        if not _reason_filter_matches(reason, reason_keys):
            continue

        primary_reason = _alert_primary_reason(reason_keys)
        latest_updated_at = agg.get("latest_updated_at") or student.updated_at
        entries.append(
            {
                "student_id": student.id,
                "student_code": student.student_code,
                "full_name": student.full_name,
                "class_name": str(getattr(student, "class_name", "") or "").strip(),
                "major": student.major,
                "level": severity,
                "level_label": severity_label,
                "reason_key": primary_reason,
                "reason_label": reason_label_map.get(primary_reason, "Khác"),
                "reason_detail": _alert_reason_detail(
                    primary_reason,
                    gpa_for_alert,
                    failed_count,
                    earned_credits,
                    required_credits,
                ),
                "updated_at": latest_updated_at,
                "updated_at_iso": latest_updated_at.isoformat() if latest_updated_at else None,
                "warning_level": warning_level,
                "is_new_case": False,
                "is_improved": False,
            }
        )

    previous_year, previous_semester = ("", 0)
    if normalized_year and normalized_semester > 0:
        previous_year, previous_semester = _resolve_previous_term(normalized_year, normalized_semester)

    previous_sections_qs = all_sections_qs
    if previous_year:
        previous_sections_qs = previous_sections_qs.filter(academic_year=previous_year)
    if previous_semester > 0:
        previous_sections_qs = previous_sections_qs.filter(semester=previous_semester)
    if cohort:
        previous_sections_qs = previous_sections_qs.filter(cohort__iexact=cohort)
    previous_section_ids = list(previous_sections_qs.values_list("id", flat=True))

    previous_has_records = False
    previous_alert_snapshot = {}
    previous_term_gpa_by_student = {}
    if previous_section_ids:
        previous_has_records = ScoreRecord.objects.filter(section_id__in=previous_section_ids).exists()
        if previous_has_records:
            previous_alert_snapshot = _build_alert_snapshot(previous_section_ids, previous_year, previous_semester)
            previous_term_gpa_by_student = _build_term_gpa_by_student(previous_section_ids)

    for item in entries:
        if not previous_has_records:
            item["is_new_case"] = False
            item["is_improved"] = False
            continue

        prev_item = previous_alert_snapshot.get(item["student_id"])
        if not prev_item:
            item["is_new_case"] = True
        else:
            prev_severity = str(prev_item.get("severity") or "")
            prev_reason_keys = set(prev_item.get("reason_keys") or [])

            if level in {"watch", "danger", "risk"} and prev_severity != level:
                item["is_new_case"] = True
            elif not _reason_filter_matches(reason, prev_reason_keys):
                item["is_new_case"] = True
            else:
                item["is_new_case"] = False

        current_term_gpa = current_term_gpa_by_student.get(item["student_id"])
        previous_term_gpa = previous_term_gpa_by_student.get(item["student_id"])
        item["is_improved"] = bool(
            current_term_gpa is not None
            and previous_term_gpa is not None
            and current_term_gpa > previous_term_gpa
        )

    pre_previous_year, pre_previous_semester = ("", 0)
    if previous_year and previous_semester > 0:
        pre_previous_year, pre_previous_semester = _resolve_previous_term(previous_year, previous_semester)

    pre_previous_sections_qs = all_sections_qs
    if pre_previous_year:
        pre_previous_sections_qs = pre_previous_sections_qs.filter(academic_year=pre_previous_year)
    if pre_previous_semester > 0:
        pre_previous_sections_qs = pre_previous_sections_qs.filter(semester=pre_previous_semester)
    if cohort:
        pre_previous_sections_qs = pre_previous_sections_qs.filter(cohort__iexact=cohort)
    pre_previous_section_ids = list(pre_previous_sections_qs.values_list("id", flat=True))

    pre_previous_has_records = False
    pre_previous_alert_snapshot = {}
    if pre_previous_section_ids:
        pre_previous_has_records = ScoreRecord.objects.filter(section_id__in=pre_previous_section_ids).exists()
        if pre_previous_has_records:
            pre_previous_alert_snapshot = _build_alert_snapshot(
                pre_previous_section_ids,
                pre_previous_year,
                pre_previous_semester,
            )

    severity_order = {"danger": 0, "risk": 1, "watch": 2}
    entries.sort(
        key=lambda item: (
            severity_order.get(item["level"], 9),
            -(item["updated_at"].timestamp() if item["updated_at"] is not None else 0),
            item["student_code"],
        )
    )

    distribution_counter = defaultdict(
        lambda: {
            "normal": 0,
            "watch": 0,
            "risk": 0,
            "danger": 0,
            "total": 0,
        }
    )
    for student in students:
        student_id = int(getattr(student, "id", 0) or 0)
        if student_id <= 0 or student_id not in students_with_completed_scores:
            continue
        effective_gpa, _earned_credits, _required_credits = student_metric_by_id.get(student_id, (0.0, 0, 0))
        failed_courses = int(failed_subject_count_by_student.get(student_id, 0) or 0)
        warning_info = normalize_warning_summary(
            cumulative_gpa=float(effective_gpa or 0.0),
            thresholds=warning_thresholds,
            failed_courses=failed_courses,
            failed_credits=0,
            has_enough_data=(student_id in students_with_completed_scores),
        )
        warning_level = int(warning_info.get("warning_level") or 0)
        warning_bucket = warning_bucket_from_level(warning_level)
        class_name = str(getattr(student, "class_name", "") or "").strip() or "Chưa có lớp"
        distribution_counter[class_name][warning_bucket] += 1
        distribution_counter[class_name]["total"] += 1

    major_distribution = []
    for class_name, counter in sorted(
        distribution_counter.items(),
        key=lambda pair: (-int(pair[1].get("total", 0)), pair[0].lower()),
    ):
        total_value = int(counter.get("total", 0))
        if total_value <= 0:
            continue
        danger_value = int(counter.get("danger", 0))
        major_distribution.append(
            {
                "major": class_name,
                "normal": int(counter.get("normal", 0)),
                "watch": int(counter.get("watch", 0)),
                "risk": int(counter.get("risk", 0)),
                "danger": danger_value,
                "total": total_value,
                "danger_rate": round((danger_value * 100) / total_value, 1) if total_value > 0 else 0.0,
            }
        )
    major_distribution = major_distribution[:12]

    paginator = Paginator(entries, 10)
    page_obj = paginator.get_page(page_number)
    rows = []
    for item in page_obj.object_list:
        rows.append(
            {
                "student_id": item["student_id"],
                "student_code": item["student_code"],
                "full_name": item["full_name"],
                "major": item["major"],
                "level": item["level"],
                "level_label": item["level_label"],
                "reason_key": item["reason_key"],
                "reason_label": item["reason_label"],
                "reason_detail": item["reason_detail"],
                "updated_at": item["updated_at_iso"],
            }
        )

    improved_count = sum(1 for item in entries if item["is_improved"])
    improved_rate = round(improved_count * 100 / len(entries)) if entries else 0
    new_cases = sum(1 for item in entries if item["is_new_case"])
    total_alert_previous = 0
    if previous_has_records:
        for _student_id, prev_item in previous_alert_snapshot.items():
            prev_severity = str(prev_item.get("severity") or "")
            prev_reason_keys = set(prev_item.get("reason_keys") or [])
            if level in {"watch", "danger", "risk"} and prev_severity != level:
                continue
            if not _reason_filter_matches(reason, prev_reason_keys):
                continue
            total_alert_previous += 1

    total_alert_delta = int(len(entries)) - int(total_alert_previous)
    if total_alert_delta > 0:
        total_alert_trend_type = "increase"
        if int(total_alert_previous) > 0:
            total_alert_trend_text = f"+{round((total_alert_delta * 100) / total_alert_previous)}% so với kỳ trước"
        else:
            total_alert_trend_text = f"+{total_alert_delta} so với kỳ trước"
    elif total_alert_delta < 0:
        total_alert_trend_type = "decrease"
        total_alert_trend_text = f"-{abs(total_alert_delta)} so với kỳ trước"
    else:
        total_alert_trend_type = "same"
        total_alert_trend_text = "0 so với kỳ trước"

    previous_new_cases = 0
    if previous_has_records and pre_previous_has_records:
        for student_id, prev_item in previous_alert_snapshot.items():
            prev_severity = str(prev_item.get("severity") or "")
            prev_reason_keys = set(prev_item.get("reason_keys") or [])
            if level in {"watch", "danger", "risk"} and prev_severity != level:
                continue
            if not _reason_filter_matches(reason, prev_reason_keys):
                continue

            pre_prev_item = pre_previous_alert_snapshot.get(student_id)
            if not pre_prev_item:
                previous_new_cases += 1
                continue
            pre_prev_severity = str(pre_prev_item.get("severity") or "")
            pre_prev_reason_keys = set(pre_prev_item.get("reason_keys") or [])
            if level in {"watch", "danger", "risk"} and pre_prev_severity != level:
                previous_new_cases += 1
                continue
            if not _reason_filter_matches(reason, pre_prev_reason_keys):
                previous_new_cases += 1
                continue

    def _term_label(year_text, semester_value):
        normalized = _normalize_academic_year(year_text)
        sem = int(semester_value or 0)
        if not normalized or sem not in {1, 2, 3}:
            return ""
        return f"HK{sem} {normalized}"

    current_term_label = _term_label(normalized_year, normalized_semester)
    previous_term_label = _term_label(previous_year, previous_semester)

    trend_delta = int(new_cases) - int(previous_new_cases)
    if trend_delta > 0:
        trend_type = "increase"
        trend_value = trend_delta
        trend_text = f"+{trend_value} so với kỳ trước"
    elif trend_delta < 0:
        trend_type = "decrease"
        trend_value = abs(trend_delta)
        trend_text = f"-{trend_value} so với kỳ trước"
    else:
        trend_type = "same"
        trend_value = 0
        trend_text = "0 so với kỳ trước"

    comparison_text = ""
    if current_term_label and previous_term_label:
        comparison_text = f"So sánh {current_term_label} với {previous_term_label}"
    elif current_term_label:
        comparison_text = f"Kỳ hiện tại: {current_term_label}"
    elif previous_term_label:
        comparison_text = f"Kỳ trước: {previous_term_label}"
    else:
        comparison_text = "So sánh theo bộ lọc hiện tại và kỳ liền trước"

    all_cohorts = sorted(
        {
            str(value).strip().upper()
            for value in Student.objects.values_list("class_name", flat=True)
            if str(value or "").strip()
        },
        key=lambda x: x.lower(),
    )
    all_terms = sorted(
        {
            (str(section.academic_year).strip(), int(section.semester))
            for section in all_sections_qs
            if str(section.academic_year or "").strip() and int(section.semester or 0) > 0
        },
        key=lambda item: (item[0], item[1]),
        reverse=True,
    )
    term_options = [
        {
            "academic_year": year,
            "semester": sem,
            "label": f"Học kỳ {sem} - {year}",
        }
        for year, sem in all_terms
    ]

    return JsonResponse(
        {
            "filters": {
                "terms": term_options,
                "levels": [
                    {"key": "watch", "label": "Cần theo dõi"},
                    {"key": "risk", "label": "Nguy cơ"},
                    {"key": "danger", "label": "Nguy hiểm"},
                ],
                "reasons": reason_filter_catalog,
                "majors": all_cohorts,
                "selected": {
                    "academic_year": academic_year,
                    "semester": semester,
                    "level": level if level in {"watch", "danger", "risk"} else "",
                    "reason": reason if reason in reason_filter_label_map else "",
                    "major": cohort,
                },
            },
            "summary": {
                "total_alert_students": len(entries),
                "total_alert_previous_term": total_alert_previous,
                "total_alert_trend_type": total_alert_trend_type,
                "total_alert_trend_text": total_alert_trend_text,
                "new_cases_in_term": new_cases,
                "new_cases_previous_term": previous_new_cases,
                "new_cases_trend_type": trend_type,
                "new_cases_trend_value": trend_value,
                "new_cases_trend_text": trend_text,
                "new_cases_comparison_text": comparison_text,
                "current_term_label": current_term_label,
                "previous_term_label": previous_term_label,
                "early_watch_count": len(early_watch_entries),
                "improved_gpa_rate": improved_rate,
            },
            "early_watch": {
                "total_count": len(early_watch_entries),
                "rows": early_watch_entries[:10],
            },
            "distribution": major_distribution,
            "rows": rows,
            "pagination": {
                "page": page_obj.number if paginator.count else 1,
                "total_pages": paginator.num_pages if paginator.count else 1,
                "total_count": paginator.count,
                "start_index": page_obj.start_index() if paginator.count else 0,
                "end_index": page_obj.end_index() if paginator.count else 0,
                "has_previous": page_obj.has_previous(),
                "has_next": page_obj.has_next(),
            },
        },
        json_dumps_params={"ensure_ascii": False},
    )


# =========================================================
def score_management(request):
    return render(request, "adminpanel/score-management/score-management.html")


@login_required(login_url="webs:signin")
def score_grade_review_management(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden
    return render(
        request,
        "adminpanel/score-management/grade-review-management.html",
    )


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def score_grade_review_dashboard_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    status = str(request.GET.get("status", "")).strip().lower()
    if status not in {
        "",
        GradeReviewRequest.STATUS_PENDING,
        GradeReviewRequest.STATUS_APPROVED,
        GradeReviewRequest.STATUS_REJECTED,
    }:
        status = ""

    qs = GradeReviewRequest.objects.select_related(
        "student",
        "subject",
        "score_record",
        "score_record__section",
    )
    if status:
        qs = qs.filter(status=status)
    rows = []
    for item in qs.order_by("-created_at", "-id"):
        score_record = item.score_record
        rows.append(
            {
                "id": int(item.id),
                "student_code": str(getattr(item.student, "student_code", "") or "").strip(),
                "full_name": str(getattr(item.student, "full_name", "") or "").strip(),
                "subject_code": str(getattr(item.subject, "subject_code", "") or "").strip(),
                "subject_name": str(getattr(item.subject, "subject_name", "") or "").strip(),
                "class_code": str(getattr(getattr(score_record, "section", None), "class_code", "") or "").strip(),
                "class_code_short": _compact_section_class_code(
                    str(getattr(getattr(score_record, "section", None), "class_code", "") or "").strip(),
                    str(getattr(item.subject, "subject_code", "") or "").strip(),
                ),
                "reason": str(item.reason or "").strip(),
                "status": str(item.status or "").strip(),
                "status_label": {
                    GradeReviewRequest.STATUS_PENDING: "Ch? x? lý",
                    GradeReviewRequest.STATUS_APPROVED: "Ðã duy?t",
                    GradeReviewRequest.STATUS_REJECTED: "Từ chối",
                }.get(str(item.status or "").strip(), "--"),
                "process_score": (
                    float(score_record.process_score)
                    if score_record and score_record.process_score is not None
                    else None
                ),
                "final_exam_score": (
                    float(score_record.final_exam_score)
                    if score_record and score_record.final_exam_score is not None
                    else None
                ),
                "created_at": item.created_at.isoformat() if item.created_at else None,
                "can_action": str(item.status or "") == GradeReviewRequest.STATUS_PENDING,
            }
        )

    return JsonResponse(
        {
            "filters": {
                "statuses": [
                    {"key": GradeReviewRequest.STATUS_PENDING, "label": "Ch? x? lý"},
                    {"key": GradeReviewRequest.STATUS_APPROVED, "label": "Ðã duy?t"},
                    {"key": GradeReviewRequest.STATUS_REJECTED, "label": "Từ chối"},
                ],
                "selected": {"status": status},
            },
            "rows": rows,
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def score_grade_review_action_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "D? li?u g?i lên không h?p l?."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        review_id = int(payload.get("review_id", 0))
    except (TypeError, ValueError):
        review_id = 0
    action = str(payload.get("action", "")).strip().lower()
    if review_id <= 0:
        return JsonResponse(
            {"error": "Thi?u yêu c?u phúc kh?o."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if action not in {"approve", "reject"}:
        return JsonResponse(
            {"error": "Hành d?ng không h?p l?."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    review = (
        GradeReviewRequest.objects.select_related("student", "score_record")
        .filter(id=review_id)
        .first()
    )
    if not review:
        return JsonResponse(
            {"error": "Không tìm th?y yêu c?u phúc kh?o."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    if str(review.status or "") != GradeReviewRequest.STATUS_PENDING:
        return JsonResponse(
            {"error": "Yêu c?u này dã du?c x? lý."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if action == "approve":
        raw_process = payload.get("process_score", None)
        raw_final = payload.get("final_exam_score", None)
        process_score = _parse_score_value(raw_process)
        final_exam_score = _parse_score_value(raw_final)
        if str(raw_process if raw_process is not None else "").strip() and process_score is None:
            return JsonResponse(
                {"error": "Ði?m quá trình ph?i trong kho?ng 0 d?n 10."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        if str(raw_final if raw_final is not None else "").strip() and final_exam_score is None:
            return JsonResponse(
                {"error": "Ði?m thi k?t thúc ph?i trong kho?ng 0 d?n 10."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        score_record = review.score_record
        if score_record:
            if process_score is not None:
                score_record.process_score = process_score
            if final_exam_score is not None:
                score_record.final_exam_score = final_exam_score
            score_record.save(update_fields=["process_score", "final_exam_score", "updated_at"])
        review.status = GradeReviewRequest.STATUS_APPROVED
        review.save(update_fields=["status", "updated_at"])
        if review.student_id:
            student = Student.objects.filter(id=review.student_id).first()
            if student:
                _sync_student_score_metrics(student)
        return JsonResponse(
            {"message": "Ðã duy?t yêu c?u phúc kh?o."},
            json_dumps_params={"ensure_ascii": False},
        )

    review.status = GradeReviewRequest.STATUS_REJECTED
    review.save(update_fields=["status", "updated_at"])
    return JsonResponse(
        {"message": "Ðã t? ch?i yêu c?u phúc kh?o."},
        json_dumps_params={"ensure_ascii": False},
    )


# =========================================================
def _parse_score_value(raw_value):
    text = str(raw_value if raw_value is not None else "").strip()
    if text == "":
        return None
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    if value < 0 or value > 10:
        return None
    return value.quantize(Decimal("0.01"))


def _normalize_score_grading_type(raw_value):
    text = str(raw_value or "").strip().lower()
    if text in {"0/100", "0_100", "final_only"}:
        return "0_100"
    return "30_70"


def _score_total_by_grading_type(process_score, final_exam_score, grading_type="30_70"):
    normalized = _normalize_score_grading_type(grading_type)
    if normalized == "0_100":
        if final_exam_score is None:
            return None
        return round(float(final_exam_score), 1)
    if process_score is None or final_exam_score is None:
        return None
    return round(float(process_score) * 0.4 + float(final_exam_score) * 0.6, 1)


def _score_record_is_complete_for_publish(record, grading_type="30_70"):
    if not record:
        return False
    normalized = _normalize_score_grading_type(grading_type)
    if normalized == "0_100":
        return record.final_exam_score is not None
    return record.process_score is not None and record.final_exam_score is not None


def _score_status_label(process_score, final_exam_score, total_score, grading_type="30_70"):
    normalized = _normalize_score_grading_type(grading_type)
    if normalized == "0_100":
        if final_exam_score is None:
            return "dang_hoc", "Ðang h?c"
        if total_score is None:
            return "dang_hoc", "Ðang h?c"
        if total_score >= 4:
            return "da_dat", "Ðã d?t"
        return "con_no", "Ðã r?t"
    if process_score is None and final_exam_score is None:
        return "chua_hoc", "Chua h?c"
    if process_score is None or final_exam_score is None:
        return "dang_hoc", "Ðang h?c"
    if total_score >= 4:
        return "da_dat", "Ðã d?t"
    return "con_no", "Ðã r?t"


def _score_record_needs_publish(record, grading_type="30_70"):
    if not record:
        return False
    normalized = _normalize_score_grading_type(grading_type)
    if not _score_record_is_complete_for_publish(record, normalized):
        return False
    if normalized == "0_100":
        return record.published_final_exam_score != record.final_exam_score
    return (
        record.published_process_score != record.process_score
        or record.published_final_exam_score != record.final_exam_score
    )


def _score_publish_state_for_students(section, students_qs, grading_type="30_70"):
    if not section:
        return {
            "can_publish_scores": False,
            "publish_disabled_reason": "Vui lòng ch?n l?p h?c ph?n.",
            "total_students": 0,
            "valid_scored_students": 0,
            "pending_publish_students": 0,
        }
    if _is_open_course_past_term(section.academic_year, section.semester):
        return {
            "can_publish_scores": False,
            "publish_disabled_reason": "K? quá kh? dã k?t thúc. Ch? cho phép xem di?m.",
            "total_students": len(list(students_qs.values_list("id", flat=True))),
            "valid_scored_students": 0,
            "pending_publish_students": 0,
        }

    student_ids = list(students_qs.values_list("id", flat=True))
    total_students = len(student_ids)
    if total_students <= 0:
        return {
            "can_publish_scores": False,
            "publish_disabled_reason": "Không có sinh viên trong l?p h?c ph?n dã ch?n.",
            "total_students": 0,
            "valid_scored_students": 0,
            "pending_publish_students": 0,
        }

    records = list(
        ScoreRecord.objects.filter(section=section, student_id__in=student_ids).only(
            "student_id",
            "process_score",
            "final_exam_score",
            "published_process_score",
            "published_final_exam_score",
        )
    )
    valid_scored_students = 0
    pending_publish_students = 0
    for record in records:
        if not _score_record_is_complete_for_publish(record, grading_type):
            continue
        valid_scored_students += 1
        if _score_record_needs_publish(record, grading_type):
            pending_publish_students += 1

    if valid_scored_students <= 0:
        return {
            "can_publish_scores": True,
            "publish_disabled_reason": "",
            "total_students": total_students,
            "valid_scored_students": 0,
            "pending_publish_students": 0,
        }
    if pending_publish_students <= 0:
        return {
            "can_publish_scores": False,
            "publish_disabled_reason": "Không có di?m m?i c?n công b?.",
            "total_students": total_students,
            "valid_scored_students": valid_scored_students,
            "pending_publish_students": 0,
        }
    return {
        "can_publish_scores": True,
        "publish_disabled_reason": "",
        "total_students": total_students,
        "valid_scored_students": valid_scored_students,
        "pending_publish_students": pending_publish_students,
    }


def _score_rows_for_section(section, students_qs, grading_type="30_70"):
    student_ids = list(students_qs.values_list("id", flat=True))
    records = ScoreRecord.objects.filter(section=section, student_id__in=student_ids).select_related("student")
    record_by_student_id = {record.student_id: record for record in records}

    rows = []
    for student in students_qs:
        record = record_by_student_id.get(student.id)
        process_score = float(record.process_score) if record and record.process_score is not None else None
        final_exam_score = float(record.final_exam_score) if record and record.final_exam_score is not None else None

        computed_total = _score_total_by_grading_type(process_score, final_exam_score, grading_type)
        total_score = float(computed_total) if computed_total is not None else 0.0

        status_key, status_label = _score_status_label(process_score, final_exam_score, computed_total, grading_type)
        avatar_seed = "".join(
            [part[0] for part in str(student.full_name or "").strip().split()[:2]]
        ).upper() or str(student.student_code or "")[:2]

        rows.append(
            {
                "student_id": student.id,
                "student_code": student.student_code,
                "class_name": str(getattr(student, "class_name", "") or "").strip(),
                "full_name": student.full_name,
                "avatar_seed": avatar_seed,
                "process_score": process_score,
                "final_exam_score": final_exam_score,
                "total_score": total_score,
                "status": status_key,
                "status_label": status_label,
            }
        )
    return rows


def _score_registered_students_for_section(section):
    if not section:
        return Student.objects.none()

    registered_student_ids_qs = (
        SubjectRegistrationItem.objects.filter(
            section=section,
            status=SubjectRegistrationItem.STATUS_ACTIVE,
            registration__status__in=[
                SubjectRegistration.STATUS_PENDING,
                SubjectRegistration.STATUS_CONFIRMED,
            ],
            registration__academic_year=section.academic_year,
            registration__semester=section.semester,
        )
        .values_list("registration__student_id", flat=True)
        .distinct()
    )
    return Student.objects.filter(id__in=registered_student_ids_qs).order_by("student_code")


def _score_history_for_section(section, limit=10):
    if not section:
        return {
            "updated_records": 0,
            "last_updated_at": None,
            "recent_entries": [],
        }

    records_qs = (
        ScoreRecord.objects.filter(section=section)
        .select_related("student")
        .order_by("-updated_at", "student__student_code")
    )
    last_record = records_qs.first()
    recent_entries = []
    for record in records_qs[: max(int(limit), 1)]:
        recent_entries.append(
            {
                "student_id": record.student_id,
                "student_code": record.student.student_code,
                "full_name": record.student.full_name,
                "updated_at": record.updated_at.isoformat(),
            }
        )

    return {
        "updated_records": records_qs.count(),
        "last_updated_at": last_record.updated_at.isoformat() if last_record else None,
        "recent_entries": recent_entries,
    }


def _score_section_registration_is_closed_or_expired(section):
    if not section:
        return False
    academic_year = _normalize_academic_year(getattr(section, "academic_year", ""))
    semester = int(getattr(section, "semester", 0) or 0)
    cohort = str(getattr(section, "cohort", "") or "").strip().upper()
    if not academic_year or semester not in {1, 2, 3}:
        return False

    closed_by_time = _is_registration_window_closed_by_time(
        academic_year=academic_year,
        semester=semester,
        cohort=cohort,
    )
    limit_record = _resolve_open_course_registration_limit_record(
        academic_year=academic_year,
        semester=semester,
        cohort=cohort,
    )
    status_value = (
        str(
            getattr(
                limit_record,
                "registration_status",
                OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN,
            )
            or OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN
        )
        .strip()
        .lower()
    )
    closed_by_status = status_value == OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED
    return bool(closed_by_time or closed_by_status)


def _score_section_has_registered_students(section, major=""):
    if not section:
        return False
    rows = SubjectRegistrationItem.objects.filter(
        section=section,
        status=SubjectRegistrationItem.STATUS_ACTIVE,
        registration__status__in=[
            SubjectRegistration.STATUS_PENDING,
            SubjectRegistration.STATUS_CONFIRMED,
        ],
        registration__academic_year=section.academic_year,
        registration__semester=section.semester,
    ).values_list("registration__student__major", flat=True)
    if not major:
        return rows.exists()
    for student_major in rows:
        if _major_matches_filter(student_major, major):
            return True
    return False


def _score_section_has_valid_active_schedule_session(section):
    if not section:
        return False
    return OpenCourseSession.objects.filter(
        section=section,
        is_active=True,
    ).exclude(
        room__exact="",
    ).exclude(
        instructor_name__exact="",
    ).exists()


def _score_section_is_eligible(section, major=""):
    if not section:
        return False
    if not _score_section_has_registered_students(section, major=major):
        return False
    section_scope_cohort = str(getattr(section, "cohort", "") or "").strip().upper()
    if not section_scope_cohort:
        section_scope_cohort = str(getattr(section, "class_code", "") or "").strip().upper()
    # Nghi?p v? b?t bu?c: score-management ch? m? khi l?ch h?c c?a dúng l?p/khoá + nam h?c + h?c k? dã công b?.
    if not _is_schedule_scope_published(
        academic_year=getattr(section, "academic_year", ""),
        semester=getattr(section, "semester", 0),
        cohort=section_scope_cohort,
    ):
        return False
    if not _score_section_has_valid_active_schedule_session(section):
        return False
    return True


def _score_section_has_score_records(section, major=""):
    if not section:
        return False
    records_qs = ScoreRecord.objects.filter(section=section)
    if not major:
        return records_qs.exists()
    for student_major in records_qs.values_list("student__major", flat=True):
        if _major_matches_filter(student_major, major):
            return True
    return False


def _score_section_is_visible_for_dashboard(section, major=""):
    if not section:
        return False
    if _score_section_is_eligible(section, major=major):
        return True
    if _score_section_has_score_records(section, major=major):
        return True
    return False


def _score_section_eligibility_error_response():
    return JsonResponse(
        {
            "error": "Ch? có th? nh?p/công b? di?m sau khi l?ch h?c dã du?c công b? cho sinh viên."
        },
        status=400,
        json_dumps_params={"ensure_ascii": False},
    )


def _normalize_score_cohort_value(value):
    text = str(value or "").strip().upper()
    if not text:
        return ""
    match = re.fullmatch(r"(\d{2}TH)0*([1-9]\d*)", text)
    if match:
        return f"{match.group(1)}{int(match.group(2))}"
    return text


def _build_score_cohort_variants(value):
    normalized = _normalize_score_cohort_value(value)
    if not normalized:
        return []
    variants = [normalized]
    match = re.fullmatch(r"(\d{2}TH)([1-9]\d*)", normalized)
    if match:
        variants.append(f"{match.group(1)}{int(match.group(2)):02d}")
    seen = set()
    ordered = []
    for item in variants:
        key = str(item or "").strip().upper()
        if not key or key in seen:
            continue
        seen.add(key)
        ordered.append(key)
    return ordered


def _score_academic_year_options_for_cohort(cohort="", sections_scope=None):
    normalized_cohort = _normalize_score_cohort_value(cohort)
    cohort_variants = {str(item).strip().upper() for item in _build_score_cohort_variants(normalized_cohort)}

    def _safe_strict_year(raw_value):
        try:
            return _validate_strict_academic_year(raw_value)
        except ValidationError:
            return ""

    def _expand_years_from_raw(raw_value):
        strict_year = _safe_strict_year(raw_value)
        if strict_year:
            return [strict_year]
        return _expand_academic_year_span(raw_value)

    scope_sections = list(sections_scope or [])
    section_years = set()
    for item in scope_sections:
        for normalized_year in _expand_years_from_raw(getattr(item, "academic_year", "")):
            if normalized_year:
                section_years.add(normalized_year)

    def _collect_normalized_years(values):
        years = set()
        for raw_value in values:
            for normalized_year in _expand_years_from_raw(raw_value):
                if normalized_year:
                    years.add(normalized_year)
        return years

    if not normalized_cohort:
        return sorted(section_years, reverse=True)

    cohort_years = set()
    for item in scope_sections:
        section_cohort = str(getattr(item, "cohort", "") or "").strip().upper()
        section_class_code = str(getattr(item, "class_code", "") or "").strip().upper()
        if cohort_variants and section_cohort not in cohort_variants and section_class_code not in cohort_variants:
            continue
        for year_value in _expand_years_from_raw(getattr(item, "academic_year", "")):
            if year_value:
                cohort_years.add(year_value)

    variant_list = sorted(cohort_variants)
    if variant_list:
        cohort_years |= _collect_normalized_years(
            Student.objects.filter(class_name__in=variant_list).values_list("academic_year", flat=True)
        )
        cohort_years |= _collect_normalized_years(
            TrainingProgram.objects.filter(cohort__in=variant_list).values_list("academic_year", flat=True)
        )
        cohort_years |= _collect_normalized_years(
            OpenCourseRegistrationLimit.objects.filter(cohort__in=variant_list).values_list("academic_year", flat=True)
        )
        cohort_years |= _collect_normalized_years(
            MajorSelectionPeriod.objects.filter(class_name__in=variant_list).values_list("academic_year", flat=True)
        )

    if cohort_years:
        return sorted(cohort_years, reverse=True)
    return sorted(section_years, reverse=True)


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def score_dashboard_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    academic_year = str(request.GET.get("academic_year", "")).strip()
    semester_raw = str(request.GET.get("semester", "")).strip()
    major = _normalize_open_course_major_label(request.GET.get("major", ""))
    if _is_all_filter_value(major):
        major = ""
    cohort = str(request.GET.get("cohort", "")).strip().upper()
    cohort_variants = _build_score_cohort_variants(cohort)
    section_id_raw = str(request.GET.get("section_id", "")).strip()
    grading_type = _normalize_score_grading_type(request.GET.get("grading_type", "30_70"))

    semester = 0
    try:
        semester = int(semester_raw) if semester_raw else 0
    except (TypeError, ValueError):
        semester = 0
    has_explicit_academic_year_filter = bool(str(academic_year or "").strip())
    has_explicit_semester_filter = bool(semester_raw.isdigit() and semester > 0)

    base_sections_qs = (
        OpenCourseSection.objects.select_related("subject")
        .exclude(subject__subject_code__iexact="INF0283")
    )

    filter_scope_qs = base_sections_qs
    if cohort_variants:
        filter_scope_cohort_q = Q()
        for cohort_value in cohort_variants:
            filter_scope_cohort_q |= Q(cohort__iexact=cohort_value) | Q(class_code__iexact=cohort_value)
        filter_scope_qs = filter_scope_qs.filter(filter_scope_cohort_q)
    if academic_year:
        filter_scope_qs = filter_scope_qs.filter(academic_year=academic_year)
    if semester > 0:
        filter_scope_qs = filter_scope_qs.filter(semester=semester)

    options_scope_qs = base_sections_qs
    if cohort_variants:
        options_scope_cohort_q = Q()
        for cohort_value in cohort_variants:
            options_scope_cohort_q |= Q(cohort__iexact=cohort_value) | Q(class_code__iexact=cohort_value)
        options_scope_qs = options_scope_qs.filter(options_scope_cohort_q)

    scope_requires_publication = bool(cohort_variants and academic_year and semester in {1, 2, 3})
    scope_is_published = True
    if scope_requires_publication:
        scope_is_published = any(
            _is_schedule_scope_published(academic_year, semester, cohort=cohort_value)
            for cohort_value in cohort_variants
        )

    if scope_is_published:
        scoped_sections = list(filter_scope_qs.order_by("class_code"))
    else:
        # Chưa công bố lịch học: vẫn cho xem các lớp đã có điểm để tránh hiểu nhầm "không có dữ liệu",
        # nhưng các thao tác nhập/công bố tiếp tục bị khóa bởi logic section_editable/term_read_only hiện có.
        scoped_sections = [
            item
            for item in filter_scope_qs.order_by("class_code")
            if _score_section_has_score_records(item, major=major)
        ]
    # Giữ option filter (đặc biệt là "Năm học") độc lập với trạng thái publish của học kỳ:
    # học kỳ chỉ dùng để lọc dữ liệu bảng điểm, không làm mất các năm học theo lớp/khoá.
    options_scope_sections = list(options_scope_qs)
    sections = [
        item
        for item in scoped_sections
        if _score_section_is_visible_for_dashboard(item, major=major)
    ]
    if not sections and not has_explicit_academic_year_filter and not has_explicit_semester_filter:
        fallback_scope_qs = base_sections_qs
        if cohort_variants:
            fallback_cohort_q = Q()
            for cohort_value in cohort_variants:
                fallback_cohort_q |= Q(cohort__iexact=cohort_value) | Q(class_code__iexact=cohort_value)
            fallback_scope_qs = fallback_scope_qs.filter(fallback_cohort_q)
        fallback_sections = [
            item
            for item in fallback_scope_qs.order_by("-academic_year", "-semester", "class_code")
            if _score_section_is_visible_for_dashboard(item, major=major)
        ]
        if fallback_sections:
            sections = fallback_sections
            selected_fallback = fallback_sections[0]
            academic_year = str(getattr(selected_fallback, "academic_year", "") or "").strip()
            try:
                semester = int(getattr(selected_fallback, "semester", 0) or 0)
            except (TypeError, ValueError):
                semester = 0
    selected_section = None
    selected_section_id = 0
    try:
        selected_section_id = int(section_id_raw) if section_id_raw else 0
    except (TypeError, ValueError):
        selected_section_id = 0

    if selected_section_id > 0:
        selected_section = next((item for item in sections if item.id == selected_section_id), None)
    if not selected_section and sections:
        selected_section = sections[0]

    students_qs = _score_registered_students_for_section(selected_section)
    if selected_section:
        has_score_records = _score_section_has_score_records(selected_section, major=major)
        selected_term_key = _open_course_term_sort_key(
            _normalize_academic_year(getattr(selected_section, "academic_year", "")),
            int(getattr(selected_section, "semester", 0) or 0),
        )
        system_year, system_semester = _resolve_open_course_system_term()
        system_term_key = _open_course_term_sort_key(
            _normalize_academic_year(system_year),
            int(system_semester or 0),
        )
        is_future_term = bool(
            selected_term_key
            and system_term_key
            and selected_term_key > system_term_key
        )
        has_active_schedule_session = _score_section_has_valid_active_schedule_session(selected_section)
        if is_future_term and not has_active_schedule_session:
            students_qs = Student.objects.none()
        elif not has_score_records:
            if (not _score_section_is_eligible(selected_section, major=major)) or (
                not _score_section_registration_is_closed_or_expired(selected_section)
            ):
                students_qs = Student.objects.none()
    if cohort_variants:
        student_cohort_q = Q()
        for cohort_value in cohort_variants:
            student_cohort_q |= Q(class_name__iexact=cohort_value)
        students_qs = students_qs.filter(student_cohort_q)
    if major:
        matched_student_ids = [
            int(student_id)
            for student_id, student_major in students_qs.values_list("id", "major")
            if _major_matches_filter(student_major, major)
        ]
        students_qs = students_qs.filter(id__in=matched_student_ids)

    rows = _score_rows_for_section(selected_section, students_qs, grading_type=grading_type) if selected_section else []
    publish_state = _score_publish_state_for_students(selected_section, students_qs, grading_type=grading_type)
    history = _score_history_for_section(selected_section)
    section_editable = bool(selected_section and _score_section_is_eligible(selected_section, major=major))
    term_read_only = bool(
        selected_section
        and (
            _is_open_course_past_term(selected_section.academic_year, selected_section.semester)
            or not section_editable
        )
    )

    major_pool = {}

    # Uu tiên ngành dã công b? chính th?c theo dúng cohort + nam h?c + h?c k?.
    if cohort_variants and academic_year and semester > 0:
        period_cohort_q = Q()
        for cohort_value in cohort_variants:
            period_cohort_q |= Q(period__class_name__iexact=cohort_value)
        published_major_values = (
            MajorSelectionPublishedMajorSnapshot.objects.select_related("period")
            .filter(
                period__status=MajorSelectionPeriod.STATUS_PUBLISHED,
                period__academic_year=academic_year,
                period__semester=semester,
            )
            .filter(period_cohort_q)
            .exclude(published_major__exact="")
            .values_list("published_major", flat=True)
            .distinct()
        )
        for major_value in published_major_values:
            normalized_major = _normalize_open_course_major_label(major_value)
            if not normalized_major or _is_common_subject_major_label(normalized_major):
                continue
            major_pool[normalized_major.lower()] = normalized_major

    # Fallback chu?n theo h? so sinh viên c?a cohort hi?n t?i.
    if cohort_variants:
        student_cohort_q = Q()
        for cohort_value in cohort_variants:
            student_cohort_q |= Q(class_name__iexact=cohort_value)
        for item in Student.objects.filter(student_cohort_q).values_list("major", flat=True):
            normalized_major = _normalize_open_course_major_label(item)
            if not normalized_major or _is_common_subject_major_label(normalized_major):
                continue
            major_pool[normalized_major.lower()] = normalized_major

    # Ch? khi chua có d? li?u ngành chu?n theo cohort m?i fallback t? section.
    has_authoritative_cohort_majors = bool(cohort and major_pool)
    if not has_authoritative_cohort_majors:
        for item in sections:
            normalized_major = _normalize_open_course_major_label(getattr(item.subject, "major", ""))
            if not normalized_major or _is_common_subject_major_label(normalized_major):
                continue
            major_pool[normalized_major.lower()] = normalized_major
    majors = sorted(major_pool.values(), key=lambda x: x.lower())
    academic_years = _score_academic_year_options_for_cohort(
        cohort=cohort,
        sections_scope=options_scope_sections,
    )
    if academic_year and academic_year not in academic_years:
        academic_years = sorted({*academic_years, academic_year}, reverse=True)
    # Danh sách l?p/khoá không du?c ph? thu?c vào h?c k? dang ch?n.
    # N?u HK m?i chua có d? li?u v?n ph?i gi? cohort hi?n t?i, không reset v? "T?t c?".
    cohort_options_scope_sections = list(base_sections_qs)

    cohorts = sorted(
        {
            str(value).strip().upper()
            for value in (
                [getattr(item, "cohort", "") for item in cohort_options_scope_sections]
                + list(Student.objects.values_list("class_name", flat=True))
                + list(MajorSelectionPeriod.objects.values_list("class_name", flat=True))
            )
            if str(value or "").strip()
        }
    )
    if cohort and cohort not in cohorts:
        cohorts.append(cohort)
        cohorts = sorted({str(value).strip().upper() for value in cohorts if str(value or "").strip()})
    semesters = [1, 2, 3]
    section_options = [
        {
            "id": item.id,
            "class_code": item.class_code,
            "subject_code": item.subject.subject_code,
            "subject_name": item.subject.subject_name,
            "major": item.subject.major,
        }
        for item in sections
    ]

    return JsonResponse(
        {
            "filters": {
                "cohorts": cohorts,
                "academic_years": academic_years,
                "semesters": semesters,
                "majors": majors,
                "sections": section_options,
                "selected": {
                    "cohort": cohort,
                    "academic_year": academic_year,
                    "semester": semester,
                    "major": major,
                    "section_id": selected_section.id if selected_section else 0,
                },
            },
            "section": {
                "id": selected_section.id if selected_section else 0,
                "class_code": selected_section.class_code if selected_section else "",
                "subject_code": selected_section.subject.subject_code if selected_section else "",
                "subject_name": selected_section.subject.subject_name if selected_section else "",
            },
            "rows": rows,
            "meta": {
                "total_students": len(rows),
                "grading_type": grading_type,
                "history": history,
                "term_read_only": term_read_only,
                "term_read_only_reason": (
                    "K? quá kh? dã k?t thúc. Ch? cho phép xem di?m."
                    if selected_section and _is_open_course_past_term(selected_section.academic_year, selected_section.semester)
                    else (
                        "L?ch h?c c?a l?p/khoá này chua d? di?u ki?n công b?, ch? cho phép xem di?m."
                        if term_read_only
                        else ""
                    )
                ),
                "can_publish_scores": bool(publish_state.get("can_publish_scores")),
                "publish_disabled_reason": str(publish_state.get("publish_disabled_reason") or ""),
                "valid_scored_students": int(publish_state.get("valid_scored_students") or 0),
                "pending_publish_students": int(publish_state.get("pending_publish_students") or 0),
            },
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def score_records_bulk_save_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "D? li?u g?i lên không h?p l?."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        section_id = int(payload.get("section_id", 0))
    except (TypeError, ValueError):
        section_id = 0
    if section_id <= 0:
        return JsonResponse(
            {"error": "Vui lòng ch?n l?p h?c ph?n."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        section = OpenCourseSection.objects.select_related("subject").get(id=section_id)
    except OpenCourseSection.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy lớp học phần."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    major = _normalize_open_course_major_label(payload.get("major", ""))
    if _is_all_filter_value(major):
        major = ""
    if not _score_section_is_eligible(section, major=major):
        return _score_section_eligibility_error_response()
    if _is_open_course_past_term(section.academic_year, section.semester):
        return JsonResponse(
            {
                "success": False,
                "message": "K? quá kh? dã k?t thúc. Ch? cho phép xem di?m.",
                "can_publish_scores": False,
                "publish_disabled_reason": "K? quá kh? dã k?t thúc. Ch? cho phép xem di?m.",
            },
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    score_items = payload.get("scores", [])
    grading_type = _normalize_score_grading_type(payload.get("grading_type", "30_70"))
    if not isinstance(score_items, list):
        return JsonResponse(
            {"error": "Danh sách di?m không h?p l?."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    students_qs = _score_registered_students_for_section(section)
    if major:
        normalized_major = _normalize_open_course_major_label(major)
        major_variants = {
            str(value).strip()
            for value in {
                major,
                normalized_major,
                str(normalized_major).replace("&", "và"),
                str(normalized_major).replace("và", "&"),
            }
            if str(value).strip()
        }
        student_major_q = Q()
        for major_value in major_variants:
            student_major_q |= Q(major__iexact=major_value)
        if student_major_q:
            students_qs = students_qs.filter(student_major_q)

    student_by_id = {item.id: item for item in students_qs}
    if not student_by_id:
        return JsonResponse(
            {
                "success": False,
                "message": "Không có sinh viên trong l?p h?c ph?n dã ch?n.",
                "can_publish_scores": False,
            },
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    changed_student_ids = set()
    for item in score_items:
        if not isinstance(item, dict):
            continue
        try:
            student_id = int(item.get("student_id", 0))
        except (TypeError, ValueError):
            student_id = 0
        if student_id <= 0 or student_id not in student_by_id:
            return JsonResponse(
                {"error": "Có sinh viên không thu?c l?p h?c ph?n dã ch?n."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        raw_process = item.get("process_score", None)
        raw_exam = item.get("final_exam_score", None)
        process_score = _parse_score_value(raw_process)
        final_exam_score = _parse_score_value(raw_exam)

        if str(raw_process if raw_process is not None else "").strip() and process_score is None:
            return JsonResponse(
                {"error": "Ði?m quá trình ph?i trong kho?ng 0 d?n 10."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        if str(raw_exam if raw_exam is not None else "").strip() and final_exam_score is None:
            return JsonResponse(
                {"error": "Ði?m thi k?t thúc ph?i trong kho?ng 0 d?n 10."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        if grading_type == "30_70":
            if process_score is None or final_exam_score is None:
                return JsonResponse(
                    {"error": "Cách tính 30/70 yêu c?u d? di?m quá trình và di?m thi k?t thúc."},
                    status=400,
                    json_dumps_params={"ensure_ascii": False},
                )
        else:
            if final_exam_score is None:
                return JsonResponse(
                    {"error": "Cách tính 0/100 yêu c?u di?m thi k?t thúc."},
                    status=400,
                    json_dumps_params={"ensure_ascii": False},
                )

        ScoreRecord.objects.update_or_create(
            section=section,
            student_id=student_id,
            defaults={
                "process_score": process_score,
                "final_exam_score": final_exam_score,
            },
        )
        changed_student_ids.add(student_id)

    for student_id in changed_student_ids:
        student = student_by_id.get(student_id)
        if student:
            _sync_student_score_metrics(student)

    student_ids = list(student_by_id.keys())
    records_to_publish = [
        record
        for record in ScoreRecord.objects.filter(section=section, student_id__in=student_ids)
        if _score_record_needs_publish(record, grading_type)
    ]
    if not records_to_publish:
        publish_state = _score_publish_state_for_students(section, students_qs, grading_type=grading_type)
        rows = _score_rows_for_section(section, students_qs, grading_type=grading_type)
        history = _score_history_for_section(section)
        return JsonResponse(
            {
                "success": False,
                "message": "Không có di?m m?i c?n công b?.",
                "rows": rows,
                "section_id": section.id,
                "history": history,
                "can_publish_scores": bool(publish_state.get("can_publish_scores")),
                "publish_disabled_reason": str(publish_state.get("publish_disabled_reason") or ""),
                "valid_scored_students": int(publish_state.get("valid_scored_students") or 0),
                "pending_publish_students": int(publish_state.get("pending_publish_students") or 0),
            },
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    publish_time = timezone.now()
    for record in records_to_publish:
        record.published_process_score = record.process_score
        record.published_final_exam_score = record.final_exam_score
        record.published_at = publish_time
    if records_to_publish:
        ScoreRecord.objects.bulk_update(
            records_to_publish,
            ["published_process_score", "published_final_exam_score", "published_at"],
        )

    rows = _score_rows_for_section(section, students_qs, grading_type=grading_type)
    publish_state = _score_publish_state_for_students(section, students_qs, grading_type=grading_type)
    history = _score_history_for_section(section)
    return JsonResponse(
        {
            "success": True,
            "message": "Công b? di?m thành công.",
            "rows": rows,
            "section_id": section.id,
            "history": history,
            "can_publish_scores": bool(publish_state.get("can_publish_scores")),
            "publish_disabled_reason": str(publish_state.get("publish_disabled_reason") or ""),
            "valid_scored_students": int(publish_state.get("valid_scored_students") or 0),
            "pending_publish_students": int(publish_state.get("pending_publish_students") or 0),
        },
        json_dumps_params={"ensure_ascii": False},
    )

def _read_score_import_dataframe(upload):
    filename = str(getattr(upload, "name", "") or "").lower()
    if not filename.endswith((".xlsx", ".xls", ".csv")):
        raise ValueError("Ð?nh d?ng file không h?p l?. Ch? h? tr? .xlsx, .xls ho?c .csv.")

    try:
        import pandas as pd
    except ImportError as error:
        raise RuntimeError("Thi?u thu vi?n pandas/openpyxl d? d?c file nh?p di?m.") from error

    try:
        if filename.endswith(".csv"):
            return pd.read_csv(upload)
        return pd.read_excel(upload)
    except Exception as error:
        raise ValueError("Không d?c du?c file. Vui lòng ki?m tra n?i dung và d?nh d?ng.") from error


def _score_pick_import_columns(df):
    normalized_columns = {_normalize_excel_column_name(col): col for col in df.columns}

    def pick_column(*aliases):
        for alias in aliases:
            key = _normalize_excel_column_name(alias)
            if key in normalized_columns:
                return normalized_columns[key]
        return None

    col_student_code = pick_column(
        "student_code",
        "mssv",
        "ma_sv",
        "ma_sinh_vien",
        "mã_sinh_viên",
    )
    col_process_score = pick_column(
        "process_score",
        "diem_qua_trinh",
        "di?m_quá_trình",
        "diem_qt",
        "di?m_qt",
        "qt",
    )
    col_final_exam_score = pick_column(
        "final_exam_score",
        "diem_thi_ket_thuc",
        "di?m_thi_k?t_thúc",
        "diem_thi",
        "di?m_thi",
        "ck",
    )

    return {
        "student_code": col_student_code,
        "process_score": col_process_score,
        "final_exam_score": col_final_exam_score,
    }


def _score_filter_students_by_major(students_qs, major_value):
    major = _normalize_open_course_major_label(major_value)
    if _is_all_filter_value(major):
        major = ""
    if not major:
        return students_qs

    matched_ids = [
        int(student_id)
        for student_id, student_major in students_qs.values_list("id", "major")
        if _major_matches_filter(student_major, major)
    ]
    return students_qs.filter(id__in=matched_ids)


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def score_import_template_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        section_id = int(request.GET.get("section_id", 0))
    except (TypeError, ValueError):
        section_id = 0

    major = request.GET.get("major", "")

    header = ["student_code", "full_name", "process_score", "final_exam_score"]
    rows = []
    if section_id > 0:
        section = OpenCourseSection.objects.filter(id=section_id).first()
        if section:
            if not _score_section_is_eligible(section, major=major):
                return _score_section_eligibility_error_response()
            students_qs = _score_filter_students_by_major(
                _score_registered_students_for_section(section),
                major,
            )
            student_ids = list(students_qs.values_list("id", flat=True))
            score_by_student_id = {
                int(record.student_id): record
                for record in ScoreRecord.objects.filter(section=section, student_id__in=student_ids)
            }
            rows = [
                [
                    str(student.student_code or "").strip(),
                    str(student.full_name or "").strip(),
                    (
                        f"{float(score_by_student_id[int(student.id)].process_score):.1f}"
                        if score_by_student_id.get(int(student.id))
                        and score_by_student_id[int(student.id)].process_score is not None
                        else ""
                    ),
                    (
                        f"{float(score_by_student_id[int(student.id)].final_exam_score):.1f}"
                        if score_by_student_id.get(int(student.id))
                        and score_by_student_id[int(student.id)].final_exam_score is not None
                        else ""
                    ),
                ]
                for student in students_qs
            ]

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(header)
    for row in rows:
        writer.writerow(row)

    csv_content = output.getvalue()
    response = HttpResponse("\ufeff" + csv_content, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="mau_nhap_diem.csv"'
    return response


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def score_import_excel_preview_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        section_id = int(request.POST.get("section_id", 0))
    except (TypeError, ValueError):
        section_id = 0
    if section_id <= 0:
        return JsonResponse(
            {"error": "Vui lòng ch?n l?p h?c ph?n tru?c khi nh?p Excel."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        section = OpenCourseSection.objects.get(id=section_id)
    except OpenCourseSection.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm th?y l?p h?c ph?n dã ch?n."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    if not _score_section_is_eligible(section, major=major):
        return _score_section_eligibility_error_response()
    if _is_open_course_past_term(section.academic_year, section.semester):
        return JsonResponse(
            {"error": "K? quá kh? dã k?t thúc. Ch? cho phép xem di?m."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    major = request.POST.get("major", "")
    upload = request.FILES.get("file")
    if not upload:
        return JsonResponse(
            {"error": "Vui lòng ch?n file Excel d? nh?p di?m."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        df = _read_score_import_dataframe(upload)
    except RuntimeError as error:
        return JsonResponse({"error": str(error)}, status=500, json_dumps_params={"ensure_ascii": False})
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400, json_dumps_params={"ensure_ascii": False})

    if df.empty:
        return JsonResponse(
            {"error": "File nh?p di?m không có d? li?u."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    columns = _score_pick_import_columns(df)
    if not columns["student_code"]:
        return JsonResponse(
            {"error": "Thi?u c?t b?t bu?c: student_code / mssv."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if not columns["process_score"] and not columns["final_exam_score"]:
        return JsonResponse(
            {"error": "C?n có ít nh?t m?t c?t di?m: process_score ho?c final_exam_score."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    students_qs = _score_filter_students_by_major(
        _score_registered_students_for_section(section),
        major,
    )
    student_by_code = {str(item.student_code or "").strip().upper(): item for item in students_qs}
    student_by_name_key = {}
    duplicate_name_keys = set()
    for item in students_qs:
        name_key = _normalize_student_lookup_key(item.full_name)
        if not name_key:
            continue
        if name_key in student_by_name_key:
            duplicate_name_keys.add(name_key)
        else:
            student_by_name_key[name_key] = item

    errors = []
    parsed_rows = []
    seen_codes = set()

    for index, raw_row in df.iterrows():
        excel_row = index + 2
        student_code = _normalize_import_student_code(raw_row.get(columns["student_code"], ""))
        if not student_code:
            errors.append(f"Dòng {excel_row}: thi?u MSSV/H? tên sinh viên.")
            continue

        if student_code in seen_codes:
            errors.append(f"Dòng {excel_row}: giá tr? '{student_code}' b? trùng trong file.")
            continue
        seen_codes.add(student_code)

        student = student_by_code.get(student_code)
        if not student:
            name_key = _normalize_student_lookup_key(student_code)
            if name_key and name_key not in duplicate_name_keys:
                student = student_by_name_key.get(name_key)
        if not student:
            errors.append(f"Dòng {excel_row}: '{student_code}' không thu?c l?p h?c ph?n dang ch?n.")
            continue

        raw_process = raw_row.get(columns["process_score"]) if columns["process_score"] else None
        raw_final = raw_row.get(columns["final_exam_score"]) if columns["final_exam_score"] else None

        raw_process_text = str(raw_process if raw_process is not None else "").strip()
        raw_final_text = str(raw_final if raw_final is not None else "").strip()

        process_score = _parse_score_value(raw_process)
        final_exam_score = _parse_score_value(raw_final)

        if raw_process_text and raw_process_text.lower() != "nan" and process_score is None:
            errors.append(f"Dòng {excel_row}: di?m quá trình ph?i trong kho?ng 0 d?n 10.")
            continue
        if raw_final_text and raw_final_text.lower() != "nan" and final_exam_score is None:
            errors.append(f"Dòng {excel_row}: di?m thi k?t thúc ph?i trong kho?ng 0 d?n 10.")
            continue

        if process_score is None and final_exam_score is None:
            errors.append(f"Dòng {excel_row}: chua có di?m d? nh?p.")
            continue

        parsed_rows.append(
            {
                "student_id": student.id,
                "student_code": student.student_code,
                "process_score": float(process_score) if process_score is not None else "",
                "final_exam_score": float(final_exam_score) if final_exam_score is not None else "",
            }
        )

    if errors:
        return JsonResponse(
            {
                "error": "File nh?p di?m có l?i. Vui lòng s?a file và th? l?i.",
                "errors": errors[:50],
                "valid_rows": len(parsed_rows),
            },
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    return JsonResponse(
        {
            "section_id": section.id,
            "rows": parsed_rows,
            "total_rows": len(parsed_rows),
            "has_process_score_column": bool(columns["process_score"]),
            "has_final_exam_score_column": bool(columns["final_exam_score"]),
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def score_import_excel_apply_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "D? li?u xác nh?n nh?p không h?p l?."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        section_id = int(payload.get("section_id", 0))
    except (TypeError, ValueError):
        section_id = 0
    if section_id <= 0:
        return JsonResponse(
            {"error": "Vui lòng ch?n l?p h?c ph?n."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        section = OpenCourseSection.objects.get(id=section_id)
    except OpenCourseSection.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy lớp học phần."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )
    major = payload.get("major", "")
    if not _score_section_is_eligible(section, major=major):
        return _score_section_eligibility_error_response()

    rows = payload.get("rows", [])
    has_process_score_column = bool(payload.get("has_process_score_column", True))
    has_final_exam_score_column = bool(payload.get("has_final_exam_score_column", True))
    if not isinstance(rows, list) or not rows:
        return JsonResponse(
            {"error": "Không có d? li?u di?m d? công b? nh?p."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    students_qs = _score_filter_students_by_major(
        _score_registered_students_for_section(section),
        major,
    )
    student_by_id = {int(item.id): item for item in students_qs}

    changed_student_ids = set()
    for row in rows:
        if not isinstance(row, dict):
            continue

        try:
            student_id = int(row.get("student_id", 0))
        except (TypeError, ValueError):
            student_id = 0
        if student_id <= 0 or student_id not in student_by_id:
            return JsonResponse(
                {"error": "Có sinh viên trong file không thu?c l?p h?c ph?n dã ch?n."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        process_score = _parse_score_value(row.get("process_score", "")) if has_process_score_column else None
        final_exam_score = _parse_score_value(row.get("final_exam_score", "")) if has_final_exam_score_column else None

        record, _created = ScoreRecord.objects.get_or_create(
            section=section,
            student_id=student_id,
        )
        if has_process_score_column:
            record.process_score = process_score
        if has_final_exam_score_column:
            record.final_exam_score = final_exam_score
        record.save(update_fields=["process_score", "final_exam_score", "updated_at"])
        changed_student_ids.add(student_id)

    for student_id in changed_student_ids:
        student = student_by_id.get(student_id)
        if student:
            _sync_student_score_metrics(student)

    refreshed_rows = _score_rows_for_section(section, students_qs)
    publish_state = _score_publish_state_for_students(section, students_qs)
    history = _score_history_for_section(section)
    return JsonResponse(
        {
            "rows": refreshed_rows,
            "history": history,
            "updated_count": len(changed_student_ids),
            "can_publish_scores": bool(publish_state.get("can_publish_scores")),
            "publish_disabled_reason": str(publish_state.get("publish_disabled_reason") or ""),
            "valid_scored_students": int(publish_state.get("valid_scored_students") or 0),
            "pending_publish_students": int(publish_state.get("pending_publish_students") or 0),
        },
        json_dumps_params={"ensure_ascii": False},
    )

# =========================================================
def _open_course_section_to_dict(section):
    return {
        "id": section.id,
        "subject_id": section.subject_id,
        "subject_code": section.subject.subject_code,
        "subject_name": section.subject.subject_name,
        "credits": section.subject.credits,
        "major": section.subject.major,
        "academic_year": section.academic_year,
        "semester": section.semester,
        "cohort": str(getattr(section, "cohort", "") or "").strip(),
        "class_code": section.class_code,
        "instructor_name": section.instructor_name,
        "capacity": section.capacity,
        "enrolled_count": section.enrolled_count,
        "room": section.room,
        "schedule_text": section.schedule_text,
        "status": section.status,
    }


def _generate_next_open_course_class_code(subject, academic_year, semester, occupied_codes=None):
    prefix = f"{academic_year.replace('-', '')}.{subject.subject_code}."
    existing_codes = set(
        OpenCourseSection.objects.filter(subject=subject, academic_year=academic_year).values_list(
            "class_code",
            flat=True,
        )
    )
    occupied = set(occupied_codes or set())

    max_suffix = 0
    for code in existing_codes:
        code_text = str(code or "").strip()
        if not code_text.startswith(prefix):
            continue
        suffix_text = code_text[len(prefix) :]
        if suffix_text.isdigit():
            max_suffix = max(max_suffix, int(suffix_text))

    next_index = max_suffix + 1
    while True:
        candidate = f"{prefix}{next_index:02d}"
        if candidate not in existing_codes and candidate not in occupied:
            return candidate
        next_index += 1


def _create_open_course_sections_for_subject(
    subject,
    academic_year="",
    semester=0,
    cohort="",
    group_count=1,
    capacity=40,
    instructor_name="",
    room="",
    schedule_text="",
    status=OpenCourseSection.STATUS_OPEN,
    group_details=None,
):
    normalized_cohort = str(cohort or "").strip().upper()
    try:
        normalized_group_count = int(group_count)
    except (TypeError, ValueError):
        normalized_group_count = 1
    normalized_group_count = max(1, min(normalized_group_count, 20))

    details = group_details if isinstance(group_details, list) else []
    if details:
        normalized_group_count = max(1, min(len(details), 20))

    try:
        default_capacity = int(capacity)
    except (TypeError, ValueError):
        default_capacity = 40
    default_capacity = max(1, default_capacity)

    normalized_status = str(status or "").strip()
    if normalized_status not in dict(OpenCourseSection.STATUS_CHOICES):
        normalized_status = OpenCourseSection.STATUS_OPEN

    created_sections = []
    occupied_codes = set()
    for index in range(normalized_group_count):
        detail = details[index] if index < len(details) and isinstance(details[index], dict) else {}
        class_code = _generate_next_open_course_class_code(
            subject,
            academic_year,
            semester,
            occupied_codes=occupied_codes,
        )

        try:
            section_capacity = int(detail.get("capacity", default_capacity))
        except (TypeError, ValueError, AttributeError):
            section_capacity = default_capacity
        section_capacity = max(1, section_capacity)
        section_room = str(detail.get("room", room) if isinstance(detail, dict) else room).strip()
        section_schedule_text = str(
            detail.get("schedule_text", schedule_text) if isinstance(detail, dict) else schedule_text
        ).strip()

        retry_count = 0
        while True:
            try:
                section = OpenCourseSection.objects.create(
                    subject=subject,
                    academic_year=academic_year,
                    semester=semester,
                    cohort=normalized_cohort,
                    class_code=class_code,
                    instructor_name=str(instructor_name or "").strip(),
                    capacity=section_capacity,
                    room=section_room,
                    schedule_text=section_schedule_text,
                    status=normalized_status,
                )
                break
            except IntegrityError:
                retry_count += 1
                if retry_count >= 5:
                    raise ValidationError("KhÃ´ng thï¿½f táº¡o mÃ£ lï¿½>p há»c pháº§n mï¿½>i. Vui lÃ²ng thá»­ láº¡i.")
                occupied_codes.add(class_code)
                class_code = _generate_next_open_course_class_code(
                    subject,
                    academic_year,
                    semester,
                    occupied_codes=occupied_codes,
                )
        occupied_codes.add(class_code)
        created_sections.append(section)

    return created_sections


def _registration_transaction_code():
    now = timezone.localtime()
    return f"REG-{now:%Y%m%d}-{now:%H%M%S%f}"[-40:]


def _resolve_current_tuition_per_credit():
    setting = _get_or_create_general_setting()
    try:
        tuition_per_credit = int(getattr(setting, "tuition_per_credit", 0) or 0)
    except (TypeError, ValueError):
        tuition_per_credit = 0
    return tuition_per_credit if tuition_per_credit > 0 else 650000


def _get_or_create_confirmed_registration(student, academic_year, semester, tuition_per_credit):
    registration = (
        SubjectRegistration.objects.filter(
            student=student,
            academic_year=academic_year,
            semester=semester,
            status=SubjectRegistration.STATUS_CONFIRMED,
        )
        .order_by("-confirmed_at", "-id")
        .first()
    )
    if registration:
        if int(registration.tuition_per_credit or 0) != int(tuition_per_credit or 0):
            registration.tuition_per_credit = int(tuition_per_credit or 0)
            registration.save(update_fields=["tuition_per_credit", "updated_at"])
        return registration

    return SubjectRegistration.objects.create(
        student=student,
        transaction_code=_registration_transaction_code(),
        academic_year=academic_year,
        semester=semester,
        status=SubjectRegistration.STATUS_CONFIRMED,
        tuition_per_credit=int(tuition_per_credit or 0),
        confirmed_at=timezone.now(),
    )


def _assign_section_round_robin(sections, capacity_left_by_section_id, cursor_index):
    if not sections:
        return None, cursor_index

    section_count = len(sections)
    for offset in range(section_count):
        candidate_index = (cursor_index + offset) % section_count
        candidate = sections[candidate_index]
        candidate_id = int(candidate.id or 0)
        if candidate_id <= 0:
            continue
        if int(capacity_left_by_section_id.get(candidate_id) or 0) > 0:
            return candidate, (candidate_index + 1) % section_count
    return None, cursor_index


def _build_open_course_filter_options(cohort="", major="", lock_to_system_term=False):
    normalized_cohort = str(cohort or "").strip().upper()
    normalized_major = str(major or "").strip()
    excluded_open_course_cohorts = {"23TH01", "24TH01", "28TH01", "K26", "K27"}
    try:
        catalog_years = {
            _normalize_academic_year(value)
            for value in AcademicYearCatalog.objects.values_list("academic_year", flat=True)
            if _normalize_academic_year(value)
        }
    except (ProgrammingError, OperationalError):
        catalog_years = set()
    section_years = {
        _normalize_academic_year(value)
        for value in OpenCourseSection.objects.exclude(class_code__startswith="CTDT").values_list("academic_year", flat=True)
        if _normalize_academic_year(value)
    }

    semesters = [1, 2, 3]

    published_programs = list(
        TrainingProgram.objects.filter(is_published=True).order_by("cohort", "major", "-academic_year", "id")
    )
    cohorts = sorted(
        {
            str(value).strip()
            for value in TrainingProgram.objects.filter(is_published=True).values_list("cohort", flat=True)
            if str(value or "").strip()
            and str(value).strip().upper() not in excluded_open_course_cohorts
        },
        key=lambda value: value.lower(),
    )

    cohort_years = set()
    for item in published_programs:
        if normalized_cohort and str(item.cohort or "").strip().upper() != normalized_cohort:
            continue
        expanded_years = _expand_academic_year_span(str(item.academic_year or "").strip())
        if expanded_years:
            cohort_years.update(expanded_years)
        else:
            normalized_program_year = _normalize_academic_year(str(item.academic_year or "").strip())
            if normalized_program_year:
                cohort_years.add(normalized_program_year)
    cohort_years = sorted(cohort_years, reverse=True)
    if normalized_cohort and cohort_years:
        academic_years = cohort_years
    else:
        academic_years = sorted(catalog_years | section_years | set(cohort_years), reverse=True)

    # Fallback scope is intentionally limited to 27TH01 only.
    # This cohort currently has incomplete TrainingProgram academic_year data
    # (only "2024-2025"), but Open Course still needs full 4-year options.
    if normalized_cohort == "27TH01":
        fallback_27th01_years = {
            "2024-2025",
            "2025-2026",
            "2026-2027",
            "2027-2028",
        }
        academic_years = sorted({*academic_years, *fallback_27th01_years}, reverse=True)

    default_academic_year = academic_years[0] if academic_years else _auto_current_academic_year()
    default_semester = semesters[0] if semesters else 1

    if normalized_cohort and normalized_cohort not in {str(item).strip().upper() for item in cohorts}:
        normalized_cohort = ""
    default_cohort = normalized_cohort if normalized_cohort else (cohorts[0] if len(cohorts) == 1 else "")

    filtered_programs = published_programs
    if normalized_cohort:
        filtered_programs = [
            item for item in filtered_programs if str(item.cohort or "").strip().upper() == normalized_cohort
        ]

    # Dropdown chuyên ngành ? Open Course ch? hi?n th? 6 chuyên ngành dào t?o chính.
    open_course_major_order = [
        "Robotics & Trí tu? nhân t?o",
        "Khoa học dữ liệu",
        "Kỹ thuật phần mềm",
        "Thiết kế đồ họa",
        "Mạng máy tính & An toàn thông tin",
        "H? th?ng thông tin",
    ]
    available_major_map = {
        str(item.major).strip().lower(): str(item.major).strip()
        for item in filtered_programs
        if str(item.major or "").strip()
    }
    majors = []
    for major_name in open_course_major_order:
        matched = available_major_map.get(str(major_name).strip().lower())
        if matched:
            majors.append(matched)
        else:
            majors.append(major_name)

    if normalized_major and normalized_major.lower() not in {value.lower() for value in majors}:
        normalized_major = ""

    return {
        "academic_years": academic_years,
        "semesters": semesters,
        "cohorts": cohorts,
        "majors": majors,
        "default_academic_year": default_academic_year,
        "default_semester": default_semester,
        "default_cohort": default_cohort,
        "selected_major": normalized_major,
        "term_locked": False,
    }

def _normalize_open_course_major_label(major_value):
    major_text = re.sub(r"\s+", " ", str(major_value or "").strip())
    if not major_text:
        return ""
    normalized_key = major_text.lower()
    if normalized_key in {
        "m?ng máy tính và an toàn thông tin",
        "m?ng máy tính & an toàn thông tin",
    }:
        return "Mạng máy tính & An toàn thông tin"
    return major_text


def _normalize_major_filter_key(major_value):
    text = re.sub(r"\s+", " ", str(major_value or "").strip())
    if any(marker in text for marker in ("Ã", "Â", "ï¿½", "?")):
        try:
            text = text.encode("latin1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    text = text.lower()
    if not text:
        return ""
    text = text.replace("&", " và ")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _major_matches_filter(candidate_major, selected_major):
    selected = _normalize_open_course_major_label(selected_major)
    if _is_all_filter_value(selected) or not selected:
        return True
    return _normalize_major_filter_key(candidate_major) == _normalize_major_filter_key(selected)


def _resolve_open_course_registration_limit_record(academic_year="", semester=0, cohort=""):
    normalized_year = _normalize_academic_year(academic_year)
    normalized_cohort = str(cohort or "").strip().upper()
    try:
        normalized_semester = int(semester)
    except (TypeError, ValueError):
        normalized_semester = 0

    if not normalized_year or normalized_semester <= 0 or not normalized_cohort:
        return None

    return (
        OpenCourseRegistrationLimit.objects.filter(
            academic_year=normalized_year,
            semester=normalized_semester,
            cohort__iexact=normalized_cohort,
        )
        .order_by("-updated_at", "-id")
        .first()
    )


def _open_course_term_sort_key(year_text, semester_value):
    match = re.match(r"^\s*(\d{4})-(\d{4})\s*$", str(year_text or "").strip())
    if not match:
        return None
    try:
        semester_int = int(semester_value or 0)
    except (TypeError, ValueError):
        return None
    if semester_int not in {1, 2, 3}:
        return None
    return int(match.group(1)), int(match.group(2)), semester_int


def _is_open_course_past_term(academic_year="", semester=0, cohort=""):
    selected_key = _open_course_term_sort_key(_normalize_academic_year(academic_year), semester)
    if not selected_key:
        return False

    normalized_cohort = str(cohort or "").strip().upper()
    if normalized_cohort:
        if _is_schedule_scope_hard_locked_by_scores(academic_year, semester, cohort=normalized_cohort):
            return True
        latest_scored_year, latest_scored_semester = _resolve_latest_scored_term_for_cohort(normalized_cohort)
        latest_scored_key = _open_course_term_sort_key(
            _normalize_academic_year(latest_scored_year),
            latest_scored_semester,
        )
        if not latest_scored_key:
            return False
        return selected_key < latest_scored_key

    system_year, system_semester = _resolve_open_course_system_term()
    cutoff_key = _open_course_term_sort_key(_normalize_academic_year(system_year), system_semester)
    if not cutoff_key:
        return False
    return selected_key < cutoff_key


def _resolve_latest_open_course_term_for_cohort(cohort=""):
    normalized_cohort = str(cohort or "").strip().upper()
    if not normalized_cohort:
        return "", 0

    term_keys = set()

    for year_text, semester_value in OpenCourseRegistrationLimit.objects.filter(
        cohort__iexact=normalized_cohort
    ).values_list("academic_year", "semester"):
        normalized_year = _normalize_academic_year(year_text)
        try:
            normalized_semester = int(semester_value or 0)
        except (TypeError, ValueError):
            normalized_semester = 0
        term_key = _open_course_term_sort_key(normalized_year, normalized_semester)
        if term_key:
            term_keys.add(term_key)

    for year_text, semester_value in OpenCourseSection.objects.filter(
        cohort__iexact=normalized_cohort
    ).values_list("academic_year", "semester"):
        normalized_year = _normalize_academic_year(year_text)
        try:
            normalized_semester = int(semester_value or 0)
        except (TypeError, ValueError):
            normalized_semester = 0
        term_key = _open_course_term_sort_key(normalized_year, normalized_semester)
        if term_key:
            term_keys.add(term_key)

    if not term_keys:
        return "", 0

    latest_year_start, latest_year_end, latest_semester = max(term_keys)
    return f"{latest_year_start}-{latest_year_end}", int(latest_semester or 0)


def _resolve_latest_scored_term_for_cohort(cohort=""):
    normalized_cohort = str(cohort or "").strip().upper()
    if not normalized_cohort:
        return "", 0

    term_keys = set()
    score_qs = (
        ScoreRecord.objects.select_related("section")
        .filter(section__cohort__iexact=normalized_cohort)
        .filter(
            Q(published_at__isnull=False)
            | Q(published_process_score__isnull=False)
            | Q(published_final_exam_score__isnull=False)
            | (Q(process_score__isnull=False) & Q(final_exam_score__isnull=False))
        )
    )
    for record in score_qs:
        section = getattr(record, "section", None)
        if not section:
            continue
        term_key = _open_course_term_sort_key(
            _normalize_academic_year(getattr(section, "academic_year", "")),
            int(getattr(section, "semester", 0) or 0),
        )
        if term_key:
            term_keys.add(term_key)

    if not term_keys:
        return "", 0

    latest_year_start, latest_year_end, latest_semester = max(term_keys)
    return f"{latest_year_start}-{latest_year_end}", int(latest_semester or 0)


def _is_registration_window_closed_by_time(academic_year="", semester=0, cohort=""):
    normalized_year = _normalize_academic_year(academic_year)
    try:
        normalized_semester = int(semester or 0)
    except (TypeError, ValueError):
        normalized_semester = 0

    if not normalized_year or normalized_semester not in {1, 2, 3}:
        return False

    setting = GeneralSetting.objects.order_by("-updated_at", "-id").first()
    if not setting or not setting.registration_deadline:
        return False
    deadline_end = datetime.combine(setting.registration_deadline, datetime.max.time())
    deadline_dt = timezone.make_aware(deadline_end, timezone.get_current_timezone())
    return timezone.localtime() > deadline_dt


def _resolve_open_course_registration_limit(academic_year="", semester=0, cohort=""):
    limit = _resolve_open_course_registration_limit_record(academic_year, semester, cohort)
    if not limit:
        return DEFAULT_MAX_REGISTRATION_CREDITS
    return max(int(limit.max_credits or DEFAULT_MAX_REGISTRATION_CREDITS), 1)


def _is_open_course_registration_locked(academic_year="", semester=0, cohort=""):
    normalized_year = _normalize_academic_year(academic_year)
    try:
        normalized_semester = int(semester or 0)
    except (TypeError, ValueError):
        normalized_semester = 0
    normalized_cohort = str(cohort or "").strip().upper()
    if not normalized_year or normalized_semester not in {1, 2, 3} or not normalized_cohort:
        return False, ""

    closed_by_time = _is_registration_window_closed_by_time(
        academic_year=normalized_year,
        semester=normalized_semester,
        cohort=normalized_cohort,
    )
    record = _resolve_open_course_registration_limit_record(
        academic_year=normalized_year,
        semester=normalized_semester,
        cohort=normalized_cohort,
    )
    status_value = (
        str(getattr(record, "registration_status", OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN) or "")
        .strip()
        .lower()
    )
    is_closed = bool(
        closed_by_time
        or status_value == OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED
    )
    if not is_closed:
        return False, ""
    reason = (
        "Hết thời hạn đăng ký. Chỉ cho phép xem dữ liệu."
        if closed_by_time
        else "Đã chốt đăng ký. Chỉ cho phép xem dữ liệu."
    )
    return True, reason


def _auto_close_open_course_registration_limits_for_current_term():
    """
    Khi quÃƒÂ¡ hÃ¡ÂºÂ¡n Ã¯Â¿Â½'Ã¯Â¿Â½fng kÃƒÂ½, tÃ¡Â»Â± Ã¯Â¿Â½'Ã¯Â¿Â½"ng bÃ¯Â¿Â½T trÃ¡ÂºÂ¡ng thÃƒÂ¡i "Ã¯Â¿Â½'ÃƒÂ³ng" cho toÃƒÂ n bÃ¯Â¿Â½T cÃ¡ÂºÂ¥u hÃƒÂ¬nh
    lÃ¯Â¿Â½>p/khoÃƒÂ¡ cÃ¡Â»Â§a kÃ¡Â»Â³ hï¿½? thÃ¯Â¿Â½'ng hiï¿½?n hÃƒÂ nh.
    KhÃƒÂ´ng ÃƒÂ¡p vÃƒÂ o kÃ¡Â»Â³ cÃ…Â© Ã¯Â¿Â½'Ã¯Â¿Â½f vÃ¡ÂºÂ«n hÃ¯Â¿Â½- trÃ¡Â»Â£ mÃ¯Â¿Â½Y/cÃƒÂ´ng bÃ¯Â¿Â½' lÃ¡ÂºÂ¡i dÃ¡Â»Â¯ liï¿½?u lÃ¯Â¿Â½<ch sÃ¡Â»Â­.
    """
    system_year, system_semester = _resolve_open_course_system_term()
    if not _is_registration_window_closed_by_time(system_year, system_semester):
        return 0

    updated_count = (
        OpenCourseRegistrationLimit.objects.filter(
            academic_year=_normalize_academic_year(system_year),
            semester=int(system_semester or 0),
        )
        .exclude(registration_status=OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED)
        .update(
            registration_status=OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED,
            updated_at=timezone.now(),
        )
    )
    return int(updated_count or 0)


def _build_open_course_payload(academic_year="", semester=0, cohort="", major=""):
    normalized_academic_year = _normalize_academic_year(academic_year)
    try:
        semester = int(semester or 0)
    except (TypeError, ValueError):
        semester = 0
    if semester not in {1, 2, 3}:
        semester = 0
    normalized_cohort = str(cohort or "").strip().upper()
    normalized_major = str(major or "").strip()
    open_course_major_order = [
        "Robotics & Trí tuệ nhân tạo",
        "Khoa học dữ liệu",
        "Kỹ thuật phần mềm",
        "Thiết kế đồ họa",
        "Mạng máy tính & An toàn thông tin",
        "Hệ thống thông tin",
    ]

    filters = _build_open_course_filter_options(
        cohort=normalized_cohort,
        major=normalized_major,
        lock_to_system_term=False,
    )
    if not normalized_academic_year:
        normalized_academic_year = _normalize_academic_year(str(filters.get("default_academic_year") or "").strip())
    if semester not in {1, 2, 3}:
        try:
            semester = int(filters.get("default_semester") or 1)
        except (TypeError, ValueError):
            semester = 1
        if semester not in {1, 2, 3}:
            semester = 1

    allowed_subject_ids = None
    allowed_subject_codes = None
    allowed_majors = None
    if normalized_cohort:
        allowed_subject_ids = set()
        allowed_subject_codes = set()
        programs_qs = TrainingProgram.objects.filter(is_published=True, cohort__iexact=normalized_cohort)
        if normalized_major:
            programs_qs = programs_qs.filter(major__iexact=normalized_major)
        programs_qs = list(programs_qs)
        allowed_majors = {
            str(item.major).strip()
            for item in programs_qs
            if str(item.major or "").strip()
        }

        program_courses_qs = TrainingProgramCourse.objects.select_related("program", "subject").filter(
            program__is_published=True,
            program__cohort__iexact=normalized_cohort,
        )
        if normalized_major:
            program_courses_qs = program_courses_qs.filter(program__major__iexact=normalized_major)
        program_courses_qs = list(program_courses_qs)
        if program_courses_qs:
            allowed_subject_ids = {item.subject_id for item in program_courses_qs}
            allowed_subject_codes = {
                str(getattr(getattr(item, "subject", None), "subject_code", "") or "").strip().upper()
                for item in program_courses_qs
                if str(getattr(getattr(item, "subject", None), "subject_code", "") or "").strip()
            }
        else:
            # Không ép lọc theo CTĐT khi cohort chưa có mapping môn;
            # admin vẫn phải xem được lớp đã mở theo năm học/học kỳ đã chọn.
            allowed_subject_ids = None
            allowed_subject_codes = None
            if not normalized_major:
                allowed_majors = None
    elif normalized_major:
        allowed_majors = {normalized_major}
        allowed_subject_codes = {
            str(value or "").strip().upper()
            for value in Subject.objects.filter(
                Q(major__iexact=normalized_major) | Q(major__iexact="Môn học chung"),
                is_active=True,
            ).values_list("subject_code", flat=True)
            if str(value or "").strip()
        }

    # Repository should always display the full subject catalog.
    # Keep term/cohort/major constraints for sections and other workflows below.
    subjects_qs = Subject.objects.filter(is_active=True).order_by("subject_code", "id")
    if normalized_major:
        subjects_qs = subjects_qs.filter(
            Q(major__iexact=normalized_major) | Q(major__iexact="Môn học chung")
        )
    subjects = list(subjects_qs)
    repository_subjects = []
    if _is_all_filter_value(normalized_major):
        grouped_subjects = defaultdict(list)
        for subject in subjects:
            subject_code_key = str(subject.subject_code or "").strip().upper()
            if not subject_code_key:
                continue
            grouped_subjects[subject_code_key].append(subject)

        for subject_code_key in sorted(grouped_subjects.keys()):
            grouped_items = grouped_subjects.get(subject_code_key) or []
            if not grouped_items:
                continue
            primary = grouped_items[0]
            majors = []
            seen_majors = set()
            for item in grouped_items:
                major_text = _normalize_open_course_major_label(getattr(item, "major", ""))
                if not major_text or _is_common_subject_major_label(major_text):
                    continue
                major_key = major_text.lower()
                if major_key in seen_majors:
                    continue
                seen_majors.add(major_key)
                majors.append(major_text)
            has_specific_majors = bool(majors)
            # NÃ¡ÂºÂ¿u chï¿½? cÃƒÂ³ bÃ¡ÂºÂ£n ghi "MÃƒÂ´n hÃ¡Â»Âc chung", phÃƒÂ¢n tÃƒÂ¡n hiÃ¯Â¿Â½fn thÃ¯Â¿Â½< cho toÃƒÂ n bÃ¯Â¿Â½T 6 chuyÃƒÂªn ngÃƒÂ nh.
            if not majors:
                majors = list(open_course_major_order)
            normalized_major_set = {
                str(_normalize_open_course_major_label(value) or "").strip().lower()
                for value in majors
                if str(value or "").strip()
            }
            normalized_full_major_set = {
                str(_normalize_open_course_major_label(value) or "").strip().lower()
                for value in open_course_major_order
                if str(value or "").strip()
            }
            is_shared_all_majors = bool(normalized_major_set) and normalized_major_set == normalized_full_major_set
            display_major = "Môn học chung" if (not has_specific_majors or is_shared_all_majors) else ", ".join(majors)
            display_majors = ["Môn học chung"] if (not has_specific_majors or is_shared_all_majors) else list(majors)

            repository_subjects.append(
                {
                    "id": int(primary.id),
                    "subject_ids": [int(item.id) for item in grouped_items],
                    "subject_code": str(primary.subject_code or "").strip(),
                    "subject_name": str(primary.subject_name or "").strip(),
                    "credits": int(primary.credits or 0),
                    "major": display_major,
                    "majors": majors,
                    "majors_display": display_majors,
                    "knowledge_block": str(primary.knowledge_block or "").strip(),
                    "knowledge_block_display": str(primary.get_knowledge_block_display() or "").strip(),
                }
            )
    else:
        grouped_subjects = defaultdict(list)
        for subject in subjects:
            subject_code_key = str(subject.subject_code or "").strip().upper()
            if not subject_code_key:
                continue
            grouped_subjects[subject_code_key].append(subject)

        for subject_code_key in sorted(grouped_subjects.keys()):
            grouped_items = grouped_subjects.get(subject_code_key) or []
            if not grouped_items:
                continue

            # VÃ¯Â¿Â½>i filter theo chuyÃƒÂªn ngÃƒÂ nh: Ã†Â°u tiÃƒÂªn bÃ¡ÂºÂ£n ghi Ã¯Â¿Â½'ÃƒÂºng chuyÃƒÂªn ngÃƒÂ nh trÃ†Â°Ã¯Â¿Â½>c,
            # fallback sang bÃ¡ÂºÂ£n ghi mÃƒÂ´n chung nÃ¡ÂºÂ¿u khÃƒÂ´ng cÃƒÂ³ bÃ¡ÂºÂ£n ghi chuyÃƒÂªn ngÃƒÂ nh.
            preferred = None
            normalized_major_key = normalized_major.strip().lower()
            for item in grouped_items:
                item_major = _normalize_open_course_major_label(getattr(item, "major", ""))
                if str(item_major or "").strip().lower() == normalized_major_key:
                    preferred = item
                    break
            if preferred is None:
                preferred = grouped_items[0]

            major_label = _normalize_open_course_major_label(getattr(preferred, "major", ""))
            is_common_major = _is_common_subject_major_label(major_label)
            display_major = "Môn học chung" if is_common_major else major_label
            filter_majors = [normalized_major] if is_common_major and normalized_major else ([major_label] if major_label else [])

            repository_subjects.append(
                {
                    "id": int(preferred.id),
                    "subject_code": str(preferred.subject_code or "").strip(),
                    "subject_name": str(preferred.subject_name or "").strip(),
                    "credits": int(preferred.credits or 0),
                    "major": display_major,
                    "majors": filter_majors,
                    "majors_display": [display_major] if display_major else [],
                    "knowledge_block": str(preferred.knowledge_block or "").strip(),
                    "knowledge_block_display": str(preferred.get_knowledge_block_display() or "").strip(),
                }
            )

    sections_qs = OpenCourseSection.objects.select_related("subject").exclude(class_code__startswith="CTDT")
    if normalized_academic_year:
        sections_qs = [item for item in sections_qs if _normalize_academic_year(item.academic_year) == normalized_academic_year]
    else:
        sections_qs = list(sections_qs)
    if semester:
        sections_qs = [item for item in sections_qs if int(item.semester or 0) == int(semester)]
    if normalized_cohort:
        # Uu ti?n d? li?u section d? g?n cohort tr?c ti?p.
        strict_cohort_sections = [
            item
            for item in sections_qs
            if str(getattr(item, "cohort", "") or "").strip().upper() == normalized_cohort
        ]
        if strict_cohort_sections:
            sections_qs = strict_cohort_sections
        elif normalized_academic_year and int(semester or 0) > 0:
            # Fallback cho d? li?u cu chua c? cohort tr?n section:
            # ch? gi? section c? dang k? th?c t? c?a d?ng cohort.
            legacy_section_ids = {
                int(value)
                for value in SubjectRegistrationItem.objects.filter(
                    section_id__in=[int(item.id) for item in sections_qs if int(getattr(item, "id", 0) or 0) > 0],
                    status=SubjectRegistrationItem.STATUS_ACTIVE,
                    registration__academic_year=normalized_academic_year,
                    registration__semester=int(semester),
                    registration__status__in=[
                        SubjectRegistration.STATUS_PENDING,
                        SubjectRegistration.STATUS_CONFIRMED,
                    ],
                    registration__student__class_name__iexact=normalized_cohort,
                )
                .values_list("section_id", flat=True)
                .distinct()
            }
            sections_qs = [
                item
                for item in sections_qs
                if int(getattr(item, "id", 0) or 0) in legacy_section_ids
            ]
        else:
            sections_qs = []
    if allowed_subject_ids is not None:
        allowed_subject_codes = allowed_subject_codes or set()
        sections_qs = [
            item
            for item in sections_qs
            if (
                item.subject_id in allowed_subject_ids
                or str(getattr(getattr(item, "subject", None), "subject_code", "") or "").strip().upper()
                in allowed_subject_codes
            )
        ]
    elif allowed_majors:
        sections_qs = [item for item in sections_qs if str(item.subject.major or "").strip() in allowed_majors]

    sections = [_open_course_section_to_dict(item) for item in sections_qs]
    section_ids = [int(item["id"]) for item in sections if int(item.get("id") or 0) > 0]
    registration_students_by_section = {}
    registered_student_ids = set()
    if section_ids and normalized_academic_year and int(semester or 0) > 0:
        registration_items = (
            SubjectRegistrationItem.objects.select_related("registration", "registration__student")
            .filter(
                section_id__in=section_ids,
                status=SubjectRegistrationItem.STATUS_ACTIVE,
                registration__academic_year=normalized_academic_year,
                registration__semester=int(semester),
                registration__status__in=[
                    SubjectRegistration.STATUS_PENDING,
                    SubjectRegistration.STATUS_CONFIRMED,
                ],
            )
            .order_by("section_id", "registration__student__student_code", "-updated_at", "-id")
        )
        if normalized_cohort:
            registration_items = registration_items.filter(registration__student__class_name__iexact=normalized_cohort)
        status_priority = {
            SubjectRegistration.STATUS_CONFIRMED: 0,
            SubjectRegistration.STATUS_PENDING: 1,
        }
        status_label = {
            SubjectRegistration.STATUS_CONFIRMED: "Đã xác nhận",
            SubjectRegistration.STATUS_PENDING: "Chờ xử lý",
        }
        dedup_by_section = defaultdict(dict)
        for item in registration_items:
            section_id = int(item.section_id or 0)
            if section_id <= 0:
                continue
            registration = item.registration
            student = getattr(registration, "student", None)
            if not student:
                continue

            status_key = str(registration.status or "").strip()
            priority = status_priority.get(status_key, 99)
            existing = dedup_by_section[section_id].get(int(student.id))
            if existing and int(existing["_priority"]) <= priority:
                continue

            dedup_by_section[section_id][int(student.id)] = {
                "student_id": int(student.id),
                "student_code": str(student.student_code or "").strip(),
                "full_name": str(student.full_name or "").strip(),
                "registration_status": status_key,
                "registration_status_label": status_label.get(status_key, "Đang đăng ký"),
                "_priority": priority,
            }
            registered_student_ids.add(int(student.id))

        for section_id, student_map in dedup_by_section.items():
            student_rows_sorted = list(student_map.values())
            student_rows_sorted.sort(key=lambda student: str(student.get("student_code") or ""))
            registration_students_by_section[section_id] = [
                {
                    "student_id": int(student["student_id"]),
                    "student_code": student["student_code"],
                    "full_name": student["full_name"],
                    "registration_status": student["registration_status"],
                    "registration_status_label": student["registration_status_label"],
                }
                for student in student_rows_sorted
            ]

    wishlist_registered_counts = {}
    wishlist_statuses_by_subject = {}
    wishlist_students_by_subject = defaultdict(list)
    if normalized_academic_year and int(semester or 0) > 0:
        wishlist_qs = SubjectRegistrationWishlist.objects.select_related("subject").filter(
            academic_year=normalized_academic_year,
            semester=int(semester),
            status__in=[
                SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
                SubjectRegistrationWishlist.STATUS_APPROVED,
                SubjectRegistrationWishlist.STATUS_REJECTED,
            ],
        )
        if normalized_cohort:
            wishlist_qs = wishlist_qs.filter(student__class_name__iexact=normalized_cohort)
        # Danh sách nguy?n v?ng c?n ph?n ánh d?y d? theo k? dang ký + l?p/khóa + tr?ng thái hi?u l?c.
        # Không l?c theo CTÐT/môn m? hi?n t?i d? không lo?i các môn h?c l?i (subject.semester khác k? dang ký).
        if normalized_major and not _is_all_filter_value(normalized_major):
            wishlist_qs = wishlist_qs.filter(
                Q(subject__major__iexact=normalized_major) | Q(subject__major__iexact="Môn học chung")
            )

        wishlist_rows = list(
            wishlist_qs.select_related("student")
            .order_by("subject_id", "student__student_code", "-updated_at", "-id")
            .values(
                "subject_id",
                "student_id",
                "status",
                "student__student_code",
                "student__full_name",
            )
        )
        approved_students_by_subject = defaultdict(set)
        submitted_students_by_subject = defaultdict(set)
        rejected_students_by_subject = defaultdict(set)
        status_priority = {
            SubjectRegistrationWishlist.STATUS_APPROVED: 0,
            SubjectRegistrationWishlist.STATUS_PENDING_REVIEW: 1,
            SubjectRegistrationWishlist.STATUS_REJECTED: 2,
        }
        student_rows_by_subject = defaultdict(dict)

        for item in wishlist_rows:
            subject_id = int(item.get("subject_id") or 0)
            student_id = int(item.get("student_id") or 0)
            status_key = str(item.get("status") or "").strip()
            if subject_id <= 0 or student_id <= 0:
                continue
            if status_key == SubjectRegistrationWishlist.STATUS_REJECTED:
                rejected_students_by_subject[subject_id].add(student_id)
            submitted_students_by_subject[subject_id].add(student_id)
            if status_key == SubjectRegistrationWishlist.STATUS_APPROVED:
                approved_students_by_subject[subject_id].add(student_id)
            priority = status_priority.get(status_key, 99)
            existing = student_rows_by_subject[subject_id].get(student_id)
            if existing and int(existing["_priority"]) <= priority:
                continue
            status_label = {
                SubjectRegistrationWishlist.STATUS_PENDING_REVIEW: "Chờ xét duyệt",
                SubjectRegistrationWishlist.STATUS_APPROVED: "Đã mở lớp",
                SubjectRegistrationWishlist.STATUS_REJECTED: "Đã hủy",
            }.get(status_key, "Chờ xét duyệt")
            student_rows_by_subject[subject_id][student_id] = {
                "student_id": student_id,
                "student_code": str(item.get("student__student_code") or "").strip(),
                "full_name": str(item.get("student__full_name") or "").strip(),
                "registration_status": status_key,
                "registration_status_label": status_label,
                "_priority": priority,
            }

        for subject_id, students in submitted_students_by_subject.items():
            wishlist_registered_counts[int(subject_id)] = len(students)
        for subject_id, students in approved_students_by_subject.items():
            if students:
                wishlist_statuses_by_subject[int(subject_id)] = SubjectRegistrationWishlist.STATUS_APPROVED
        for subject_id, students in rejected_students_by_subject.items():
            if students and int(subject_id) not in wishlist_statuses_by_subject:
                wishlist_statuses_by_subject[int(subject_id)] = SubjectRegistrationWishlist.STATUS_REJECTED
        for subject_id in wishlist_registered_counts.keys():
            wishlist_statuses_by_subject.setdefault(int(subject_id), SubjectRegistrationWishlist.STATUS_PENDING_REVIEW)
        for subject_id, student_map in student_rows_by_subject.items():
            ordered_students = list(student_map.values())
            ordered_students.sort(key=lambda student: str(student.get("student_code") or ""))
            wishlist_students_by_subject[int(subject_id)] = [
                {
                    "student_id": int(student["student_id"]),
                    "student_code": student["student_code"],
                    "full_name": student["full_name"],
                    "registration_status": student["registration_status"],
                    "registration_status_label": student["registration_status_label"],
                }
                for student in ordered_students
            ]

    grouped = defaultdict(list)
    for item in sections:
        subject_id = int(item.get("subject_id") or 0)
        if subject_id <= 0:
            continue
        grouped[subject_id].append(item)

    row_map_by_subject_id = {}
    row_map_by_subject_code = {}
    rows = []
    for subject_id, items in grouped.items():
        ordered_items = sorted(items, key=lambda section_item: str(section_item.get("class_code") or ""))
        first = ordered_items[0]
        total_capacity = sum(int(x["capacity"]) for x in ordered_items)
        total_enrolled = sum(int(x["enrolled_count"]) for x in ordered_items)
        open_count = sum(1 for x in ordered_items if x["status"] == OpenCourseSection.STATUS_OPEN)
        status = OpenCourseSection.STATUS_OPEN if open_count else OpenCourseSection.STATUS_CLOSED
        schedule_preview_parts = []
        section_items = []
        for section_item in ordered_items:
            section_id = int(section_item.get("id") or 0)
            student_rows = registration_students_by_section.get(section_id, [])
            section_items.append(
                {
                    "section_id": section_id,
                    "class_code": str(section_item.get("class_code") or "").strip(),
                    "room": str(section_item.get("room") or "").strip(),
                    "schedule_text": str(section_item.get("schedule_text") or "").strip(),
                    "registered_count": len(student_rows),
                    "students": student_rows,
                }
            )
        for section_item in ordered_items[:2]:
            room_text = str(section_item.get("room") or "").strip()
            schedule_text = str(section_item.get("schedule_text") or "").strip()
            line_parts = []
            if room_text:
                line_parts.append(room_text)
            if schedule_text:
                line_parts.append(schedule_text)
            schedule_preview_parts.append(" . ".join(line_parts) if line_parts else "-")

        row = {
            "subject_id": subject_id,
            "subject_code": first["subject_code"],
            "subject_name": first["subject_name"],
            "credits": first["credits"],
            "major": first["major"],
            "row_type": "opened_class",
            "classes_count": len(ordered_items),
            "total_capacity": total_capacity,
            "total_enrolled": total_enrolled,
            "schedule_preview": " | ".join(schedule_preview_parts),
            "status": status,
            "section_items": section_items,
            "wishlist_students": wishlist_students_by_subject.get(subject_id, []),
            "registered_students_count": sum(int(item["registered_count"]) for item in section_items),
            "wishlist_registered_count": 0,
            "wishlist_review_status": "",
            "wishlist_review_status_label": "",
            "wishlist_review_message": "",
        }
        rows.append(row)
        row_map_by_subject_id[subject_id] = row
        row_map_by_subject_code[str(first["subject_code"] or "").strip().upper()] = row

    wishlist_subject_ids = set(wishlist_registered_counts.keys()) | set(wishlist_statuses_by_subject.keys())
    if wishlist_subject_ids:
        wishlist_subjects = Subject.objects.filter(id__in=wishlist_subject_ids).order_by("subject_code")
        for subject in wishlist_subjects:
            subject_id = int(subject.id)
            wishlist_count = int(wishlist_registered_counts.get(subject_id) or 0)
            subject_code_key = str(subject.subject_code or "").strip().upper()
            row = row_map_by_subject_id.get(subject_id) or row_map_by_subject_code.get(subject_code_key)

            has_opened_sections = bool(row and int(row.get("classes_count") or 0) > 0)
            if has_opened_sections:
                review_status = "opened"
                review_label = "Đã mở lớp"
                review_message = "Lớp học phần đã được mở chính thức"
            else:
                review_status = "wishlist"
                review_label = "Nguyện vọng"
                review_message = ""

            if row:
                row["wishlist_registered_count"] = wishlist_count
                row["wishlist_review_status"] = review_status
                row["wishlist_review_status_label"] = review_label
                row["wishlist_review_message"] = review_message
            else:
                rows.append(
                    {
                        "subject_id": subject_id,
                        "subject_code": subject.subject_code,
                        "subject_name": subject.subject_name,
                        "credits": subject.credits,
                        "major": subject.major,
                        "row_type": "wishlist",
                        "classes_count": 0,
                        "total_capacity": 0,
                        "total_enrolled": 0,
                        "schedule_preview": "Chưa xếp lịch",
                        "status": OpenCourseSection.STATUS_CLOSED,
                        "section_items": [],
                        "wishlist_students": wishlist_students_by_subject.get(subject_id, []),
                        "registered_students_count": wishlist_count,
                        "wishlist_registered_count": wishlist_count,
                        "wishlist_review_status": review_status,
                        "wishlist_review_status_label": review_label,
                        "wishlist_review_message": "",
                    }
                )
    for row in rows:
        if row.get("row_type") != "wishlist":
            row["row_type"] = "opened_class"

    def _open_course_row_sort_key(row):
        row_type = str(row.get("row_type") or "").strip().lower()
        review_status = str(row.get("wishlist_review_status") or "").strip().lower()
        subject_code = str(row.get("subject_code") or "").strip().upper()
        subject_name = str(row.get("subject_name") or "").strip().lower()
        wishlist_count = int(row.get("wishlist_registered_count") or 0)
        # Priority groups:
        # 0: wishlist rows pending review (always top)
        # 1: courses opened from wishlist (stay near top after approval)
        # 2: remaining regular opened courses
        if row_type == "wishlist":
            priority = 0
        elif review_status == "opened" and wishlist_count > 0:
            priority = 1
        else:
            priority = 2

        if priority in {0, 1}:
            return (priority, -wishlist_count, subject_code, subject_name)
        return (priority, subject_code, subject_name)

    rows.sort(key=_open_course_row_sort_key)

    stats = {
        "total_open_subjects": len(grouped),
        "total_enrolled": len(registered_student_ids),
        "total_classes": len(sections),
        "total_capacity": sum(int(item["capacity"]) for item in sections),
    }

    effective_academic_year = normalized_academic_year or str(filters.get("default_academic_year") or "").strip()
    effective_semester = int(semester) if int(semester or 0) > 0 else int(filters.get("default_semester") or 1)
    effective_cohort = normalized_cohort
    term_read_only = _is_open_course_past_term(effective_academic_year, effective_semester, cohort=effective_cohort)
    term_read_only_reason = (
        "Kỳ đã kết thúc, chỉ cho phép xem dữ liệu."
        if term_read_only
        else ""
    )
    registration_limit_record = _resolve_open_course_registration_limit_record(
        academic_year=effective_academic_year,
        semester=effective_semester,
        cohort=effective_cohort,
    )
    max_registration_credits = (
        max(int(registration_limit_record.max_credits or DEFAULT_MAX_REGISTRATION_CREDITS), 1)
        if registration_limit_record
        else DEFAULT_MAX_REGISTRATION_CREDITS
    )
    min_registration_credits = (
        max(int(getattr(registration_limit_record, "min_credits", 0) or 0), 0)
        if registration_limit_record
        else 0
    )
    if min_registration_credits > max_registration_credits:
        min_registration_credits = max_registration_credits
    registration_status = (
        str(registration_limit_record.registration_status or OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN).strip().lower()
        if registration_limit_record
        else OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN
    )
    if registration_status not in {
        OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN,
        OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED,
    }:
        registration_status = OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN
    closed_by_time = _is_registration_window_closed_by_time(
        academic_year=effective_academic_year,
        semester=effective_semester,
        cohort=effective_cohort,
    )
    is_registration_closed = bool(
        closed_by_time
        or registration_status == OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED
    )
    registration_status_label = "Đóng" if is_registration_closed else "Mở"
    registration_close_reason = (
        "Hết thời hạn đăng ký. Chỉ cho phép xem dữ liệu."
        if closed_by_time
        else (
            "Đã chốt đăng ký. Chỉ cho phép xem dữ liệu."
            if registration_status == OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED
            else ""
        )
    )
    system_academic_year, system_semester = _resolve_open_course_system_term()
    return {
        "stats": stats,
        "filters": filters,
        "repository_subjects": repository_subjects,
        "rows": rows,
        "sections": sections,
        "system_term": {
            "academic_year": str(system_academic_year or "").strip(),
            "semester": int(system_semester or 0),
        },
        "registration_limit": {
            "academic_year": effective_academic_year,
            "semester": effective_semester,
            "cohort": effective_cohort,
            "min_credits": min_registration_credits,
            "max_credits": max_registration_credits,
            "registration_status": registration_status,
            "is_registration_closed": is_registration_closed,
            "registration_status_label": registration_status_label,
            "registration_closed_by_time": closed_by_time,
            "registration_close_reason": registration_close_reason,
            "term_read_only": bool(term_read_only),
            "term_read_only_reason": term_read_only_reason,
        },
    }


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def open_course_dashboard_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    _auto_close_open_course_registration_limits_for_current_term()

    cohort = str(request.GET.get("cohort", "")).strip().upper()
    major = str(request.GET.get("major", "")).strip()
    if _is_common_subject_major_label(major):
        major = ""
    academic_year = _normalize_academic_year(request.GET.get("academic_year", ""))
    try:
        semester = int(request.GET.get("semester", 0) or 0)
    except (TypeError, ValueError):
        semester = 0
    query = str(request.GET.get("q", "")).strip().lower()
    credits = str(request.GET.get("credits", "")).strip()

    payload = _build_open_course_payload(
        academic_year=academic_year,
        semester=semester,
        cohort=cohort,
        major=major,
    )

    repository_subjects = payload["repository_subjects"]
    if query:
        repository_subjects = [
            item
            for item in repository_subjects
            if query in item["subject_code"].lower() or query in item["subject_name"].lower()
        ]
    try:
        credit_number = int(credits) if credits else 0
    except ValueError:
        credit_number = 0
    if credit_number > 0:
        repository_subjects = [item for item in repository_subjects if int(item["credits"]) == credit_number]

    payload["repository_subjects"] = repository_subjects
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def open_course_academic_years_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        academic_year = _validate_strict_academic_year(payload.get("academic_year", ""))
    except ValidationError as exc:
        message = exc.messages[0] if getattr(exc, "messages", None) else "Niên khóa không hợp lệ."
        return JsonResponse(
            {"error": message},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if not academic_year:
        return JsonResponse(
            {"error": "Vui lòng nhập niên khóa."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        catalog_entry, created = AcademicYearCatalog.objects.get_or_create(academic_year=academic_year)
    except (ProgrammingError, OperationalError):
        return JsonResponse(
            {"error": "Danh mục niên khóa chưa sẵn sàng. Vui lòng chạy migrate rồi thử lại."},
            status=500,
            json_dumps_params={"ensure_ascii": False},
        )
    return JsonResponse(
        {
            "academic_year": catalog_entry.academic_year,
            "created": created,
            "message": "Đã thêm niên khóa mới." if created else "Niên khóa đã tồn tại trong danh mục.",
        },
        status=201 if created else 200,
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def open_course_registration_limit_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    _auto_close_open_course_registration_limits_for_current_term()

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    academic_year = _normalize_academic_year(payload.get("academic_year", ""))
    try:
        semester = int(payload.get("semester", 0) or 0)
    except (TypeError, ValueError):
        semester = 0
    if not academic_year or semester not in {1, 2, 3}:
        return JsonResponse(
            {"error": "Vui lòng chọn niên khóa và học kỳ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    cohort = str(payload.get("cohort", "")).strip().upper()
    closed_by_time = _is_registration_window_closed_by_time(
        academic_year=academic_year,
        semester=semester,
        cohort=cohort,
    )
    action = str(payload.get("action", "save_limit")).strip().lower()
    if action not in {"save_limit", "close_registration", "reopen_registration"}:
        action = "save_limit"

    if not cohort:
        return JsonResponse(
            {"error": "Vui lòng chọn lớp/khóa."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if _is_open_course_past_term(academic_year, semester, cohort=cohort):
        return JsonResponse(
            {"error": "Kỳ đã kết thúc, chỉ cho phép xem dữ liệu."},
            status=403,
            json_dumps_params={"ensure_ascii": False},
        )
    registration_locked, registration_locked_reason = _is_open_course_registration_locked(
        academic_year=academic_year,
        semester=semester,
        cohort=cohort,
    )
    if registration_locked and action != "reopen_registration":
        return JsonResponse(
            {"error": registration_locked_reason},
            status=403,
            json_dumps_params={"ensure_ascii": False},
        )

    existing_record = _resolve_open_course_registration_limit_record(
        academic_year=academic_year,
        semester=semester,
        cohort=cohort,
    )

    if action in {"close_registration", "reopen_registration"}:
        if action == "reopen_registration" and closed_by_time:
            return JsonResponse(
                {"error": "Không thể mở lại khi đăng ký đã đóng theo thời gian hệ thống."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        next_status = (
            OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED
            if action == "close_registration"
            else OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN
        )
        fallback_max_credits = (
            int(existing_record.max_credits or DEFAULT_MAX_REGISTRATION_CREDITS)
            if existing_record
            else DEFAULT_MAX_REGISTRATION_CREDITS
        )
        fallback_min_credits = (
            int(getattr(existing_record, "min_credits", 0) or 0)
            if existing_record
            else 0
        )
        fallback_min_credits = max(min(fallback_min_credits, fallback_max_credits), 0)
        record, created = OpenCourseRegistrationLimit.objects.update_or_create(
            academic_year=academic_year,
            semester=semester,
            cohort=cohort,
            defaults={
                "min_credits": fallback_min_credits,
                "max_credits": max(fallback_max_credits, 1),
                "registration_status": next_status,
            },
        )
        is_closed = bool(
            closed_by_time
            or next_status == OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED
        )
        return JsonResponse(
            {
                "registration_limit": {
                    "academic_year": record.academic_year,
                    "semester": int(record.semester or 0),
                    "cohort": record.cohort,
                    "min_credits": max(int(getattr(record, "min_credits", 0) or 0), 0),
                    "max_credits": int(record.max_credits or DEFAULT_MAX_REGISTRATION_CREDITS),
                    "registration_status": str(record.registration_status or OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN).strip().lower(),
                    "is_registration_closed": is_closed,
                    "registration_status_label": "Đóng" if is_closed else "Mở",
                    "registration_closed_by_time": closed_by_time,
                    "registration_close_reason": (
                        "Hết thời hạn đăng ký. Chỉ cho phép xem dữ liệu."
                        if closed_by_time
                        else (
                            "Đã chốt đăng ký. Chỉ cho phép xem dữ liệu."
                            if is_closed
                            else ""
                        )
                    ),
                },
                "created": created,
                "message": (
                    "Đã đóng đăng ký cho học kỳ hiện tại."
                    if is_closed
                    else "Đã mở lại đăng ký cho học kỳ hiện tại."
                ),
            },
            status=201 if created else 200,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        min_credits = int(payload.get("min_credits", 0))
    except (TypeError, ValueError):
        min_credits = -1
    try:
        max_credits = int(payload.get("max_credits", DEFAULT_MAX_REGISTRATION_CREDITS))
    except (TypeError, ValueError):
        max_credits = 0

    if min_credits < 0:
        return JsonResponse(
            {"error": "Số tín chỉ tối thiểu không được âm."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if max_credits <= 0:
        return JsonResponse(
            {"error": "Số tín chỉ tối đa phải lớn hơn 0."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if min_credits > 60:
        return JsonResponse(
            {"error": "Số tín chỉ tối thiểu không được vượt quá 60."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if max_credits > 60:
        return JsonResponse(
            {"error": "Số tín chỉ tối đa không được vượt quá 60."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if min_credits > max_credits:
        return JsonResponse(
            {"error": "Số tín chỉ tối thiểu không được lớn hơn tối đa."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    record, created = OpenCourseRegistrationLimit.objects.update_or_create(
        academic_year=academic_year,
        semester=semester,
        cohort=cohort,
        defaults={
            "min_credits": min_credits,
            "max_credits": max_credits,
            "registration_status": (
                str(existing_record.registration_status or OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN).strip().lower()
                if existing_record
                else OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN
            ),
        },
    )
    resolved_status = str(record.registration_status or OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN).strip().lower()
    if resolved_status not in {
        OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN,
        OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED,
    }:
        resolved_status = OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN

    return JsonResponse(
        {
            "registration_limit": {
                "academic_year": record.academic_year,
                "semester": int(record.semester or 0),
                "cohort": record.cohort,
                "min_credits": max(int(getattr(record, "min_credits", 0) or 0), 0),
                "max_credits": int(record.max_credits or DEFAULT_MAX_REGISTRATION_CREDITS),
                "registration_status": resolved_status,
                "is_registration_closed": bool(
                    closed_by_time
                    or resolved_status == OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED
                ),
                "registration_status_label": (
                    "Đóng"
                    if bool(
                        closed_by_time
                        or resolved_status == OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED
                    )
                    else "Mở"
                ),
                "registration_closed_by_time": closed_by_time,
                "registration_close_reason": (
                    "Hết thời hạn đăng ký. Chỉ cho phép xem dữ liệu."
                    if closed_by_time
                    else (
                        "Đã chốt đăng ký. Chỉ cho phép xem dữ liệu."
                        if resolved_status == OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED
                        else ""
                    )
                ),
            },
            "created": created,
            "message": "Đã lưu giới hạn tín chỉ.",
        },
        status=201 if created else 200,
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def open_course_cleanup_auto_sections_api(request):
    return JsonResponse(
        {"error": "Tính năng dữ liệu tự sinh đã bị vô hiệu hóa."},
        status=410,
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def open_course_sections_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        subject_id = int(payload.get("subject_id", 0))
    except (TypeError, ValueError):
        subject_id = 0
    if subject_id <= 0:
        return JsonResponse(
            {"error": "Vui lòng chọn môn học."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    try:
        subject = Subject.objects.get(id=subject_id)
    except Subject.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy môn học."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )

    academic_year = _normalize_academic_year(payload.get("academic_year", ""))
    try:
        semester = int(payload.get("semester", 0) or 0)
    except (TypeError, ValueError):
        semester = 0
    if not academic_year or semester not in {1, 2, 3}:
        return JsonResponse(
            {"error": "Vui lòng chọn niên khóa và học kỳ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    cohort = str(payload.get("cohort", "")).strip().upper()
    if not cohort:
        return JsonResponse(
            {"error": "Vui lòng chọn lớp/khóa trước khi tạo lớp học phần."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if _is_open_course_past_term(academic_year, semester, cohort=cohort):
        return JsonResponse(
            {"error": "Kỳ đã kết thúc, chỉ cho phép xem dữ liệu."},
            status=403,
            json_dumps_params={"ensure_ascii": False},
        )
    action = str(payload.get("action", "create_sections") or "").strip().lower()
    registration_locked, registration_locked_reason = _is_open_course_registration_locked(
        academic_year=academic_year,
        semester=semester,
        cohort=cohort,
    )
    if registration_locked and action != "reopen_registration":
        return JsonResponse(
            {"error": registration_locked_reason},
            status=403,
            json_dumps_params={"ensure_ascii": False},
        )
    try:
        group_count = int(payload.get("group_count", 1))
    except (TypeError, ValueError):
        group_count = 1
    group_count = max(1, min(group_count, 20))

    group_details = payload.get("group_details", [])
    if isinstance(group_details, list) and group_details:
        group_count = max(1, min(len(group_details), 20))
    else:
        group_details = []

    try:
        capacity = int(payload.get("capacity", 40))
    except (TypeError, ValueError):
        capacity = 40
    capacity = max(1, capacity)
    instructor_name = str(payload.get("instructor_name", "")).strip()
    room = str(payload.get("room", "")).strip()
    schedule_text = str(payload.get("schedule_text", "")).strip()
    status = str(payload.get("status", OpenCourseSection.STATUS_OPEN)).strip()
    if status not in dict(OpenCourseSection.STATUS_CHOICES):
        status = OpenCourseSection.STATUS_OPEN

    subject_code = str(getattr(subject, "subject_code", "") or "").strip()
    existing_sections = list(
        OpenCourseSection.objects.select_related("subject")
        .filter(
            subject__subject_code__iexact=subject_code,
            academic_year=academic_year,
            semester=semester,
            cohort__iexact=cohort,
        )
        .order_by("class_code", "id")
    )
    if existing_sections:
        return JsonResponse(
            {
                "created": False,
                "message": "Môn học này đã có lớp học phần trong học kỳ đã chọn.",
                "sections": [_open_course_section_to_dict(section) for section in existing_sections],
            },
            status=200,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        created_sections = _create_open_course_sections_for_subject(
            subject=subject,
            academic_year=academic_year,
            semester=semester,
            cohort=cohort,
            group_count=group_count,
            capacity=capacity,
            instructor_name=instructor_name,
            room=room,
            schedule_text=schedule_text,
            status=status,
            group_details=group_details,
        )
    except ValidationError as exc:
        message = exc.messages[0] if getattr(exc, "messages", None) else "Không thể tạo lớp mở mới."
        return JsonResponse(
            {"error": message},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    except IntegrityError:
        return JsonResponse(
            {"error": "Dữ liệu lớp mở bị trống. Vui lòng thử lại."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    return JsonResponse(
        {"sections": [_open_course_section_to_dict(section) for section in created_sections]},
        status=201,
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def open_course_wishlist_review_api(request):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    action = str(payload.get("action", "")).strip()
    if action not in {"approve_open", "reject_not_open", "reopen_wishlist"}:
        return JsonResponse(
            {"error": "Hành động xét duyệt không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        subject_id = int(payload.get("subject_id", 0))
    except (TypeError, ValueError):
        subject_id = 0
    if subject_id <= 0:
        return JsonResponse(
            {"error": "Vui lòng chọn môn học."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    try:
        subject = Subject.objects.get(id=subject_id)
    except Subject.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy môn học."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )

    academic_year = _normalize_academic_year(payload.get("academic_year", ""))
    try:
        semester = int(payload.get("semester", 0) or 0)
    except (TypeError, ValueError):
        semester = 0
    if not academic_year or semester not in {1, 2, 3}:
        return JsonResponse(
            {"error": "Vui lòng chọn niên khóa và học kỳ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    cohort = str(payload.get("cohort", "")).strip().upper()
    if not cohort:
        return JsonResponse(
            {"error": "Vui lòng chọn lớp/khóa trước khi xét duyệt nguyện vọng."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if _is_open_course_past_term(academic_year, semester, cohort=cohort):
        return JsonResponse(
            {"error": "Kỳ đã kết thúc, chỉ cho phép xem dữ liệu."},
            status=403,
            json_dumps_params={"ensure_ascii": False},
        )

    wishlist_qs = SubjectRegistrationWishlist.objects.filter(
        subject=subject,
        academic_year=academic_year,
        semester=semester,
        student__class_name__iexact=cohort,
        status__in=[
            SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
            SubjectRegistrationWishlist.STATUS_APPROVED,
            SubjectRegistrationWishlist.STATUS_REJECTED,
        ],
    )
    # Fallback theo subject_code cho d? li?u h?c l?i/legacy:
    # có th? wishlist dang g?n vào Subject b?n ghi khác id (nhung cùng mã môn),
    # d?c bi?t khi môn thu?c k? CTÐT cu và dang ký l?i ? k? hi?n t?i.
    if not wishlist_qs.exists():
        normalized_subject_code = str(subject.subject_code or "").strip()
        if normalized_subject_code:
            wishlist_qs = SubjectRegistrationWishlist.objects.filter(
                subject__subject_code__iexact=normalized_subject_code,
                academic_year=academic_year,
                semester=semester,
                student__class_name__iexact=cohort,
                status__in=[
                    SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
                    SubjectRegistrationWishlist.STATUS_APPROVED,
                    SubjectRegistrationWishlist.STATUS_REJECTED,
                ],
            )
    if not wishlist_qs.exists():
        return JsonResponse(
            {"error": "Môn này chưa có dữ liệu nguyện vọng để xét duyệt."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    opened_exists = OpenCourseSection.objects.filter(
        subject__subject_code__iexact=str(subject.subject_code or "").strip(),
        academic_year=academic_year,
        semester=semester,
        cohort__iexact=cohort,
    ).exists()
    pending_qs = wishlist_qs.filter(status=SubjectRegistrationWishlist.STATUS_PENDING_REVIEW)
    approved_qs = wishlist_qs.filter(status=SubjectRegistrationWishlist.STATUS_APPROVED)
    rejected_qs = wishlist_qs.filter(status=SubjectRegistrationWishlist.STATUS_REJECTED)

    is_not_opened_state = (
        (not opened_exists)
        and rejected_qs.exists()
        and (not pending_qs.exists())
        and (not approved_qs.exists())
    )

    if action == "reopen_wishlist":
        if not is_not_opened_state:
            return JsonResponse(
                {"error": "Chỉ có thể mở lại nguyện vọng khi môn đang ở trạng thái Không mở lớp."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        now = timezone.now()
        updated = rejected_qs.update(
            status=SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
            confirmed_at=now,
            updated_at=now,
        )
        return JsonResponse(
            {
                "result": "wishlist_reopened",
                "updated_count": int(updated),
                "message": "Đã mở lại nguyện vọng cho môn học. Sinh viên có thể tiếp tục đăng ký nguyện vọng.",
            },
            json_dumps_params={"ensure_ascii": False},
        )

    if action == "approve_open":
        if opened_exists:
            return JsonResponse(
                {"error": "Môn này đã có lớp học phần chính thức."},
                status=409,
                json_dumps_params={"ensure_ascii": False},
            )

        base_review_qs = rejected_qs if is_not_opened_state else pending_qs
        base_student_count = base_review_qs.values("student_id").distinct().count()

        if base_student_count <= 0:
            return JsonResponse(
                {"error": "Không có nguyện vọng hợp lệ để duyệt mở lớp."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        group_details = payload.get("group_details", [])
        if not isinstance(group_details, list) or not group_details:
            return JsonResponse(
                {"error": "Vui lòng nhập ít nhất 1 nhóm lớp với thông tin lịch học."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        normalized_details = []
        for index, detail in enumerate(group_details):
            item = detail if isinstance(detail, dict) else {}
            room = str(item.get("room", "")).strip()
            schedule_text = str(item.get("schedule_text", "")).strip()
            try:
                capacity = int(item.get("capacity", 40))
            except (TypeError, ValueError):
                capacity = 40
            capacity = max(1, capacity)
            if not room or not schedule_text:
                return JsonResponse(
                    {"error": f"Nhóm lớp {index + 1} cần có phòng học và lịch học cụ thể."},
                    status=400,
                    json_dumps_params={"ensure_ascii": False},
                )
            normalized_details.append(
                {
                    "capacity": capacity,
                    "room": room,
                    "schedule_text": schedule_text,
                }
            )

        try:
            group_count = int(payload.get("group_count", len(normalized_details)))
        except (TypeError, ValueError):
            group_count = len(normalized_details)
        group_count = max(1, min(group_count, len(normalized_details)))
        total_declared_capacity = sum(int(item.get("capacity") or 0) for item in normalized_details[:group_count])
        if total_declared_capacity < base_student_count:
            return JsonResponse(
                {
                    "error": (
                        "Tổng sức chứa các nhóm lớp dự kiến không đủ để nhận toàn bộ sinh viên nguyện vọng. "
                        "Vui lòng tăng sức chứa hoặc tăng số nhóm lớp."
                    )
                },
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        approve_debug_context = {
            "subject_id": int(subject.id or 0),
            "subject_code": str(subject.subject_code or "").strip(),
            "subject_semester": int(subject.semester or 0),
            "wishlist_academic_year": str(academic_year or "").strip(),
            "wishlist_semester": int(semester or 0),
            "cohort": str(cohort or "").strip().upper(),
            "opened_exists": bool(opened_exists),
            "pending_count": int(pending_qs.values("student_id").distinct().count()),
            "approved_count": int(approved_qs.values("student_id").distinct().count()),
            "rejected_count": int(rejected_qs.values("student_id").distinct().count()),
            "base_student_count": int(base_student_count),
            "group_count": int(group_count),
            "total_declared_capacity": int(total_declared_capacity),
        }
        logger.info("open_course.approve_open.start %s", approve_debug_context)

        try:
            with transaction.atomic():
                sections = _create_open_course_sections_for_subject(
                    subject=subject,
                    academic_year=academic_year,
                    semester=semester,
                    cohort=cohort,
                    group_count=group_count,
                    group_details=normalized_details,
                    status=OpenCourseSection.STATUS_OPEN,
                )
                distinct_students = list(
                    base_review_qs.select_for_update()
                    .select_related("student")
                    .order_by("student__student_code", "id")
                )
                distinct_student_ids = sorted(
                    {int(item.student_id) for item in distinct_students if int(item.student_id or 0) > 0}
                )

                sections = list(
                    OpenCourseSection.objects.select_for_update()
                    .filter(id__in=[int(section.id) for section in sections])
                    .select_related("subject")
                    .order_by("class_code", "id")
                )
                capacity_left_by_section_id = {
                    int(section.id): max(int(section.capacity or 0) - int(section.enrolled_count or 0), 0)
                    for section in sections
                }

                now = timezone.now()
                base_review_qs.update(
                    status=SubjectRegistrationWishlist.STATUS_APPROVED,
                    confirmed_at=now,
                    updated_at=now,
                )

                transferred_count = 0
                skipped_count = 0
                assignment_cursor = 0
                tuition_per_credit = _resolve_current_tuition_per_credit()

                for student_id in distinct_student_ids:
                    existing_same_subject = SubjectRegistrationItem.objects.filter(
                        registration__student_id=student_id,
                        registration__academic_year=academic_year,
                        registration__semester=semester,
                        registration__status__in=[
                            SubjectRegistration.STATUS_PENDING,
                            SubjectRegistration.STATUS_CONFIRMED,
                        ],
                        status=SubjectRegistrationItem.STATUS_ACTIVE,
                        section__subject__subject_code__iexact=str(subject.subject_code or "").strip(),
                    ).exists()
                    if existing_same_subject:
                        skipped_count += 1
                        continue

                    selected_section, assignment_cursor = _assign_section_round_robin(
                        sections,
                        capacity_left_by_section_id,
                        assignment_cursor,
                    )
                    if not selected_section:
                        raise ValidationError(
                            "Không thể phân lớp cho toàn bộ sinh viên nguyện vọng. "
                            "Vui lòng tăng sức chứa hoặc số nhóm lớp rồi thử lại."
                        )

                    student_obj = Student.objects.filter(id=student_id).first()
                    if not student_obj:
                        skipped_count += 1
                        continue

                    had_active_before = SubjectRegistrationItem.objects.filter(
                        registration__student_id=student_id,
                        section=selected_section,
                        status=SubjectRegistrationItem.STATUS_ACTIVE,
                    ).exists()

                    registration = _get_or_create_confirmed_registration(
                        student_obj,
                        academic_year,
                        semester,
                        tuition_per_credit,
                    )
                    registration_item, created = SubjectRegistrationItem.objects.get_or_create(
                        registration=registration,
                        section=selected_section,
                        defaults={"status": SubjectRegistrationItem.STATUS_ACTIVE},
                    )
                    if (not created) and registration_item.status != SubjectRegistrationItem.STATUS_ACTIVE:
                        registration_item.status = SubjectRegistrationItem.STATUS_ACTIVE
                        registration_item.save(update_fields=["status", "updated_at"])

                    if (created or (not had_active_before)) and int(capacity_left_by_section_id.get(int(selected_section.id)) or 0) > 0:
                        capacity_left_by_section_id[int(selected_section.id)] = (
                            int(capacity_left_by_section_id.get(int(selected_section.id)) or 0) - 1
                        )
                        selected_section.enrolled_count = int(selected_section.enrolled_count or 0) + 1
                        selected_section.save(update_fields=["enrolled_count", "updated_at"])

                    ScoreRecord.objects.get_or_create(
                        student=student_obj,
                        section=selected_section,
                        defaults={"process_score": None, "final_exam_score": None},
                    )
                    transferred_count += 1

                # Ð?ng b? l?i si s? th?c t? ngay sau khi duy?t m? l?p t? nguy?n v?ng
                # d? dashboard admin hi?n th? dúng s? lu?ng dã dang ký.
                for selected_section in sections:
                    actual_enrolled_count = int(
                        SubjectRegistrationItem.objects.filter(
                            section=selected_section,
                            status=SubjectRegistrationItem.STATUS_ACTIVE,
                            registration__academic_year=academic_year,
                            registration__semester=semester,
                            registration__status__in=[
                                SubjectRegistration.STATUS_PENDING,
                                SubjectRegistration.STATUS_CONFIRMED,
                            ],
                        )
                        .values("registration__student_id")
                        .distinct()
                        .count()
                        or 0
                    )
                    if int(selected_section.enrolled_count or 0) != actual_enrolled_count:
                        selected_section.enrolled_count = actual_enrolled_count
                        selected_section.save(update_fields=["enrolled_count", "updated_at"])

        except ValidationError as exc:
            logger.warning(
                "open_course.approve_open.validation_error %s | error=%s",
                approve_debug_context,
                str(exc),
            )
            message = exc.messages[0] if getattr(exc, "messages", None) else "Không thể duyệt mở lớp."
            return JsonResponse(
                {"error": message},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        except Exception as exc:
            logger.exception(
                "open_course.approve_open.unexpected_error %s | error=%s",
                approve_debug_context,
                str(exc),
            )
            return JsonResponse(
                {"error": f"Duyệt mở lớp thất bại: {str(exc)}"},
                status=500,
                json_dumps_params={"ensure_ascii": False},
            )

        logger.info(
            "open_course.approve_open.success %s | transferred=%s skipped=%s",
            approve_debug_context,
            int(transferred_count),
            int(skipped_count),
        )

        return JsonResponse(
            {
                "result": "opened",
                "sections": [_open_course_section_to_dict(section) for section in sections],
                "transferred_count": int(transferred_count),
                "skipped_count": int(skipped_count),
                "message": (
                    "Đã duyệt mở lớp môn nguyện vọng cho "
                    f"{int(transferred_count)} sinh viên."
                ),
            },
            status=201,
            json_dumps_params={"ensure_ascii": False},
        )

    if opened_exists:
        return JsonResponse(
            {"error": "Môn này đã có lớp học phần chính thức, không thể chuyển sang không mở lớp."},
            status=409,
            json_dumps_params={"ensure_ascii": False},
        )

    if not pending_qs.exists():
        return JsonResponse(
            {"error": "Không có nguyện vọng chờ xét duyệt để hủy."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    now = timezone.now()
    updated = pending_qs.update(
        status=SubjectRegistrationWishlist.STATUS_REJECTED,
        confirmed_at=now,
        updated_at=now,
    )
    return JsonResponse(
        {
            "result": "not_opened",
            "updated_count": int(updated),
            "message": "Đã đánh dấu không mở lớp và hủy các nguyện vọng liên quan.",
        },
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["PUT", "DELETE"])
@login_required(login_url="webs:signin")
def open_course_section_detail_api(request, section_id):
    forbidden = _staff_only(request)
    if forbidden:
        return forbidden

    try:
        section = OpenCourseSection.objects.select_related("subject").get(id=section_id)
    except OpenCourseSection.DoesNotExist:
        return JsonResponse(
            {"error": "Không tìm thấy lớp học phần."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )

    if _is_open_course_past_term(section.academic_year, section.semester, cohort=section.cohort):
        return JsonResponse(
            {"error": "Kỳ đã kết thúc, chỉ cho phép xem dữ liệu."},
            status=403,
            json_dumps_params={"ensure_ascii": False},
        )
    registration_locked, registration_locked_reason = _is_open_course_registration_locked(
        academic_year=section.academic_year,
        semester=section.semester,
        cohort=section.cohort,
    )
    if registration_locked:
        return JsonResponse(
            {"error": registration_locked_reason},
            status=403,
            json_dumps_params={"ensure_ascii": False},
        )

    if request.method == "DELETE":
        try:
            with transaction.atomic():
                section = (
                    OpenCourseSection.objects.select_for_update()
                    .select_related("subject")
                    .get(id=section_id)
                )
                registration_items_qs = SubjectRegistrationItem.objects.select_related(
                    "registration"
                ).filter(
                    section=section,
                    status=SubjectRegistrationItem.STATUS_ACTIVE,
                )
                related_student_ids = {
                    int(item.registration.student_id)
                    for item in registration_items_qs
                    if int(getattr(item.registration, "student_id", 0) or 0) > 0
                }

                normalized_cohort = str(getattr(section, "cohort", "") or "").strip().upper()
                wishlist_filter = Q(
                    academic_year=section.academic_year,
                    semester=int(section.semester or 0),
                    status=SubjectRegistrationWishlist.STATUS_APPROVED,
                ) & Q(subject=section.subject)
                if normalized_cohort:
                    wishlist_filter &= Q(student__class_name__iexact=normalized_cohort)
                if related_student_ids:
                    wishlist_filter &= Q(student_id__in=list(related_student_ids))

                reverted_count = SubjectRegistrationWishlist.objects.filter(wishlist_filter).update(
                    status=SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
                    confirmed_at=timezone.now(),
                    updated_at=timezone.now(),
                )

                # Fallback rollback theo subject_code n?u d? li?u approved dùng Subject id khác.
                if reverted_count <= 0:
                    fallback_filter = Q(
                        academic_year=section.academic_year,
                        semester=int(section.semester or 0),
                        status=SubjectRegistrationWishlist.STATUS_APPROVED,
                        subject__subject_code__iexact=str(section.subject.subject_code or "").strip(),
                    )
                    if normalized_cohort:
                        fallback_filter &= Q(student__class_name__iexact=normalized_cohort)
                    if related_student_ids:
                        fallback_filter &= Q(student_id__in=list(related_student_ids))
                    SubjectRegistrationWishlist.objects.filter(fallback_filter).update(
                        status=SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
                        confirmed_at=timezone.now(),
                        updated_at=timezone.now(),
                    )

                section.delete()
        except OpenCourseSection.DoesNotExist:
            return JsonResponse(
                {"error": "Không tìm thấy lớp học phần."},
                status=404,
                json_dumps_params={"ensure_ascii": False},
            )

        return JsonResponse({"ok": True}, json_dumps_params={"ensure_ascii": False})

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    section.instructor_name = str(payload.get("instructor_name", section.instructor_name)).strip()
    section.room = str(payload.get("room", section.room)).strip()
    section.schedule_text = str(payload.get("schedule_text", section.schedule_text)).strip()
    try:
        capacity = int(payload.get("capacity", section.capacity))
    except (TypeError, ValueError):
        capacity = section.capacity
    section.capacity = max(1, capacity)

    status = str(payload.get("status", section.status)).strip()
    if status in dict(OpenCourseSection.STATUS_CHOICES):
        section.status = status
    section.save()
    return JsonResponse(
        {"section": _open_course_section_to_dict(section)},
        json_dumps_params={"ensure_ascii": False},
    )


# =========================================================
@login_required(login_url="webs:signin")
def open_course_management(request):
    if not request.user.is_staff:
        return redirect("webs:signin")
    return render(request, "adminpanel/open-course-management/open-course-management.html")


def _normalize_major_selection_key(value):
    text = str(value or "").strip().lower()
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", "", text)
    return text


def _major_selection_major_catalog():
    major_names = [
        "Robotics & Trí tuệ nhân tạo",
        "Khoa học dữ liệu",
        "Kỹ thuật phần mềm",
        "Thiết kế đồ họa",
        "Mạng máy tính & An toàn thông tin",
        "Hệ thống thông tin",
    ]
    key_map = {_normalize_major_selection_key(item): item for item in major_names}
    return major_names, key_map


def _resolve_major_selection_major_label(raw_major, major_names, major_key_map):
    major_key = _normalize_major_selection_key(raw_major)
    if not major_key:
        return ""
    if major_key in major_key_map:
        return str(major_key_map.get(major_key) or "")
    for mapped_key, label in major_key_map.items():
        if major_key in mapped_key or mapped_key in major_key:
            return str(label or "")
    for label in major_names:
        if _normalize_major_selection_key(label) == major_key:
            return str(label or "")
    return ""


def _is_common_subject_major_label(major_value):
    major_key = _normalize_major_selection_key(major_value)
    return major_key in {
        "monhocchung",
        "chuongtrinhchung",
    }


def _is_all_filter_value(raw_value):
    value = str(raw_value or "").strip().lower()
    return value in {
        "",
        "all",
        "tat ca",
        "tat ca chuyen nganh",
    }


def _major_selection_default_term():
    setting = _get_or_create_general_setting()
    academic_year, _year_source, _configured_year = _resolve_effective_current_academic_year(setting)
    semester = int(getattr(setting, "default_semester", 1) or 1)
    if semester not in {1, 2, 3}:
        semester = 1
    return academic_year, semester


def _major_selection_status_label_map():
    return {
        MajorSelectionPeriod.STATUS_DRAFT: "Nháp",
        MajorSelectionPeriod.STATUS_OPEN: "Đang mở đăng ký",
        MajorSelectionPeriod.STATUS_CLOSED: "Đã đóng đăng ký",
        MajorSelectionPeriod.STATUS_REVIEWING: "Đang xét",
        MajorSelectionPeriod.STATUS_PUBLISHED: "Đã công bố",
    }


def _major_selection_status_options():
    return [
        {"key": key, "label": label}
        for key, label in [
            (MajorSelectionPeriod.STATUS_DRAFT, "Nháp"),
            (MajorSelectionPeriod.STATUS_OPEN, "Đang mở đăng ký"),
            (MajorSelectionPeriod.STATUS_CLOSED, "Đã đóng đăng ký"),
            (MajorSelectionPeriod.STATUS_REVIEWING, "Đang xét"),
            (MajorSelectionPeriod.STATUS_PUBLISHED, "Đã công bố"),
        ]
    ]


def _format_major_selection_datetime(dt_value):
    if not dt_value:
        return ""
    local_value = timezone.localtime(dt_value) if timezone.is_aware(dt_value) else dt_value
    return local_value.strftime("%Y-%m-%d")


def _parse_major_selection_datetime(raw_text, end_of_day=False):
    text = str(raw_text or "").strip()
    if not text:
        return None
    try:
        parsed_date = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None
    parsed_time = time(23, 59, 59) if end_of_day else time(0, 0, 0)
    parsed = datetime.combine(parsed_date, parsed_time)
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def _resolve_major_selection_period(academic_year="", semester=0, class_name=""):
    normalized_year = _normalize_academic_year(academic_year)
    normalized_semester = int(semester or 0)
    normalized_class_name = str(class_name or "").strip().upper()
    if normalized_semester not in {1, 2, 3}:
        normalized_semester = 1
    if not normalized_year:
        normalized_year, normalized_semester = _major_selection_default_term()

    periods_qs = MajorSelectionPeriod.objects.filter(
        academic_year=normalized_year,
        semester=normalized_semester,
    )
    if normalized_class_name:
        periods_qs = periods_qs.filter(class_name__iexact=normalized_class_name)
    period = periods_qs.order_by("-updated_at", "-id").first()
    if period is not None and not normalized_class_name:
        normalized_class_name = str(getattr(period, "class_name", "") or "").strip().upper()
    return period, normalized_year, normalized_semester, normalized_class_name


def _build_major_selection_phase_config(period, academic_year, semester, class_name=""):
    status_label_map = _major_selection_status_label_map()
    return {
        "academic_year": str(academic_year or ""),
        "semester": int(semester or 1),
        "class_name": str(class_name or getattr(period, "class_name", "") or "").strip(),
        "open_time": _format_major_selection_datetime(getattr(period, "registration_open_at", None)) if period else "",
        "close_time": _format_major_selection_datetime(getattr(period, "registration_close_at", None)) if period else "",
        "status": status_label_map.get(
            str(getattr(period, "status", "") or "").strip(),
            "Nháp",
        )
        if period
        else "Nháp",
        "status_key": str(getattr(period, "status", MajorSelectionPeriod.STATUS_DRAFT) or MajorSelectionPeriod.STATUS_DRAFT),
        "gpa_min": f"{float(getattr(period, 'min_gpa', 2.0) or 2.0):.2f}" if period else "2.00",
        "credits_min": int(getattr(period, "min_credits", 70) or 70) if period else 70,
        "max_preferences": int(getattr(period, "max_preferences", 3) or 3) if period else 3,
    }


def _resolve_major_selection_action_lock_flags(period):
    if not period:
        return {
            "config_locked": False,
            "config_reason": "",
            "reopen_locked": True,
            "reopen_reason": "Không tìm thấy đợt xét để mở lại đăng ký.",
        }

    status_value = str(getattr(period, "status", "") or "").strip().lower()
    close_at = getattr(period, "registration_close_at", None)
    is_expired = False
    if close_at:
        now_local = timezone.localtime()
        close_at_local = timezone.localtime(close_at) if timezone.is_aware(close_at) else timezone.make_aware(
            close_at, timezone.get_current_timezone()
        )
        is_expired = close_at_local < now_local

    is_finalized = status_value == MajorSelectionPeriod.STATUS_PUBLISHED
    is_closed_manual = status_value == MajorSelectionPeriod.STATUS_CLOSED

    config_locked = bool(is_expired or is_closed_manual or is_finalized)
    reopen_locked = bool(is_finalized)

    if is_finalized:
        config_reason = "Đợt xét đã công bố kết quả, không thể cập nhật cấu hình."
    elif is_closed_manual:
        config_reason = "Đợt xét đã khóa, không thể cập nhật cấu hình."
    elif is_expired:
        config_reason = "Đợt xét đã quá hạn thời gian đóng đăng ký."
    else:
        config_reason = ""
    reopen_reason = (
        "Đợt xét đã công bố kết quả, không thể mở lại đăng ký."
        if reopen_locked
        else ""
    )
    return {
        "config_locked": config_locked,
        "config_reason": config_reason,
        "reopen_locked": reopen_locked,
        "reopen_reason": reopen_reason,
    }


def _build_major_selection_quota_by_major(period, major_names):
    quota_by_major = {str(name): 0 for name in major_names}
    if not period:
        return quota_by_major
    quota_rows = MajorSelectionQuota.objects.filter(period=period).only("major_name", "quota")
    for item in quota_rows:
        label = str(item.major_name or "").strip()
        if not label:
            continue
        quota_by_major[label] = int(item.quota or 0)
    return quota_by_major


def _ensure_major_selection_quota_rows(period, major_names):
    if not period:
        return
    existing_names = set(
        MajorSelectionQuota.objects.filter(period=period).values_list("major_name", flat=True)
    )
    missing_rows = []
    for major_label in major_names:
        major_name = str(major_label or "").strip()
        if not major_name or major_name in existing_names:
            continue
        missing_rows.append(
            MajorSelectionQuota(
                period=period,
                major_name=major_name,
                quota=0,
            )
        )
    if missing_rows:
        MajorSelectionQuota.objects.bulk_create(missing_rows, ignore_conflicts=True)


def _build_major_selection_preferences(
    major_names,
    major_key_map,
    academic_year,
    semester,
    max_preferences=3,
    period=None,
    class_name="",
):
    major_order = {label: idx for idx, label in enumerate(major_names)}
    preferences_by_student = {}
    major_registered_counts = Counter()
    review_status_by_student = {}
    max_preferences = max(int(max_preferences or 3), 1)

    # Ã†Â¯u tiÃƒÂªn Ã¯Â¿Â½'Ã¡Â»Âc dÃ¡Â»Â¯ liï¿½?u Ã¯Â¿Â½'Ã¯Â¿Â½fng kÃƒÂ½ nguyï¿½?n vÃ¡Â»Âng chuyÃƒÂªn ngÃƒÂ nh thÃ¡ÂºÂ­t tÃ¡Â»Â« bÃ¡ÂºÂ£ng chuyÃƒÂªn biï¿½?t.
    # Ã„ÂÃƒÂ¢y lÃƒÂ  nguÃ¯Â¿Â½"n dÃ¡Â»Â¯ liï¿½?u chÃƒÂ­nh cho admin/major-selection-management.
    preference_qs = MajorOrientationPreference.objects.all()
    if period is not None:
        preference_qs = preference_qs.filter(period=period)
    else:
        preference_qs = preference_qs.filter(
            academic_year=academic_year,
            semester=semester,
        )
    normalized_class_name = str(class_name or "").strip().upper()
    if normalized_class_name:
        preference_qs = preference_qs.filter(student__class_name__iexact=normalized_class_name)

    preference_rows = list(
        preference_qs
        .order_by("student_id", "-updated_at", "-id")
        .only("student_id", "preference_1", "preference_2", "preference_3", "review_status")
    )
    if preference_rows:
        for item in preference_rows:
            student_id = int(getattr(item, "student_id", 0) or 0)
            if student_id <= 0 or student_id in preferences_by_student:
                continue
            preferred_majors = []
            for raw_major in [
                getattr(item, "preference_1", ""),
                getattr(item, "preference_2", ""),
                getattr(item, "preference_3", ""),
            ]:
                major_label = _resolve_major_selection_major_label(raw_major, major_names, major_key_map)
                if major_label and major_label not in preferred_majors:
                    preferred_majors.append(major_label)
            preferred_majors = preferred_majors[:max_preferences]
            if not preferred_majors:
                continue
            preferences_by_student[student_id] = preferred_majors
            major_registered_counts[str(preferred_majors[0])] += 1
            status_key = str(getattr(item, "review_status", "") or "").strip().lower()
            if status_key not in {
                MajorOrientationPreference.REVIEW_STATUS_PENDING,
                MajorOrientationPreference.REVIEW_STATUS_APPROVED,
                MajorOrientationPreference.REVIEW_STATUS_REJECTED,
            }:
                status_key = MajorOrientationPreference.REVIEW_STATUS_PENDING
            review_status_by_student[student_id] = status_key
        return preferences_by_student, review_status_by_student, major_registered_counts

    # Fallback cho dÃ¡Â»Â¯ liï¿½?u legacy theo SubjectRegistrationWishlist (giÃ¡Â»Â¯ tÃ†Â°Ã†Â¡ng thÃƒÂ­ch dÃ¡Â»Â¯ liï¿½?u cÃ…Â©).
    wishlist_qs = SubjectRegistrationWishlist.objects.select_related("student", "subject").filter(
            academic_year=academic_year,
            semester=semester,
            status__in=[
                SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
                SubjectRegistrationWishlist.STATUS_APPROVED,
                SubjectRegistrationWishlist.STATUS_REJECTED,
            ],
    )
    if normalized_class_name:
        wishlist_qs = wishlist_qs.filter(student__class_name__iexact=normalized_class_name)
    wishlists = list(wishlist_qs.order_by("student_id", "-updated_at", "-id"))

    major_counter_by_student = defaultdict(Counter)
    statuses_by_student = defaultdict(list)
    for item in wishlists:
        student_id = int(getattr(item, "student_id", 0) or 0)
        if student_id <= 0:
            continue
        major_label = _resolve_major_selection_major_label(
            getattr(getattr(item, "subject", None), "major", ""),
            major_names,
            major_key_map,
        )
        if not major_label:
            continue
        major_counter_by_student[student_id][major_label] += 1
        statuses_by_student[student_id].append(str(item.status or "").strip().lower())

    for student_id, major_counter in major_counter_by_student.items():
        sorted_preferences = sorted(
            major_counter.items(),
            key=lambda pair: (-int(pair[1] or 0), int(major_order.get(pair[0], 999))),
        )
        preferred_majors = [str(name) for name, _count in sorted_preferences[:max_preferences] if str(name or "").strip()]
        if not preferred_majors:
            continue
        preferences_by_student[student_id] = preferred_majors
        major_registered_counts[str(preferred_majors[0])] += 1

        statuses = statuses_by_student.get(student_id) or []
        if SubjectRegistrationWishlist.STATUS_PENDING_REVIEW in statuses:
            review_status_by_student[student_id] = "pending"
        elif SubjectRegistrationWishlist.STATUS_APPROVED in statuses:
            review_status_by_student[student_id] = "approved"
        elif SubjectRegistrationWishlist.STATUS_REJECTED in statuses:
            review_status_by_student[student_id] = "rejected"
        else:
            review_status_by_student[student_id] = "pending"

    return preferences_by_student, review_status_by_student, major_registered_counts


def _build_major_selection_auto_assign_result(period, major_names, major_key_map):
    approved_preferences = list(
        MajorOrientationPreference.objects.select_related("student")
        .filter(
            period=period,
            review_status=MajorOrientationPreference.REVIEW_STATUS_APPROVED,
        )
        .order_by("-student__cumulative_gpa", "student__student_code", "student_id", "id")
    )
    if not approved_preferences:
        return {
            "has_approved_profiles": False,
            "assignments": [],
            "assigned_count": 0,
            "unassigned_count": 0,
        }

    quota_by_major = _build_major_selection_quota_by_major(period, major_names)
    assigned_counter = defaultdict(int)
    assignments = []
    assigned_count = 0
    unassigned_count = 0

    for item in approved_preferences:
        student = getattr(item, "student", None)
        if not student:
            unassigned_count += 1
            continue

        nv1 = _resolve_major_selection_major_label(
            getattr(item, "preference_1", ""),
            major_names,
            major_key_map,
        )
        nv2 = _resolve_major_selection_major_label(
            getattr(item, "preference_2", ""),
            major_names,
            major_key_map,
        )

        assigned_major = ""
        for preferred_major in [nv1, nv2]:
            if not preferred_major:
                continue
            current_quota = int(quota_by_major.get(preferred_major, 0) or 0)
            if current_quota <= 0:
                continue
            if int(assigned_counter.get(preferred_major, 0)) >= current_quota:
                continue
            assigned_major = preferred_major
            assigned_counter[preferred_major] += 1
            break

        if assigned_major:
            assignments.append((student, assigned_major))
            assigned_count += 1
        else:
            unassigned_count += 1

    return {
        "has_approved_profiles": True,
        "assignments": assignments,
        "assigned_count": assigned_count,
        "unassigned_count": unassigned_count,
    }


def _build_major_selection_assignment_state(period, major_names, major_key_map):
    approved_total = int(
        MajorOrientationPreference.objects.filter(
            period=period,
            review_status=MajorOrientationPreference.REVIEW_STATUS_APPROVED,
        ).count()
        or 0
    )
    if approved_total <= 0:
        return {
            "approved_total": 0,
            "approved_unassigned_count": 0,
            "assigned_count": 0,
        }

    # Chï¿½? coi lÃƒÂ  "Ã¯Â¿Â½'ÃƒÂ£ phÃƒÂ¢n ngÃƒÂ nh" sau khi Ã¯Â¿Â½'Ã¡Â»Â£t xÃƒÂ©t Ã¯Â¿Â½'ÃƒÂ£ chÃ¡ÂºÂ¡y phÃƒÂ¢n ngÃƒÂ nh (reviewing/published).
    # TrÃ†Â°Ã¯Â¿Â½>c Ã¯Â¿Â½'ÃƒÂ³, dÃƒÂ¹ cÃƒÂ³ thÃ¯Â¿Â½f tÃƒÂ­nh preview ra kÃ¡ÂºÂ¿t quÃ¡ÂºÂ£, vÃ¡ÂºÂ«n phÃ¡ÂºÂ£i cho phÃƒÂ©p bÃ¡ÂºÂ¥m "PhÃƒÂ¢n ngÃƒÂ nh".
    status_key = str(getattr(period, "status", "") or "").strip().lower()
    if status_key in {MajorSelectionPeriod.STATUS_REVIEWING, MajorSelectionPeriod.STATUS_PUBLISHED}:
        assign_result = _build_major_selection_auto_assign_result(
            period,
            major_names,
            major_key_map,
        )
        assigned_count = int(assign_result.get("assigned_count") or 0)
        approved_unassigned_count = max(approved_total - assigned_count, 0)
    else:
        assigned_count = 0
        approved_unassigned_count = int(approved_total)

    return {
        "approved_total": int(approved_total),
        "approved_unassigned_count": int(approved_unassigned_count),
        "assigned_count": int(assigned_count),
    }


@login_required(login_url="webs:signin")
def major_selection_management(request):
    if not request.user.is_staff:
        return redirect("webs:signin")

    major_names, major_key_map = _major_selection_major_catalog()
    class_options = sorted(
        {
            str(value or "").strip().upper()
            for value in (
                list(
                    Student.objects.exclude(account_status=Student.ACCOUNT_STATUS_LOCKED).values_list(
                        "class_name", flat=True
                    )
                )
                + list(MajorSelectionPeriod.objects.values_list("class_name", flat=True))
            )
            if str(value or "").strip()
        }
    )

    fallback_year, fallback_semester = _major_selection_default_term()
    raw_query_academic_year = str(request.GET.get("academic_year", "") or "").strip()
    raw_query_semester = str(request.GET.get("semester", "") or "").strip()
    raw_query_class_name = str(request.GET.get("class_name", "") or "").strip().upper()
    has_explicit_query_filter = bool(raw_query_academic_year or raw_query_semester or raw_query_class_name)

    selected_academic_year = _normalize_academic_year(raw_query_academic_year or fallback_year)
    selected_semester = int(raw_query_semester) if raw_query_semester.isdigit() else int(fallback_semester)
    if selected_semester not in {1, 2, 3}:
        selected_semester = int(fallback_semester)
    selected_class_name = raw_query_class_name
    if not selected_class_name and len(class_options) == 1:
        selected_class_name = class_options[0]
    if selected_class_name and class_options and selected_class_name not in class_options:
        selected_class_name = class_options[0]
    registration_tab_key = str(request.GET.get("registration_tab", "all") or "all").strip().lower()
    if registration_tab_key not in {"all", "pending", "approved", "assigned"}:
        registration_tab_key = "all"

    period = None
    if has_explicit_query_filter:
        period, selected_academic_year, selected_semester, selected_class_name = _resolve_major_selection_period(
            selected_academic_year,
            selected_semester,
            selected_class_name,
        )
    else:
        # Không có filter c? th?: uu tiên c?u hình dã luu g?n nh?t trong DB.
        latest_period = MajorSelectionPeriod.objects.order_by("-updated_at", "-id").first()
        if latest_period is not None:
            selected_academic_year = _normalize_academic_year(getattr(latest_period, "academic_year", "")) or fallback_year
            try:
                selected_semester = int(getattr(latest_period, "semester", 0) or 0)
            except (TypeError, ValueError):
                selected_semester = int(fallback_semester)
            if selected_semester not in {1, 2, 3}:
                selected_semester = int(fallback_semester)
            selected_class_name = str(getattr(latest_period, "class_name", "") or "").strip().upper()
            period = latest_period
        else:
            period, selected_academic_year, selected_semester, selected_class_name = _resolve_major_selection_period(
                selected_academic_year,
                selected_semester,
                selected_class_name,
            )
    _ensure_major_selection_quota_rows(period, major_names)

    form_values = {
        "academic_year": selected_academic_year,
        "semester": selected_semester,
        "class_name": selected_class_name,
        "registration_open_at": _format_major_selection_datetime(getattr(period, "registration_open_at", None))
        if period
        else "",
        "registration_close_at": _format_major_selection_datetime(getattr(period, "registration_close_at", None))
        if period
        else "",
        "min_gpa": f"{float(getattr(period, 'min_gpa', 2.0) or 2.0):.2f}" if period else "2.00",
        "min_credits": int(getattr(period, "min_credits", 70) or 70) if period else 70,
        "max_preferences": int(getattr(period, "max_preferences", 3) or 3) if period else 3,
        "status": str(getattr(period, "status", MajorSelectionPeriod.STATUS_DRAFT) or MajorSelectionPeriod.STATUS_DRAFT),
    }
    form_errors = []
    save_success = str(request.GET.get("saved", "")).strip() == "1"
    selection_preview_success = str(request.GET.get("selection_preview", "")).strip() == "1"
    selection_run_success = str(request.GET.get("selection_run", "")).strip() == "1"
    selection_publish_success = str(request.GET.get("selection_published", "")).strip() == "1"
    selection_reopen_success = str(request.GET.get("selection_reopened", "")).strip() == "1"
    selection_close_success = str(request.GET.get("selection_closed", "")).strip() == "1"
    review_error_code = str(request.GET.get("review_error", "")).strip()
    review_error_message = {
        "no_period": "Không tìm thấy đợt xét để cập nhật trạng thái hồ sơ.",
        "invalid_student": "Mã sinh viên không hợp lệ.",
        "not_found": "Không tìm thấy hồ sơ đăng ký nguyện vọng của sinh viên trong đợt xét này.",
        "invalid_action": "Hành động cập nhật trạng thái không hợp lệ.",
        "period_published": "Đợt xét đã công bố kết quả, không thể cập nhật trạng thái duyệt hồ sơ.",
    }.get(review_error_code, "")
    auto_assign_success = str(request.GET.get("auto_assign", "")).strip() == "1"
    auto_assign_assigned = int(request.GET.get("auto_assign_assigned", 0) or 0)
    auto_assign_unassigned = int(request.GET.get("auto_assign_unassigned", 0) or 0)
    auto_assign_error_code = str(request.GET.get("auto_assign_error", "")).strip()
    auto_assign_error_message = {
        "no_period": "Không tìm thấy đợt xét để phân ngành tự động.",
        "no_approved_profiles": "Chưa có hồ sơ nào ở trạng thái đã duyệt để phân ngành.",
        "already_assigned": "Không còn hồ sơ đã duyệt cần phân ngành.",
    }.get(auto_assign_error_code, "")
    selection_error_code = str(request.GET.get("selection_error", "")).strip()
    selection_error_message = {
        "no_period": "Không tìm thấy đợt xét để thực hiện thao tác.",
        "no_assigned_profiles": "Cần phân ngành trước khi công bố kết quả.",
        "already_published": "Không có kết quả mới cần công bố.",
        "no_new_results_to_publish": "Không có kết quả mới cần công bố.",
        "period_locked": "Đợt xét đã công bố kết quả, không thể mở lại đăng ký.",
        "reopen_requires_new_close": "Vui lòng cập nhật thời gian đóng đăng ký mới trước khi mở lại.",
        "invalid_action": "Thao tác xét phân ngành không hợp lệ.",
    }.get(selection_error_code, "")

    def _is_json_expected():
        accept_header = str(request.headers.get("Accept", "") or "").lower()
        requested_with = str(request.headers.get("X-Requested-With", "") or "").lower()
        return ("application/json" in accept_header) or (requested_with == "xmlhttprequest")

    def _action_error_response(error_code, message, action_academic_year, action_semester, action_class_name, query_key):
        if _is_json_expected():
            return JsonResponse(
                {"success": False, "message": message},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        return redirect(
            f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&{query_key}={error_code}"
        )

    if request.method == "POST":
        assignment_action = str(request.POST.get("assignment_action", "")).strip().lower()
        if assignment_action == "auto_assign":
            action_academic_year = _normalize_academic_year(
                request.POST.get("academic_year", selected_academic_year)
            ) or selected_academic_year
            action_semester_raw = str(request.POST.get("semester", selected_semester)).strip()
            action_semester = int(action_semester_raw) if action_semester_raw.isdigit() else selected_semester
            if action_semester not in {1, 2, 3}:
                action_semester = selected_semester
            action_class_name = str(request.POST.get("class_name", selected_class_name) or "").strip().upper()
            action_period, action_academic_year, action_semester, action_class_name = _resolve_major_selection_period(
                action_academic_year,
                action_semester,
                action_class_name,
            )
            if not action_period:
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&auto_assign_error=no_period"
                )

            assignment_state = _build_major_selection_assignment_state(
                action_period,
                major_names,
                major_key_map,
            )
            if int(assignment_state.get("approved_total") or 0) <= 0:
                return _action_error_response(
                    "no_approved_profiles",
                    "Chưa có hồ sơ nào ở trạng thái đã duyệt để phân ngành.",
                    action_academic_year,
                    action_semester,
                    "auto_assign_error",
                )
            if int(assignment_state.get("approved_unassigned_count") or 0) <= 0:
                    return _action_error_response(
                        "already_assigned",
                        "Không còn hồ sơ đã duyệt cần phân ngành.",
                        action_academic_year,
                        action_semester,
                        action_class_name,
                        "auto_assign_error",
                    )

            assign_result = _build_major_selection_auto_assign_result(
                action_period,
                major_names,
                major_key_map,
            )
            if not bool(assign_result.get("has_approved_profiles")):
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&auto_assign_error=no_approved_profiles"
                )

            assigned_count = int(assign_result.get("assigned_count") or 0)
            unassigned_count = int(assign_result.get("unassigned_count") or 0)
            if (
                assigned_count > 0
                and str(getattr(action_period, "status", "") or "").strip() != MajorSelectionPeriod.STATUS_REVIEWING
            ):
                action_period.status = MajorSelectionPeriod.STATUS_REVIEWING
                action_period.save(update_fields=["status", "updated_at"])

            return redirect(
                f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&auto_assign=1&auto_assign_assigned={assigned_count}&auto_assign_unassigned={unassigned_count}"
            )

        review_action = str(request.POST.get("review_action", "")).strip().lower()
        if review_action:
            action_academic_year = _normalize_academic_year(
                request.POST.get("academic_year", selected_academic_year)
            ) or selected_academic_year
            action_semester_raw = str(request.POST.get("semester", selected_semester)).strip()
            action_semester = int(action_semester_raw) if action_semester_raw.isdigit() else selected_semester
            if action_semester not in {1, 2, 3}:
                action_semester = selected_semester
            action_class_name = str(request.POST.get("class_name", selected_class_name) or "").strip().upper()
            action_period, action_academic_year, action_semester, action_class_name = _resolve_major_selection_period(
                action_academic_year,
                action_semester,
                action_class_name,
            )
            if not action_period:
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&review_error=no_period"
                )
            if str(getattr(action_period, "status", "") or "").strip().lower() == MajorSelectionPeriod.STATUS_PUBLISHED:
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&review_error=period_published"
                )

            student_id_raw = str(request.POST.get("student_id", "")).strip()
            student_id = int(student_id_raw) if student_id_raw.isdigit() else 0
            if student_id <= 0:
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&review_error=invalid_student"
                )

            status_by_action = {
                "mark_pending": MajorOrientationPreference.REVIEW_STATUS_PENDING,
                "mark_approved": MajorOrientationPreference.REVIEW_STATUS_APPROVED,
                "mark_rejected": MajorOrientationPreference.REVIEW_STATUS_REJECTED,
            }
            next_status = status_by_action.get(review_action)
            if not next_status:
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&review_error=invalid_action"
                )

            preference_row = (
                MajorOrientationPreference.objects.filter(
                    period=action_period,
                    student_id=student_id,
                )
                .order_by("-updated_at", "-id")
                .first()
            )
            if not preference_row:
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&review_error=not_found"
                )

            if str(preference_row.review_status or "") != str(next_status):
                preference_row.review_status = next_status
                preference_row.save(update_fields=["review_status", "updated_at"])

            return redirect(
                f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}"
            )

        selection_action = str(request.POST.get("selection_action", "")).strip().lower()
        if selection_action:
            action_academic_year = _normalize_academic_year(
                request.POST.get("academic_year", selected_academic_year)
            ) or selected_academic_year
            action_semester_raw = str(request.POST.get("semester", selected_semester)).strip()
            action_semester = int(action_semester_raw) if action_semester_raw.isdigit() else selected_semester
            if action_semester not in {1, 2, 3}:
                action_semester = selected_semester
            action_class_name = str(request.POST.get("class_name", selected_class_name) or "").strip().upper()
            action_period, action_academic_year, action_semester, action_class_name = _resolve_major_selection_period(
                action_academic_year,
                action_semester,
                action_class_name,
            )

            if not action_period:
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&selection_error=no_period"
                )
            period_lock_flags = _resolve_major_selection_action_lock_flags(action_period)
            if selection_action == "preview":
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&selection_preview=1"
                )
            elif selection_action == "run":
                if str(getattr(action_period, "status", "") or "").strip() != MajorSelectionPeriod.STATUS_PUBLISHED:
                    action_period.status = MajorSelectionPeriod.STATUS_REVIEWING
                    action_period.save(update_fields=["status", "updated_at"])
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&selection_run=1"
                )
            elif selection_action == "publish":
                assignment_state = _build_major_selection_assignment_state(
                    action_period,
                    major_names,
                    major_key_map,
                )
                if int(assignment_state.get("assigned_count") or 0) <= 0:
                    return _action_error_response(
                        "no_new_results_to_publish",
                        "Không có kết quả mới cần công bố.",
                        action_academic_year,
                        action_semester,
                        action_class_name,
                        "selection_error",
                    )
                if str(getattr(action_period, "status", "") or "").strip() == MajorSelectionPeriod.STATUS_PUBLISHED:
                    return _action_error_response(
                        "no_new_results_to_publish",
                        "Không có kết quả mới cần công bố.",
                        action_academic_year,
                        action_semester,
                        action_class_name,
                        "selection_error",
                    )
                assign_result = _build_major_selection_auto_assign_result(
                    action_period,
                    major_names,
                    major_key_map,
                )
                with transaction.atomic():
                    for student, assigned_major in assign_result.get("assignments") or []:
                        previous_major = str(getattr(student, "major", "") or "").strip()
                        next_major = str(assigned_major or "").strip()
                        MajorSelectionPublishedMajorSnapshot.objects.update_or_create(
                            period=action_period,
                            student=student,
                            defaults={"previous_major": previous_major, "published_major": next_major},
                        )
                        if previous_major != next_major:
                            student.major = assigned_major
                            student.save(update_fields=["major"])
                action_period.status = MajorSelectionPeriod.STATUS_PUBLISHED
                action_period.save(update_fields=["status", "updated_at"])
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&selection_published=1"
                )
            elif selection_action == "reopen":
                if bool(period_lock_flags.get("reopen_locked")):
                    return _action_error_response(
                        "period_locked",
                        "Đợt xét đã công bố kết quả, không thể mở lại đăng ký.",
                        action_academic_year,
                        action_semester,
                        action_class_name,
                        "selection_error",
                    )
                close_at = getattr(action_period, "registration_close_at", None)
                now_local = timezone.localtime()
                is_expired = False
                if close_at:
                    close_at_local = (
                        timezone.localtime(close_at)
                        if timezone.is_aware(close_at)
                        else timezone.make_aware(close_at, timezone.get_current_timezone())
                    )
                    is_expired = close_at_local < now_local
                if is_expired:
                    raw_reopen_close_at = str(request.POST.get("registration_close_at", "")).strip()
                    parsed_reopen_close_at = _parse_major_selection_datetime(raw_reopen_close_at, end_of_day=True)
                    parsed_reopen_close_local = None
                    if parsed_reopen_close_at:
                        parsed_reopen_close_local = (
                            timezone.localtime(parsed_reopen_close_at)
                            if timezone.is_aware(parsed_reopen_close_at)
                            else timezone.make_aware(
                                parsed_reopen_close_at, timezone.get_current_timezone()
                            )
                        )
                    if (not parsed_reopen_close_local) or parsed_reopen_close_local <= now_local:
                        return _action_error_response(
                            "reopen_requires_new_close",
                            "Vui lòng cập nhật thời gian đóng đăng ký mới trước khi mở lại.",
                            action_academic_year,
                            action_semester,
                            action_class_name,
                            "selection_error",
                        )
                with transaction.atomic():
                    snapshots = list(
                        MajorSelectionPublishedMajorSnapshot.objects.select_related("student")
                        .filter(period=action_period)
                        .only("student_id", "published_major", "student__major")
                    )
                    for snapshot in snapshots:
                        student = getattr(snapshot, "student", None)
                        if not student:
                            continue
                        published_major = str(getattr(snapshot, "published_major", "") or "").strip()
                        if not published_major:
                            continue
                        current_major = str(getattr(student, "major", "") or "").strip()
                        if current_major != published_major:
                            student.major = published_major
                            student.save(update_fields=["major"])

                    update_fields = ["status", "updated_at"]
                    if is_expired:
                        action_period.registration_close_at = parsed_reopen_close_local
                        update_fields.append("registration_close_at")
                    action_period.status = MajorSelectionPeriod.STATUS_OPEN
                    action_period.save(update_fields=update_fields)
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&selection_reopened=1"
                )
            elif selection_action == "close":
                action_period.status = MajorSelectionPeriod.STATUS_CLOSED
                action_period.save(update_fields=["status", "updated_at"])
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&selection_closed=1"
                )
            else:
                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={action_academic_year}&semester={action_semester}&class_name={action_class_name}&selection_error=invalid_action"
                )

        posted_academic_year = _normalize_academic_year(request.POST.get("academic_year", ""))
        if not posted_academic_year:
            posted_academic_year = selected_academic_year

        posted_semester_raw = str(request.POST.get("semester", "")).strip()
        posted_semester = int(posted_semester_raw) if posted_semester_raw.isdigit() else selected_semester
        if posted_semester not in {1, 2, 3}:
            posted_semester = selected_semester
        posted_class_name = str(request.POST.get("class_name", selected_class_name) or "").strip().upper()
        if not posted_class_name and selected_class_name:
            posted_class_name = selected_class_name

        raw_open_at = str(request.POST.get("registration_open_at", "")).strip()
        raw_close_at = str(request.POST.get("registration_close_at", "")).strip()
        parsed_open_at = _parse_major_selection_datetime(raw_open_at, end_of_day=False)
        parsed_close_at = _parse_major_selection_datetime(raw_close_at, end_of_day=True)

        if raw_open_at and not parsed_open_at:
            form_errors.append("Thời gian mở đăng ký không hợp lệ. Định dạng đúng: yyyy-mm-dd.")
        if raw_close_at and not parsed_close_at:
            form_errors.append("Thời gian đóng đăng ký không hợp lệ. Định dạng đúng: yyyy-mm-dd.")

        existing_period = (
            MajorSelectionPeriod.objects.filter(
                academic_year=posted_academic_year,
                semester=posted_semester,
                class_name__iexact=posted_class_name,
            )
            .order_by("-updated_at", "-id")
            .first()
        )
        preserved_status = (
            str(getattr(existing_period, "status", "") or "").strip()
            if existing_period
            else str(MajorSelectionPeriod.STATUS_DRAFT)
        )
        existing_period_lock_flags = _resolve_major_selection_action_lock_flags(existing_period)
        preserved_max_preferences = (
            int(getattr(existing_period, "max_preferences", 3) or 3)
            if existing_period
            else int(getattr(period, "max_preferences", 3) or 3)
        )
        if preserved_max_preferences <= 0:
            preserved_max_preferences = 3
        post_form_data = {
            "academic_year": posted_academic_year,
            "semester": posted_semester,
            "class_name": posted_class_name,
            "registration_open_at": parsed_open_at,
            "registration_close_at": parsed_close_at,
            "min_gpa": request.POST.get("min_gpa", ""),
            "min_credits": request.POST.get("min_credits", ""),
            # UI Ã¯Â¿Â½'ÃƒÂ£ gÃ¡Â»Â¡ input "SÃ¯Â¿Â½' nguyï¿½?n vÃ¡Â»Âng cho phÃƒÂ©p"; giÃ¡Â»Â¯ nguyÃƒÂªn cÃ¡ÂºÂ¥u hÃƒÂ¬nh hiï¿½?n cÃƒÂ³.
            "max_preferences": preserved_max_preferences,
            # UI Ã¯Â¿Â½'ÃƒÂ£ gÃ¡Â»Â¡ input "TrÃ¡ÂºÂ¡ng thÃƒÂ¡i Ã¯Â¿Â½'Ã¡Â»Â£t xÃƒÂ©t"; giÃ¡Â»Â¯ nguyÃƒÂªn trÃ¡ÂºÂ¡ng thÃƒÂ¡i hiï¿½?n cÃƒÂ³ khi update.
            "status": preserved_status or MajorSelectionPeriod.STATUS_DRAFT,
        }
        period_form = MajorSelectionPeriodForm(data=post_form_data, instance=existing_period)
        if bool(existing_period_lock_flags.get("config_locked")):
            form_errors.append(
                str(existing_period_lock_flags.get("config_reason") or "Đợt xét đã hết hạn hoặc đã khóa, không thể cập nhật cấu hình.")
            )
        if not form_errors and period_form.is_valid():
            posted_quota_by_major = {}
            invalid_quota_major = ""
            for major_label in major_names:
                major_key = _normalize_major_selection_key(major_label)
                quota_field_name = f"quota_{major_key}"
                quota_raw = str(request.POST.get(quota_field_name, "")).strip()
                if not quota_raw:
                    quota_value = 0
                else:
                    quota_value = int(quota_raw) if quota_raw.isdigit() else -1
                if quota_value < 0:
                    invalid_quota_major = major_label
                    break
                posted_quota_by_major[major_label] = quota_value

            if not invalid_quota_major:
                with transaction.atomic():
                    period = period_form.save(commit=False)
                    period.academic_year = posted_academic_year
                    period.semester = posted_semester
                    period.class_name = posted_class_name
                    period.save()

                    existing_rows = {
                        str(item.major_name): item
                        for item in MajorSelectionQuota.objects.filter(period=period)
                    }
                    for major_label in major_names:
                        quota_value = int(posted_quota_by_major.get(major_label) or 0)
                        row = existing_rows.get(major_label)
                        if row:
                            if int(row.quota or 0) != quota_value:
                                row.quota = quota_value
                                row.save(update_fields=["quota", "updated_at"])
                        else:
                            MajorSelectionQuota.objects.create(
                                period=period,
                                major_name=major_label,
                                quota=quota_value,
                            )
                    MajorSelectionQuota.objects.filter(period=period).exclude(major_name__in=major_names).delete()
                    _ensure_major_selection_quota_rows(period, major_names)

                return redirect(
                    f"{reverse('adminpanel:major-selection-management')}?academic_year={posted_academic_year}&semester={posted_semester}&class_name={posted_class_name}&saved=1"
                )

            form_errors = [f"Chỉ tiêu của ngành '{invalid_quota_major}' không hợp lệ."]

        if not form_errors:
            form_errors = [str(error) for _field, errors in period_form.errors.items() for error in errors]
        form_values = {
            "academic_year": posted_academic_year,
            "semester": posted_semester,
            "class_name": posted_class_name,
            "registration_open_at": str(request.POST.get("registration_open_at", "")).strip(),
            "registration_close_at": str(request.POST.get("registration_close_at", "")).strip(),
            "min_gpa": str(request.POST.get("min_gpa", "")).strip() or "2.00",
            "min_credits": str(request.POST.get("min_credits", "")).strip() or "70",
            "max_preferences": str(request.POST.get("max_preferences", "")).strip() or "3",
            "status": str(getattr(existing_period, "status", MajorSelectionPeriod.STATUS_DRAFT) or MajorSelectionPeriod.STATUS_DRAFT),
        }
        selected_academic_year = posted_academic_year
        selected_semester = posted_semester
        selected_class_name = posted_class_name
        period = (
            MajorSelectionPeriod.objects.filter(
                academic_year=selected_academic_year,
                semester=selected_semester,
                class_name__iexact=selected_class_name,
            )
            .order_by("-updated_at", "-id")
            .first()
        )

    phase_config = _build_major_selection_phase_config(
        period,
        selected_academic_year,
        selected_semester,
        selected_class_name,
    )
    period_lock_flags = _resolve_major_selection_action_lock_flags(period)
    config_locked = bool(period_lock_flags.get("config_locked"))
    config_locked_reason = str(period_lock_flags.get("config_reason") or "").strip()
    reopen_locked = bool(period_lock_flags.get("reopen_locked"))
    reopen_locked_reason = str(period_lock_flags.get("reopen_reason") or "").strip()
    phase_status_key = str(phase_config.get("status_key") or "").strip()
    is_results_published = phase_status_key == MajorSelectionPeriod.STATUS_PUBLISHED
    use_virtual_assignment = phase_status_key in {MajorSelectionPeriod.STATUS_REVIEWING, MajorSelectionPeriod.STATUS_PUBLISHED}
    max_preferences_for_term = int(phase_config.get("max_preferences") or 3)
    if max_preferences_for_term <= 0:
        max_preferences_for_term = 3

    preferences_by_student, review_status_by_student, registered_major_counts = _build_major_selection_preferences(
        major_names,
        major_key_map,
        selected_academic_year,
        selected_semester,
        max_preferences=max_preferences_for_term,
        period=period,
        class_name=selected_class_name,
    )
    quota_by_major = _build_major_selection_quota_by_major(period, major_names)
    capacity_rows = []
    for major_label in major_names:
        capacity_rows.append(
            {
                "major": major_label,
                "major_key": _normalize_major_selection_key(major_label),
                "quota": int(quota_by_major.get(major_label, 0) or 0),
                "registered": int(registered_major_counts.get(major_label) or 0),
            }
        )
    over_quota_count = 0
    for row in capacity_rows:
        quota = int(row.get("quota") or 0)
        registered = int(row.get("registered") or 0)
        ratio = (registered / quota) if quota > 0 else 0
        row["ratio_percent"] = round(ratio * 100, 1) if quota > 0 else 0
        if quota <= 0:
            row["status_label"] = "Chưa cấu hình"
            row["status_badge_class"] = "bg-slate-100 text-slate-700 dark:bg-slate-800/60 dark:text-slate-300"
        elif ratio > 1:
            row["status_label"] = "Vượt mức"
            row["status_badge_class"] = "bg-red-200 text-red-800 dark:bg-red-900/50 dark:text-red-200"
            over_quota_count += 1
        elif ratio == 1:
            row["status_label"] = "Đã đầy"
            row["status_badge_class"] = "bg-rose-100 text-rose-700 dark:bg-rose-900/30 dark:text-rose-300"
        elif ratio >= 0.8:
            row["status_label"] = "Gần đầy"
            row["status_badge_class"] = "bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300"
        else:
            row["status_label"] = "Còn chỗ"
            row["status_badge_class"] = "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300"

    student_ids_with_preferences = sorted(int(item) for item in preferences_by_student.keys() if int(item) > 0)
    virtual_assigned_major_by_student = {}
    if period and use_virtual_assignment:
        preview_assign_result = _build_major_selection_auto_assign_result(
            period,
            major_names,
            major_key_map,
        )
        for student_obj, assigned_major in preview_assign_result.get("assignments") or []:
            student_id = int(getattr(student_obj, "id", 0) or 0)
            major_label = str(assigned_major or "").strip()
            if student_id > 0 and major_label:
                virtual_assigned_major_by_student[student_id] = major_label

    students = []
    if student_ids_with_preferences:
        students = list(
            Student.objects.exclude(account_status=Student.ACCOUNT_STATUS_LOCKED)
            .filter(id__in=student_ids_with_preferences)
            .order_by("student_code")
            .only("id", "student_code", "full_name", "major", "cumulative_gpa", "earned_credits")
        )
    registration_rows = []
    ai_rows = []
    status_cycle = [
        {
            "label": "Chờ duyệt",
            "badge_class": "bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300",
            "dot_class": "bg-amber-500",
            "key": "pending",
        },
        {
            "label": "Đã duyệt",
            "badge_class": "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300",
            "dot_class": "bg-emerald-500",
            "key": "approved",
        },
        {
            "label": "Từ chối",
            "badge_class": "bg-rose-100 text-rose-700 dark:bg-rose-900/30 dark:text-rose-300",
            "dot_class": "bg-rose-500",
            "key": "rejected",
        },
        {
            "label": "Đã phân ngành",
            "badge_class": "bg-indigo-100 text-indigo-700 dark:bg-indigo-900/30 dark:text-indigo-300",
            "dot_class": "bg-indigo-500",
            "key": "assigned",
        },
    ]
    for student in students:
        student_id = int(getattr(student, "id", 0) or 0)
        preferences = list(preferences_by_student.get(student_id) or [])

        if not preferences:
            continue

        nv1 = str(preferences[0]) if len(preferences) > 0 else "--"
        nv2 = str(preferences[1]) if len(preferences) > 1 else "--"
        nv3 = str(preferences[2]) if len(preferences) > 2 else "--"
        gpa_value = float(getattr(student, "cumulative_gpa", 0) or 0)
        credits_value = int(getattr(student, "earned_credits", 0) or 0)
        gpa_threshold = float(phase_config.get("gpa_min") or 2.0)
        credits_threshold = int(phase_config.get("credits_min") or 70)
        eligible = (gpa_value >= gpa_threshold) and (credits_value >= credits_threshold)

        official_major = _resolve_major_selection_major_label(getattr(student, "major", ""), major_names, major_key_map)
        virtual_assigned_major = str(virtual_assigned_major_by_student.get(student_id) or "").strip()
        assigned_major = official_major if is_results_published else virtual_assigned_major
        assigned_preference = "--"
        if assigned_major and assigned_major == nv1:
            assigned_preference = "NV1"
        elif assigned_major and assigned_major == nv2:
            assigned_preference = "NV2"
        elif assigned_major and assigned_major == nv3:
            assigned_preference = "NV3"

        if gpa_value >= 3.6:
            gpa_badge_class = "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300"
        elif gpa_value >= 2.8:
            gpa_badge_class = "bg-blue-100 text-blue-700 dark:bg-blue-900/30 dark:text-blue-300"
        else:
            gpa_badge_class = "bg-rose-100 text-rose-700 dark:bg-rose-900/30 dark:text-rose-300"
        status_key = str(review_status_by_student.get(student_id) or "pending")
        if status_key == MajorOrientationPreference.REVIEW_STATUS_APPROVED and assigned_preference in {"NV1", "NV2", "NV3"}:
            status_key = "assigned"
        review_status = next((item for item in status_cycle if item["key"] == status_key), status_cycle[0])

        registration_rows.append(
            {
                "student_id": student_id,
                "student_code": student.student_code,
                "full_name": student.full_name,
                "gpa": f"{gpa_value:.2f}",
                "gpa_badge_class": gpa_badge_class,
                "earned_credits": credits_value,
                "nv1": nv1,
                "nv2": nv2,
                "nv3": nv3,
                "eligible_label": "Đủ điều kiện" if eligible else "Chưa đủ điều kiện",
                "assigned_major": assigned_major or "",
                "assigned_preference": assigned_preference,
                "review_status_label": review_status["label"],
                "review_status_badge_class": review_status["badge_class"],
                "review_status_dot_class": review_status["dot_class"],
                "review_status_key": review_status["key"],
            }
        )
        fit_percent = max(
            60,
            min(
                98,
                int(round((gpa_value / 4.0) * 65 + (min(max(credits_value, 0), 120) / 120) * 35)),
            ),
        )
        ai_rows.append(
            {
                "student_code": student.student_code,
                "full_name": student.full_name,
                "top_major": nv1,
                "fit_percent": fit_percent,
                "reason": (
                    "Gợi ý dựa trên dữ liệu GPA, tín chỉ tích lũy và xu hướng đăng ký môn theo chuyên ngành."
                    if eligible
                    else "Cần cải thiện điều kiện tối thiểu để tăng độ chính xác của gợi ý phân ngành."
                ),
            }
        )

    registration_rows.sort(
        key=lambda row: (
            0 if row.get("review_status_key") == "pending" else 1,
            str(row.get("student_code") or ""),
        )
    )

    # KÃ¡ÂºÂ¿t quÃ¡ÂºÂ£ xÃƒÂ©t chï¿½? lÃ¡ÂºÂ¥y tÃ¡Â»Â« dÃ¡Â»Â¯ liï¿½?u thÃ¡ÂºÂ­t:
    # - HÃ¯Â¿Â½" sÃ†Â¡ Ã¯Â¿Â½'ÃƒÂ£ Ã¯Â¿Â½'Ã†Â°Ã¡Â»Â£c admin duyï¿½?t.
    # - ChuyÃƒÂªn ngÃƒÂ nh sinh viÃƒÂªn hiï¿½?n cÃƒÂ³ trÃƒÂ¹ng mÃ¯Â¿Â½Tt trong cÃƒÂ¡c nguyï¿½?n vÃ¡Â»Âng Ã¯Â¿Â½'ÃƒÂ£ Ã¯Â¿Â½'Ã¯Â¿Â½fng kÃƒÂ½.
    selection_result_rows = []
    for row in registration_rows:
        review_status_key = str(row.get("review_status_key") or "").strip().lower()
        assigned_major = str(row.get("assigned_major") or "").strip()
        assigned_preference = str(row.get("assigned_preference") or "").strip()
        if review_status_key not in {"approved", "assigned"}:
            continue
        if not assigned_major or assigned_preference not in {"NV1", "NV2", "NV3"}:
            continue
        selection_result_rows.append(
            {
                "student_code": str(row.get("student_code") or ""),
                "full_name": str(row.get("full_name") or ""),
                "assigned_major": assigned_major,
                "assigned_preference": assigned_preference,
                "gpa_value": float(row.get("gpa") or 0),
                "rank_in_major": "--",
            }
        )

    # XÃ¡ÂºÂ¿p hÃ¡ÂºÂ¡ng trong ngÃƒÂ nh theo GPA giÃ¡ÂºÂ£m dÃ¡ÂºÂ§n (nÃ¡ÂºÂ¿u cÃƒÂ³ dÃ¡Â»Â¯ liï¿½?u kÃ¡ÂºÂ¿t quÃ¡ÂºÂ£ thÃ¡ÂºÂ­t).
    if selection_result_rows:
        grouped_rows = defaultdict(list)
        for item in selection_result_rows:
            grouped_rows[str(item["assigned_major"])].append(item)
        for _major_label, rows_in_major in grouped_rows.items():
            rows_in_major.sort(
                key=lambda item: (-float(item.get("gpa_value") or 0), str(item.get("student_code") or ""))
            )
            for index, item in enumerate(rows_in_major, start=1):
                item["rank_in_major"] = index

    has_real_selection_results = bool(selection_result_rows)
    eligible_count = sum(1 for row in registration_rows if row["eligible_label"] == "Đủ điều kiện")
    total_profiles = len(registration_rows)
    ineligible_count = max(total_profiles - eligible_count, 0)
    pending_count = sum(1 for row in registration_rows if row.get("review_status_key") == "pending")
    approved_count = sum(1 for row in registration_rows if row.get("review_status_key") == "approved")
    assigned_count = sum(1 for row in registration_rows if row.get("review_status_key") == "assigned")
    auto_assign_enabled = bool(approved_count > 0)
    publish_results_enabled = bool(assigned_count > 0 and not is_results_published)
    if registration_tab_key == "pending":
        registration_rows_filtered = [row for row in registration_rows if row.get("review_status_key") == "pending"]
    elif registration_tab_key == "approved":
        registration_rows_filtered = [row for row in registration_rows if row.get("review_status_key") == "approved"]
    elif registration_tab_key == "assigned":
        registration_rows_filtered = [row for row in registration_rows if row.get("review_status_key") == "assigned"]
    else:
        registration_rows_filtered = list(registration_rows)

    per_page = 10
    current_page = 1
    filtered_total = len(registration_rows_filtered)
    page_count = max((filtered_total + per_page - 1) // per_page, 1)
    start_index = 1 if filtered_total > 0 else 0
    end_index = min(per_page, filtered_total)
    registration_rows_visible = registration_rows_filtered[:per_page]

    selection_per_page = 10
    selection_total = len(selection_result_rows)
    selection_page_count = max((selection_total + selection_per_page - 1) // selection_per_page, 1)
    selection_page_raw = str(request.GET.get("selection_page", "")).strip()
    selection_current_page = int(selection_page_raw) if selection_page_raw.isdigit() else 1
    if selection_current_page < 1:
        selection_current_page = 1
    if selection_current_page > selection_page_count:
        selection_current_page = selection_page_count
    selection_start_offset = (selection_current_page - 1) * selection_per_page
    selection_end_offset = selection_start_offset + selection_per_page
    selection_result_rows_visible = selection_result_rows[selection_start_offset:selection_end_offset]
    selection_start_index = selection_start_offset + 1 if selection_total > 0 else 0
    selection_end_index = min(selection_end_offset, selection_total) if selection_total > 0 else 0

    def _build_page_items(current_page, total_pages):
        if total_pages <= 7:
            return list(range(1, total_pages + 1))
        items = [1]
        left = max(2, current_page - 1)
        right = min(total_pages - 1, current_page + 1)
        if left > 2:
            items.append("...")
        for page_num in range(left, right + 1):
            items.append(page_num)
        if right < total_pages - 1:
            items.append("...")
        items.append(total_pages)
        return items

    context = {
        "phase_status_steps": ["Nháp", "Đang mở đăng ký", "Đã đóng đăng ký", "Đang xét", "Đã công bố"],
        "current_phase_status": phase_config["status"],
        "phase_config": phase_config,
        "period_config_locked": config_locked,
        "period_config_locked_reason": (
            config_locked_reason
            or "Đợt xét đã hết hạn hoặc đã khóa, không thể cập nhật cấu hình."
        ),
        "period_reopen_locked": reopen_locked,
        "period_reopen_locked_reason": (
            reopen_locked_reason
            or "Đợt xét đã hết hạn hoặc đã khóa, không thể thao tác."
        ),
        "major_selection_form_values": form_values,
        "major_selection_class_options": class_options,
        "major_selection_form_errors": form_errors,
        "major_selection_save_success": bool(save_success),
        "review_error_message": review_error_message,
        "auto_assign_success": bool(auto_assign_success),
        "auto_assign_error_message": auto_assign_error_message,
        "auto_assign_assigned": auto_assign_assigned,
        "auto_assign_unassigned": auto_assign_unassigned,
        "selection_preview_success": bool(selection_preview_success),
        "selection_run_success": bool(selection_run_success),
        "selection_publish_success": bool(selection_publish_success),
        "selection_reopen_success": bool(selection_reopen_success),
        "selection_close_success": bool(selection_close_success),
        "selection_error_message": selection_error_message,
        "capacity_rows": capacity_rows,
        "registration_rows": registration_rows_visible,
        "registration_profile_tabs": [
            {"key": "all", "label": "Tất cả", "count": total_profiles, "is_active": registration_tab_key == "all"},
            {"key": "pending", "label": "Chờ duyệt", "count": pending_count, "is_active": registration_tab_key == "pending"},
            {"key": "approved", "label": "Đã duyệt", "count": approved_count, "is_active": registration_tab_key == "approved"},
            {"key": "assigned", "label": "Đã phân ngành", "count": assigned_count, "is_active": registration_tab_key == "assigned"},
        ],
        "registration_pagination": {
            "start_index": start_index,
            "end_index": end_index,
            "total": filtered_total,
            "current_page": current_page,
            "page_count": page_count,
            "pages": list(range(1, page_count + 1)),
        },
        "registration_active_tab": registration_tab_key,
        "ai_rows": ai_rows[:12],
        "selection_result_rows": selection_result_rows_visible,
        "has_real_selection_results": has_real_selection_results,
        "selection_results_pagination": {
            "start_index": selection_start_index,
            "end_index": selection_end_index,
            "total": selection_total,
            "current_page": selection_current_page,
            "page_count": selection_page_count,
            "has_previous": selection_current_page > 1,
            "has_next": selection_current_page < selection_page_count,
            "previous_page": max(selection_current_page - 1, 1),
            "next_page": min(selection_current_page + 1, selection_page_count),
            "page_items": _build_page_items(selection_current_page, selection_page_count),
        },
        "is_results_published": is_results_published,
        "overview": {
            "total_profiles": total_profiles,
            "eligible_count": eligible_count,
            "ineligible_count": ineligible_count,
            "over_quota_count": over_quota_count,
            "phase_status": phase_config["status"],
        },
        "auto_assign_enabled": auto_assign_enabled,
        "auto_assign_disabled_title": (
            ""
            if auto_assign_enabled
            else "Cần có hồ sơ đã duyệt để phân ngành"
        ),
        "publish_results_enabled": publish_results_enabled,
        "publish_results_disabled_title": (
            ""
            if publish_results_enabled
            else (
                "Cần phân ngành trước khi công bố kết quả"
                if assigned_count <= 0
                else "Không có kết quả mới cần công bố."
            )
        ),
    }
    return render(
        request,
        "adminpanel/major-selection-management/major-selection-management.html",
        context,
    )


for _admin_view_name in [
    "home_admin",
    "info",
    "change_pass",
    "edit_p_infor",
    "training_management",
    "training_programs_api",
    "training_program_courses_api",
    "training_program_elective_groups_api",
    "training_program_detail_api",
    "training_program_course_detail_api",
    "training_program_elective_group_detail_api",
    "training_program_publish_api",
    "update_history",
    "subject_management",
    "subjects_api",
    "subjects_import_excel_api",
    "subject_detail_api",
    "student_management",
    "students_api",
    "students_import_excel_api",
    "student_detail_api",
    "general",
    "general_settings_api",
    "schedule_management",
    "exam_schedule_management",
    "exam_schedule_dashboard_api",
    "exam_schedule_save_api",
    "exam_schedule_publish_api",
    "schedule_update_history",
    "schedule_dashboard_api",
    "alert_management",
    "alert_dashboard_api",
    "score_management",
    "score_update_history",
    "score_dashboard_api",
    "score_records_bulk_save_api",
    "score_import_template_api",
    "score_import_excel_preview_api",
    "score_import_excel_apply_api",
    "open_course_management",
    "open_course_dashboard_api",
    "open_course_registration_limit_api",
    "open_course_cleanup_auto_sections_api",
    "open_course_sections_api",
    "open_course_wishlist_review_api",
    "open_course_section_detail_api",
    "major_selection_management",
]:
    globals()[_admin_view_name] = admin_only_view(globals()[_admin_view_name])



