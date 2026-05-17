import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import wraps

from django.contrib.auth import update_session_auth_hash
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db import connection
from django.db.utils import OperationalError, ProgrammingError
from django.db.models import Count, Exists, OuterRef, Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from adminpanel.models import (
    GeneralSetting,
    ExamSchedule,
    GradeReviewRequest,
    MajorSelectionPublishedMajorSnapshot,
    MajorSelectionPeriod,
    MajorSelectionQuota,
    OpenCourseRegistrationLimit,
    OpenCourseSession,
    OpenCourseSection,
    SchedulePublication,
    ScheduleSessionHistory,
    ScoreRecord,
    Subject,
    Student as AdminStudent,
    TrainingProgram,
    TrainingProgramCourse,
)
from .constants.major_ai_mapping import (
    NO_DATA_LABEL,
    FOUNDATION_DATA_MIN_VALID_CREDITS,
    FOUNDATION_DATA_MIN_VALID_SUBJECTS,
    MAJOR_AI_LABELS,
)
from .models import (
    MajorOrientationPreference,
    SubjectRegistration,
    SubjectRegistrationItem,
    SubjectRegistrationWishlist,
)
from .services.major_ai_recommendation import build_major_ai_recommendations
from .services.gpa_conversion import convert_score10_to_gpa4, convert_score10_to_gpa4_linear
from .services.score_attempts import select_best_attempts_by_subject
from .services.academic_warning import (
    normalize_warning_summary,
    warning_level_from_cumulative_gpa,
    warning_summary,
    warning_thresholds_from_values,
)
from webs.models import Student as WebStudent

DEFAULT_MAX_REGISTRATION_CREDITS = 25
MIN_REGISTRATION_CREDITS = 10
SPECIALIZATION_MIN_GPA = 2.0
SPECIALIZATION_MIN_EARNED_CREDITS = 70
DEFAULT_AVG_CREDITS_PER_SEMESTER = 15
MIL_SUBJECT_CODES = {"MIL0042", "MIL0052", "MIL0063", "MIL0071"}
ROADMAP_WISHLIST_HIGH_DEMAND_THRESHOLD = 20


def _is_mil_subject_code(subject_code):
    return str(subject_code or "").strip().upper() in MIL_SUBJECT_CODES


def block_admin(request):
    if request.user.is_staff:
        return True
    return False


def student_only_view(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        user = getattr(request, "user", None)
        if user is None or not user.is_authenticated:
            signin_url = reverse("webs:signin")
            return redirect(f"{signin_url}?role=student")
        if user.is_staff:
            return redirect("adminpanel:home-admin")
        admin_student = AdminStudent.objects.filter(
            student_code__iexact=str(getattr(user, "username", "") or "").strip()
        ).first()
        if admin_student and str(admin_student.account_status or "").strip() == AdminStudent.ACCOUNT_STATUS_LOCKED:
            logout(request)
            signin_url = reverse("webs:signin")
            return redirect(f"{signin_url}?role=student&locked=1")
        return view_func(request, *args, **kwargs)

    return _wrapped


@login_required(login_url="webs:signin")
def home(request):
    payload = _build_home_dashboard_payload(request)
    return render(
        request,
        "student/home.html",
        {
            "student_name": payload["profile"]["full_name"],
            "student_code": payload["profile"]["student_code"],
            "home_initial_payload": payload,
        },
    )


# =========================================================
@login_required(login_url="webs:signin")
def info(request):
    context = _build_student_info_context(request)
    return render(request, "student/info/info.html", context)


@login_required(login_url="webs:signin")
def change_pass(request):
    password_success = str(request.GET.get("updated", "")).strip() == "1"
    password_form_errors = {}

    if request.method == "POST":
        # POST mới phải đánh giá lại trạng thái; không kế thừa success từ query cũ (?updated=1).
        password_success = False
        current_password = str(request.POST.get("password", "") or "")
        new_password = str(request.POST.get("password2", "") or "")
        confirm_password = str(request.POST.get("password3", "") or "")
        user = getattr(request, "user", None)

        if not current_password:
            password_form_errors["password"] = "Vui lòng nhập mật khẩu hiện tại."
        if not new_password:
            password_form_errors["password2"] = "Vui lòng nhập mật khẩu mới."
        if not confirm_password:
            password_form_errors["password3"] = "Vui lòng xác nhận mật khẩu mới."

        if not password_form_errors and (user is None or not user.check_password(current_password)):
            password_form_errors["password"] = "Mật khẩu hiện tại không đúng."

        if not password_form_errors and new_password != confirm_password:
            password_form_errors["password3"] = "Mật khẩu xác nhận không khớp."

        if not password_form_errors and current_password == new_password:
            password_form_errors["password2"] = "Mật khẩu mới không được trùng với mật khẩu hiện tại."

        if not password_form_errors:
            has_min_length = len(new_password) >= 8
            has_letter = any(char.isalpha() for char in new_password)
            has_digit = any(char.isdigit() for char in new_password)
            if not (has_min_length and has_letter and has_digit):
                password_form_errors["password2"] = "Mật khẩu mới phải có ít nhất 8 ký tự: chữ và số."

        if not password_form_errors and user is not None:
            user.set_password(new_password)
            user.save(update_fields=["password"])
            update_session_auth_hash(request, user)
            return redirect(f"{reverse('student:change-pass')}?updated=1")

    context = _build_student_info_context(request)
    context["password_success"] = password_success
    context["password_form_errors"] = password_form_errors
    return render(request, "student/info/change-pass.html", context)


@login_required(login_url="webs:signin")
def edit_p_infor(request):
    if request.method == "POST":
        full_name = str(request.POST.get("full_name", "")).strip()
        email = str(request.POST.get("email", "")).strip().lower()
        date_of_birth_text = str(request.POST.get("date_of_birth", "")).strip()

        form_values = {
            "full_name": full_name,
            "email": email,
            "date_of_birth": date_of_birth_text,
        }
        form_errors = {}

        if not full_name:
            form_errors["full_name"] = "Vui lòng nhập họ và tên."

        if email:
            try:
                validate_email(email)
            except ValidationError:
                form_errors["email"] = "Email không hợp lệ."

        date_of_birth = None
        if date_of_birth_text:
            try:
                date_of_birth = date.fromisoformat(date_of_birth_text)
            except ValueError:
                form_errors["date_of_birth"] = "Ngày sinh phải theo định dạng YYYY-MM-DD."

        if form_errors:
            context = _build_student_info_context(
                request,
                form_values=form_values,
                form_errors=form_errors,
            )
            context["profile_updated"] = False
            return render(request, "student/info/edit-p-infor.html", context)

        profile = _resolve_student_profile(request)
        admin_student = profile.get("admin_student")
        web_student = profile.get("web_student")

        if admin_student:
            admin_student.full_name = full_name or admin_student.full_name
            admin_student.gmail = email
            admin_student.date_of_birth = date_of_birth
            admin_student.save(update_fields=["full_name", "gmail", "date_of_birth", "updated_at"])

        if web_student:
            web_student.full_name = full_name or web_student.full_name
            web_student.email = email or None
            web_student.date_of_birth = date_of_birth
            web_student.save(update_fields=["full_name", "email", "date_of_birth"])

        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            updated_fields = []
            if str(getattr(user, "email", "") or "") != email:
                user.email = email
                updated_fields.append("email")
            if updated_fields:
                user.save(update_fields=updated_fields)

        return redirect(f"{reverse('student:edit-p-infor')}?updated=1")

    context = _build_student_info_context(request)
    return render(request, "student/info/edit-p-infor.html", context)


# =========================================================
# train_program
# =========================================================
def _normalize_academic_year(value):
    text = str(value or "").strip()
    if not text:
        return ""
    text = text.replace("–", "-").replace("—", "-")
    text = re.sub(r"\s*-\s*", "-", text)
    return text


def _is_strict_single_academic_year(value):
    normalized = _normalize_academic_year(value)
    match = re.fullmatch(r"(\d{4})-(\d{4})", normalized)
    if not match:
        return False
    start_year = int(match.group(1))
    end_year = int(match.group(2))
    return end_year == start_year + 1


def _expand_program_academic_years(program_academic_year):
    normalized = _normalize_academic_year(program_academic_year)
    match = re.match(r"^(\d{4})-(\d{4})$", normalized)
    if not match:
        return []
    start_year = int(match.group(1))
    end_year = int(match.group(2))
    span = end_year - start_year
    if span <= 0:
        return []
    span = min(span, 10)
    return [f"{start_year + idx}-{start_year + idx + 1}" for idx in range(span)]


def _resolve_program_course_academic_year(program_academic_year, subject_academic_year):
    expanded_years = _expand_program_academic_years(program_academic_year)
    raw_subject_year = str(subject_academic_year or "").strip()
    if raw_subject_year.isdigit():
        index = int(raw_subject_year) - 1
        if 0 <= index < len(expanded_years):
            return expanded_years[index]
    return _normalize_academic_year(raw_subject_year)


def _infer_student_academic_year(student_code="", class_name=""):
    code_text = str(student_code or "").strip().upper()
    class_text = str(class_name or "").strip().upper()
    start_year = 0

    code_full = re.match(r"^20(\d{2})", code_text)
    if code_full:
        start_year = 2000 + int(code_full.group(1))
    else:
        code_short = re.match(r"^(\d{2})", code_text)
        if code_short:
            start_year = 2000 + int(code_short.group(1))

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
    cohort = (base_year + 3) % 100
    return f"{cohort:02d}TH01"


def _resolve_student_profile(request):
    web_student = None
    if getattr(request.user, "is_authenticated", False):
        web_student = WebStudent.objects.filter(user=request.user).first()

    username_code = str(getattr(request.user, "username", "") or "").strip().upper()
    web_student_code = str(web_student.mssv if web_student else "").strip().upper()
    code_candidates = []
    for candidate in [web_student_code, username_code]:
        normalized = str(candidate or "").strip().upper()
        if normalized and normalized not in code_candidates:
            code_candidates.append(normalized)

    student_code = code_candidates[0] if code_candidates else "--"

    admin_student = None
    for candidate_code in code_candidates:
        admin_student = AdminStudent.objects.filter(student_code__iexact=candidate_code).first()
        if admin_student:
            student_code = candidate_code
            break

    full_name = str(admin_student.full_name if admin_student else "").strip()
    if not full_name and web_student:
        full_name = str(web_student.full_name or "").strip()
    if not full_name:
        full_name = (
            str(getattr(request.user, "get_full_name", lambda: "")() or "").strip()
            or str(getattr(request.user, "username", "") or "").strip()
            or "Sinh viên"
        )

    major = str(admin_student.major if admin_student else "").strip()
    if not major and web_student:
        major = str(getattr(web_student, "major", "") or "").strip()

    class_name = str(admin_student.class_name if admin_student else "").strip()
    if not class_name and web_student:
        class_name = str(getattr(web_student, "class_name", "") or "").strip()
    if admin_student and not class_name:
        inferred_class_name = _infer_student_class_name(student_code)
        if inferred_class_name:
            class_name = inferred_class_name
            admin_student.class_name = inferred_class_name
            admin_student.save(update_fields=["class_name", "updated_at"])
    academic_year = _normalize_academic_year(getattr(admin_student, "academic_year", "") if admin_student else "")
    if admin_student and not academic_year:
        inferred = _infer_student_academic_year(student_code=student_code, class_name=class_name)
        if inferred:
            academic_year = inferred
            if hasattr(admin_student, "academic_year"):
                admin_student.academic_year = inferred
                admin_student.save(update_fields=["academic_year", "updated_at"])

    return {
        "web_student": web_student,
        "admin_student": admin_student,
        "full_name": full_name,
        "student_code": student_code or "--",
        "major": major,
        "class_name": class_name,
        "academic_year": academic_year,
    }


def _resolve_student_program_info(profile):
    major_text = str(profile.get("major") or "").strip()
    class_name = str(profile.get("class_name") or "").strip()
    student_code = str(profile.get("student_code") or "").strip()
    cohort_hints = _extract_cohort_hints(student_code, class_name)

    programs_qs = TrainingProgram.objects.filter(is_published=True)
    if major_text:
        programs_qs = programs_qs.filter(major__iexact=major_text)
    programs = list(programs_qs.order_by("-updated_at", "-id"))

    selected_program = None
    if programs:
        selected_program = programs[0]
        for hint in cohort_hints:
            matched = next(
                (
                    program
                    for program in programs
                    if str(program.cohort or "").strip().lower() == hint.lower()
                ),
                None,
            )
            if matched:
                selected_program = matched
                break

    if selected_program is None and major_text:
        selected_program = (
            TrainingProgram.objects.filter(is_published=True, major__iexact=major_text)
            .order_by("-updated_at", "-id")
            .first()
        )

    resolved_major = str(major_text or (selected_program.major if selected_program else "")).strip()
    resolved_cohort = str(class_name or (selected_program.cohort if selected_program else "")).strip()
    # Hồ sơ sinh viên phải lấy niên khóa từ Student, không lấy từ TrainingProgram.
    resolved_academic_year = _normalize_academic_year(profile.get("academic_year", ""))
    formatted_academic_year = "--"
    matched_year = re.match(r"^(\d{4})-(\d{4})$", resolved_academic_year)
    if matched_year:
        formatted_academic_year = f"{matched_year.group(1)} - {matched_year.group(2)}"
    elif resolved_academic_year:
        formatted_academic_year = resolved_academic_year

    return {
        "major": resolved_major or "Chưa cập nhật",
        "cohort": resolved_cohort or "--",
        "academic_year": formatted_academic_year,
        "specialization": resolved_major or "Chưa cập nhật",
    }


def _build_student_info_context(request, form_values=None, form_errors=None):
    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    web_student = profile.get("web_student")
    program_info = _resolve_student_program_info(profile)

    email_value = ""
    if admin_student:
        email_value = str(admin_student.gmail or "").strip()
    if not email_value and web_student:
        email_value = str(web_student.email or "").strip()
    if not email_value:
        email_value = str(getattr(request.user, "email", "") or "").strip()

    date_value = None
    if admin_student and admin_student.date_of_birth:
        date_value = admin_student.date_of_birth
    elif web_student and web_student.date_of_birth:
        date_value = web_student.date_of_birth
    date_of_birth_iso = date_value.isoformat() if date_value else ""

    account_status = (
        str(admin_student.account_status).strip()
        if admin_student and str(admin_student.account_status or "").strip()
        else AdminStudent.ACCOUNT_STATUS_ACTIVE
    )
    if account_status not in {AdminStudent.ACCOUNT_STATUS_ACTIVE, AdminStudent.ACCOUNT_STATUS_LOCKED}:
        account_status = AdminStudent.ACCOUNT_STATUS_ACTIVE
    account_status_display = "Đã khóa" if account_status == AdminStudent.ACCOUNT_STATUS_LOCKED else "Đang hoạt động"

    status_badge_map = {
        AdminStudent.ACCOUNT_STATUS_ACTIVE: {
            "class_name": "bg-emerald-100 dark:bg-emerald-900/30 text-emerald-700 dark:text-emerald-400",
            "icon": "check_circle",
        },
        AdminStudent.ACCOUNT_STATUS_LOCKED: {
            "class_name": "bg-rose-100 dark:bg-rose-900/30 text-rose-700 dark:text-rose-400",
            "icon": "lock",
        },
    }
    status_badge = status_badge_map.get(account_status, status_badge_map[AdminStudent.ACCOUNT_STATUS_ACTIVE])

    default_form_values = {
        "full_name": profile.get("full_name") or "",
        "email": email_value,
        "date_of_birth": date_of_birth_iso,
    }

    return {
        "student_name": profile.get("full_name") or "Sinh viên",
        "student_code": profile.get("student_code") or "--",
        "username_display": profile.get("student_code") or "--",
        "email_display": email_value or "--",
        "date_of_birth_display": date_of_birth_iso or "--",
        "account_status_display": account_status_display,
        "account_status_icon": status_badge["icon"],
        "account_status_badge_class": status_badge["class_name"],
        "cohort_display": program_info["cohort"],
        "major_display": program_info["major"],
        "specialization_display": program_info["specialization"],
        "academic_year_display": program_info["academic_year"],
        "profile_form": form_values or default_form_values,
        "form_errors": form_errors or {},
        "profile_updated": str(request.GET.get("updated", "")).strip() == "1",
    }


def _build_home_dashboard_payload(request):
    profile = _resolve_student_profile(request)
    academic_payload = _build_academic_results_payload(request)
    warning_payload = _build_academic_warning_payload(request)
    roadmap_payload = _build_study_roadmap_payload(request, independent_term_by_roadmap=True)

    summary = academic_payload.get("summary") or {}
    term_summary = academic_payload.get("term_summary") or {}
    term_filters = (academic_payload.get("filters") or {}).get("selected") or {}
    admin_student = profile.get("admin_student")

    # Home phải bám kỳ admin đã công bố/mở thực tế cho lớp sinh viên,
    # không tự nhảy theo tiến độ roadmap khi admin chưa mở kỳ tiếp theo.
    academic_year_text = ""
    semester_value = 0
    student_class_name = str(profile.get("class_name") or "").strip().upper()
    published_terms = {
        (_normalize_academic_year(year), int(semester or 0))
        for year, semester in SchedulePublication.objects.filter(
            status=SchedulePublication.STATUS_PUBLISHED
        ).values_list("academic_year", "semester")
        if _normalize_academic_year(year) and int(semester or 0) > 0
    }
    class_name_q_home = _build_class_name_q(
        class_name=student_class_name,
        student_code=profile.get("student_code", ""),
        field_name="cohort",
    )
    if class_name_q_home and published_terms:
        section_terms = {
            (_normalize_academic_year(item.academic_year), int(item.semester or 0))
            for item in OpenCourseSection.objects.filter(class_name_q_home).only(
                "academic_year",
                "semester",
            )
            if _normalize_academic_year(item.academic_year) and int(item.semester or 0) > 0
        }
        valid_terms = [
            term for term in section_terms
            if term in published_terms
        ]
        if valid_terms:
            valid_terms.sort(key=lambda item: _term_sort_key(item[0], item[1]), reverse=True)
            academic_year_text, semester_value = valid_terms[0]

    if not academic_year_text or semester_value <= 0:
        # Không fallback theo roadmap để tránh nhảy sang kỳ tới chưa công bố chính thức.
        academic_year_text = str(term_filters.get("academic_year") or "")
        semester_value = int(term_filters.get("semester") or 0)
    if not academic_year_text or semester_value <= 0:
        current_year, current_semester = _resolve_current_registration_term()
        academic_year_text = _normalize_academic_year(current_year)
        semester_value = int(current_semester or 0)

    current_rows = []
    if admin_student and academic_year_text and semester_value > 0:
        # Ràng buộc nghiệp vụ: "Môn học đang học" chỉ bám đúng kỳ đang hiển thị trên dashboard
        # và chỉ hiển thị khi lịch của đúng cohort đã được công bố.
        dashboard_term_published = _is_schedule_term_published(
            academic_year_text,
            semester_value,
            cohort=student_class_name,
        )
        if not dashboard_term_published:
            registration_items = []
        else:
            registration_items = list(
                SubjectRegistrationItem.objects.filter(
                    registration__student=admin_student,
                    registration__academic_year=academic_year_text,
                    registration__semester=semester_value,
                    registration__status=SubjectRegistration.STATUS_CONFIRMED,
                    status=SubjectRegistrationItem.STATUS_ACTIVE,
                )
                .select_related("section", "section__subject")
                .order_by("section__subject__subject_code", "section__class_code", "id")
            )
        section_ids = {
            int(item.section_id or 0)
            for item in registration_items
            if int(item.section_id or 0) > 0
        }
        record_map = {}
        if section_ids:
            records_qs = (
                ScoreRecord.objects.filter(
                    student=admin_student,
                    section_id__in=section_ids,
                )
                .select_related("section", "section__subject")
                .order_by("-updated_at", "-id")
            )
            for record in records_qs:
                section_id = int(record.section_id or 0)
                if section_id > 0 and section_id not in record_map:
                    record_map[section_id] = record
        section_grading_type_map = _build_section_grading_type_map(section_ids)
        for item in registration_items:
            section = getattr(item, "section", None)
            subject = getattr(section, "subject", None)
            if not section or not subject:
                continue
            section_id = int(getattr(item, "section_id", 0) or 0)
            record = record_map.get(section_id)
            total_score = _score_total_for_record(record, section_grading_type_map) if record else None
            process_score = float(record.process_score) if record and record.process_score is not None else None

            if total_score is not None:
                progress_percent = 100
                if total_score >= 4:
                    status_label = "Đã hoàn thành"
                    status_class = "bg-green-100 dark:bg-green-900 text-green-700 dark:text-green-300"
                else:
                    status_label = "Chưa đạt"
                    status_class = "bg-red-100 dark:bg-red-900 text-red-700 dark:text-red-300"
            else:
                progress_percent = int(max(min((process_score or 0) * 7, 95), 5))
                if progress_percent >= 80:
                    status_label = "Sắp kết thúc"
                    status_class = "bg-orange-100 dark:bg-orange-900 text-orange-700 dark:text-orange-300"
                else:
                    status_label = "Đang học"
                    status_class = "bg-blue-100 dark:bg-blue-900 text-blue-700 dark:text-blue-300"

            current_rows.append(
                {
                    "subject_code": str(subject.subject_code or "").strip(),
                    "subject_name": str(subject.subject_name or "").strip(),
                    "credits": int(subject.credits or 0),
                    "progress_percent": int(max(min(progress_percent, 100), 0)),
                    "status_label": status_label,
                    "status_class": status_class,
                }
            )

    earned_credits = int(summary.get("earned_credits") or 0)

    # Home cần hiển thị tổng tín chỉ theo CTĐT thực tế (major + lớp/khóa + niên khóa),
    # tránh bị lệch bởi required_credits legacy trên hồ sơ sinh viên.
    required_credits = 0
    profile_major = str(profile.get("major") or "").strip()
    profile_class_name = str(profile.get("class_name") or "").strip()
    profile_class_upper = profile_class_name.upper()
    profile_academic_year = _normalize_academic_year(profile.get("academic_year", ""))
    if profile_major:
        resolved_program = _resolve_student_program(profile)
        if resolved_program and profile_academic_year:
            program_year = _normalize_academic_year(getattr(resolved_program, "academic_year", ""))
            if program_year and program_year != profile_academic_year:
                resolved_program = None

        if resolved_program is None:
            fallback_programs_qs = TrainingProgram.objects.filter(is_published=True, major__iexact=profile_major)
            if profile_academic_year:
                fallback_programs_qs = fallback_programs_qs.filter(academic_year=profile_academic_year)
            fallback_programs = list(fallback_programs_qs.order_by("-updated_at", "-id"))
            if fallback_programs:
                class_name = str(profile.get("class_name") or "").strip()
                cohort_hints = []
                if class_name:
                    cohort_hints.append(class_name)
                cohort_hints.extend(_extract_cohort_hints(profile.get("student_code", ""), class_name))
                for hint in cohort_hints:
                    hint_text = str(hint or "").strip().lower()
                    if not hint_text:
                        continue
                    matched = next(
                        (
                            item
                            for item in fallback_programs
                            if str(getattr(item, "cohort", "") or "").strip().lower() == hint_text
                        ),
                        None,
                    )
                    if matched is not None:
                        resolved_program = matched
                        break
                if resolved_program is None:
                    resolved_program = fallback_programs[0]

        if resolved_program is not None:
            program_courses_qs = TrainingProgramCourse.objects.filter(program=resolved_program)
            has_program_courses = program_courses_qs.exists()
            resolved_program_cohort = str(getattr(resolved_program, "cohort", "") or "").strip().upper()
            try:
                program_required_credits = int(getattr(resolved_program, "required_credits", 0) or 0)
            except (TypeError, ValueError):
                program_required_credits = 0

            # Tránh lấy CTĐT major bị lệch lớp (vd: 28TH1 bị map sang 28TH01) khi program rỗng môn.
            should_ignore_program_required = (
                bool(profile_class_upper)
                and bool(resolved_program_cohort)
                and resolved_program_cohort != profile_class_upper
                and not has_program_courses
            )

            if not should_ignore_program_required and program_required_credits > 0:
                required_credits = program_required_credits
            elif has_program_courses:
                unique_subject_credits = {}
                for row in program_courses_qs.values("subject_id", "subject__credits"):
                    subject_id = int(row.get("subject_id") or 0)
                    if subject_id <= 0 or subject_id in unique_subject_credits:
                        continue
                    unique_subject_credits[subject_id] = int(row.get("subject__credits") or 0)
                required_credits = int(sum(unique_subject_credits.values()) or 0)

    # Fallback an toàn theo đúng lớp/khóa thực tế của sinh viên.
    if required_credits <= 0 and profile_class_name:
        class_program_q = _build_class_name_q(
            class_name=profile_class_name,
            student_code=profile.get("student_code", ""),
            field_name="cohort",
        )
        class_programs_qs = TrainingProgram.objects.filter(is_published=True)
        if class_program_q:
            class_programs_qs = class_programs_qs.filter(class_program_q)
        if profile_academic_year:
            class_programs_qs = class_programs_qs.filter(academic_year=profile_academic_year)
        class_program = class_programs_qs.order_by("-updated_at", "-id").first()
        if class_program is not None:
            try:
                class_required_credits = int(getattr(class_program, "required_credits", 0) or 0)
            except (TypeError, ValueError):
                class_required_credits = 0
            if class_required_credits > 0:
                required_credits = class_required_credits

    if required_credits <= 0:
        required_credits = int(summary.get("required_credits") or 0)
    progress_percent = round((earned_credits * 100 / required_credits), 1) if required_credits > 0 else 0
    remaining_credits = max(required_credits - earned_credits, 0)
    remaining_months = max(int(round((remaining_credits / 30) * 12)), 0)
    estimated_graduation_date = timezone.localdate() + timedelta(days=30 * remaining_months)
    # Dự kiến tốt nghiệp không vượt khung niên khóa thật của sinh viên.
    academic_year_text_profile = _normalize_academic_year(profile.get("academic_year", ""))
    cohort_match = re.match(r"^(\d{4})-(\d{4})$", academic_year_text_profile)
    if cohort_match:
        start_year = int(cohort_match.group(1))
        end_year = int(cohort_match.group(2))
        if end_year > start_year:
            cohort_end_date = date(end_year, 8, 31)
            if estimated_graduation_date > cohort_end_date:
                estimated_graduation_date = cohort_end_date
    estimated_graduation = estimated_graduation_date.strftime("%m/%Y")

    trend_source = [
        item
        for item in (academic_payload.get("credit_chart") or [])
        if bool(item.get("has_gpa_data"))
    ]
    # Đồng bộ card Home với đúng chỉ số GPA tích lũy (không lấy delta từ chart GPA học kỳ đã lọc).
    gpa_delta = round(float(summary.get("cumulative_gpa_delta") or 0), 2)
    gpa_delta_term_label = "học kỳ trước"

    def _previous_term_key(year_text, semester_number):
        normalized_year = _normalize_academic_year(year_text)
        try:
            sem_value = int(semester_number or 0)
        except (TypeError, ValueError):
            sem_value = 0
        if not normalized_year or sem_value <= 0:
            return "", 0
        if sem_value == 3:
            return normalized_year, 2
        if sem_value == 2:
            return normalized_year, 1
        if sem_value == 1:
            match = re.fullmatch(r"(\d{4})-(\d{4})", normalized_year)
            if not match:
                return "", 0
            previous_start_year = int(match.group(1)) - 1
            return f"{previous_start_year}-{previous_start_year + 1}", 3
        return "", 0

    # Nhãn delta GPA phải bám theo kỳ có dữ liệu GPA thực tế gần nhất,
    # không bám theo kỳ Home đang mở (có thể là kỳ tương lai chưa có điểm).
    if trend_source:
        latest_year = _normalize_academic_year(trend_source[-1].get("year", ""))
        latest_semester = int(trend_source[-1].get("semester") or 0)
        if latest_year and latest_semester > 0:
            gpa_delta_term_label = f"HK{latest_semester}/{latest_year}"
    recent_three_terms = list(trend_source[-3:])
    gpa_decline_two_terms = False
    if len(recent_three_terms) >= 3:
        gpa_1 = float(recent_three_terms[-3].get("gpa") or 0)
        gpa_2 = float(recent_three_terms[-2].get("gpa") or 0)
        gpa_3 = float(recent_three_terms[-1].get("gpa") or 0)
        gpa_decline_two_terms = gpa_1 > gpa_2 > gpa_3

    warning_summary = warning_payload.get("summary") or {}
    warning_level = int(warning_summary.get("warning_level") or 0)
    if warning_level <= 0:
        warning_tone = "safe"
    elif warning_level == 1:
        warning_tone = "watch"
    else:
        warning_tone = "danger"

    # Mục tiêu tín chỉ trên Home phải bám đúng kỳ hiện tại đang hiển thị,
    # và phản ánh tín chỉ đã đăng ký thực tế của kỳ đó.
    program_for_limit = _resolve_student_program(profile)
    max_credits = max(
        int(
            _resolve_registration_max_credits(
                program_for_limit,
                academic_year_text,
                semester_value,
                profile=profile,
            )
            or DEFAULT_MAX_REGISTRATION_CREDITS
        ),
        1,
    )
    credit_totals = (
        _resolve_registration_credit_totals(admin_student, academic_year_text, semester_value)
        if admin_student and academic_year_text and int(semester_value or 0) > 0
        else {"confirmed_credits": 0, "pending_credits": 0, "total_credits": 0}
    )
    current_credits = max(int(credit_totals.get("total_credits") or 0), 0)
    current_credits = min(current_credits, max_credits)
    slider_credits = current_credits
    recommended_credits = current_credits
    projected_credits = current_credits
    projected_scale_max = min(max_credits, max(20, current_credits))
    available_to_add = max(max_credits - current_credits, 0)

    earned_delta_credits = int(term_summary.get("earned_credits") or 0)
    if admin_student and academic_year_text and semester_value > 0:
        current_term_key = _term_sort_key(academic_year_text, semester_value)
        records = list(
            ScoreRecord.objects.filter(student=admin_student)
            .select_related("section", "section__subject")
            .order_by("-updated_at", "-id")
        )

        latest_by_subject_up_to = {}
        latest_by_subject_before = {}
        for record in records:
            section = getattr(record, "section", None)
            subject = getattr(section, "subject", None)
            subject_id = int(getattr(subject, "id", 0) or 0)
            if subject_id <= 0:
                continue
            year = _normalize_academic_year(getattr(section, "academic_year", ""))
            sem = int(getattr(section, "semester", 0) or 0)
            if not year or sem <= 0:
                continue
            record_term_key = _term_sort_key(year, sem)
            if record_term_key <= current_term_key and subject_id not in latest_by_subject_up_to:
                latest_by_subject_up_to[subject_id] = record
            if record_term_key < current_term_key and subject_id not in latest_by_subject_before:
                latest_by_subject_before[subject_id] = record

        passed_subjects_before = set()
        for subject_id, record in latest_by_subject_before.items():
            total_score = _score_total(record.process_score, record.final_exam_score)
            if total_score is not None and float(total_score) >= 4:
                passed_subjects_before.add(subject_id)

        passed_subjects_up_to = {}
        for subject_id, record in latest_by_subject_up_to.items():
            total_score = _score_total(record.process_score, record.final_exam_score)
            if total_score is None or float(total_score) < 4:
                continue
            section = getattr(record, "section", None)
            subject = getattr(section, "subject", None)
            credits = int(getattr(subject, "credits", 0) or 0)
            if credits <= 0:
                continue
            passed_subjects_up_to[subject_id] = credits

        earned_delta_credits = sum(
            int(credits or 0)
            for subject_id, credits in passed_subjects_up_to.items()
            if subject_id not in passed_subjects_before
        )

    return {
        "profile": {
            "full_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
        },
        "term": {
            "semester": semester_value,
            "academic_year": academic_year_text,
            "label": f"Học kỳ {semester_value}" if semester_value > 0 else "Học kỳ hiện tại",
            "academic_year_label": (
                f"Năm học: {academic_year_text}" if academic_year_text else "Năm học: --"
            ),
        },
        "warning": {
            "tone": warning_tone,
            "has_alert": warning_level > 0,
            "title": str(warning_summary.get("warning_title") or "Không có cảnh báo"),
            "message": str(warning_summary.get("warning_message") or "Bạn hiện không có cảnh báo học vụ."),
        },
        "stats": {
            "earned_credits": earned_credits,
            "required_credits": required_credits,
            "earned_delta_text": f"+{int(earned_delta_credits or 0)} tín chỉ",
            "progress_percent": progress_percent,
            "gpa": float(summary.get("cumulative_gpa") or 0),
            "gpa_delta": gpa_delta,
            "gpa_delta_term_label": gpa_delta_term_label,
            "gpa_decline_two_terms": gpa_decline_two_terms,
            "gpa_trend_notice": "Học tập giảm liên tiếp, cần chú ý" if gpa_decline_two_terms else "",
            "rank_label": str(summary.get("rank_label") or "--"),
            "estimated_graduation": estimated_graduation,
        },
        "credit_goal": {
            "recommended_credits": recommended_credits,
            "projected_credits": projected_credits,
            "current_credits": current_credits,
            "slider_credits": slider_credits,
            "max_credits": max_credits,
            "projected_scale_max": projected_scale_max,
            "available_to_add": available_to_add,
        },
        "current_courses": current_rows,
    }


def _extract_cohort_hints(student_code, class_name):
    hints = []
    class_text = str(class_name or "").strip().upper()

    if class_text:
        # Ưu tiên giá trị lớp thực tế đang lưu trên hồ sơ (ví dụ: 28TH1).
        hints.append(class_text)

    cohort_match = re.search(r"(\d{2}TH\d{1,2})", class_text, flags=re.IGNORECASE)
    if cohort_match:
        matched = cohort_match.group(1).upper()
        hints.append(matched)
        # Chuẩn hóa 1 chữ số <-> 2 chữ số để fallback khi dữ liệu bảng khác format.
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
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        unique_hints.append(item)
    return unique_hints


def _build_class_name_variants(class_name="", student_code=""):
    normalized_class = str(class_name or "").strip().upper()
    variants = []
    if normalized_class:
        variants.append(normalized_class)
    variants.extend(_extract_cohort_hints(student_code, normalized_class))

    unique_variants = []
    seen = set()
    for item in variants:
        value = str(item or "").strip().upper()
        if not value:
            continue
        key = value.lower()
        if key in seen:
            continue
        seen.add(key)
        unique_variants.append(value)
    return unique_variants


def _build_class_name_q(class_name="", student_code="", field_name="class_name"):
    class_variants = _build_class_name_variants(class_name=class_name, student_code=student_code)
    class_q = Q()
    for variant in class_variants:
        class_q |= Q(**{f"{field_name}__iexact": variant})
    return class_q


def _score_total(process_score, final_exam_score):
    if process_score is None or final_exam_score is None:
        return None
    return round(float(process_score) * 0.3 + float(final_exam_score) * 0.7, 1)


def _score_total_by_grading_type(process_score, final_exam_score, grading_type="30_70"):
    normalized = str(grading_type or "").strip().lower()
    if normalized in {"0_100", "0/100", "final_only"}:
        if final_exam_score is None:
            return None
        return round(float(final_exam_score), 1)
    if process_score is None or final_exam_score is None:
        return None
    return round(float(process_score) * 0.3 + float(final_exam_score) * 0.7, 1)


def _resolve_section_grading_type(section_records):
    records = list(section_records or [])
    if not records:
        return "30_70"
    has_final_score = any(
        getattr(item, "final_exam_score", None) is not None
        or getattr(item, "published_final_exam_score", None) is not None
        for item in records
    )
    has_process_score = any(
        getattr(item, "process_score", None) is not None
        or getattr(item, "published_process_score", None) is not None
        for item in records
    )
    if has_final_score and not has_process_score:
        return "0_100"
    return "30_70"


def _build_section_grading_type_map(section_ids):
    ids = {int(item or 0) for item in (section_ids or []) if int(item or 0) > 0}
    if not ids:
        return {}
    section_records_map = defaultdict(list)
    section_records_qs = ScoreRecord.objects.filter(section_id__in=ids).only(
        "section_id",
        "process_score",
        "final_exam_score",
        "published_process_score",
        "published_final_exam_score",
    )
    for section_record in section_records_qs:
        section_records_map[int(section_record.section_id)].append(section_record)
    return {
        section_id: _resolve_section_grading_type(section_records_map.get(section_id, []))
        for section_id in ids
    }


def _score_total_for_record(record, section_grading_type_map=None):
    section_id = int(getattr(record, "section_id", 0) or 0)
    grading_type = "30_70"
    if isinstance(section_grading_type_map, dict):
        grading_type = section_grading_type_map.get(section_id, "30_70")
    process_score = getattr(record, "process_score", None)
    final_exam_score = getattr(record, "final_exam_score", None)
    if process_score is None:
        process_score = getattr(record, "published_process_score", None)
    if final_exam_score is None:
        final_exam_score = getattr(record, "published_final_exam_score", None)
    return _score_total_by_grading_type(
        process_score,
        final_exam_score,
        grading_type,
    )


def _clamp_score10(value):
    try:
        score = float(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(10.0, score))


def _collect_foundation_gpa_metrics(student):
    metrics = {
        "foundation_subject_catalog_count": int(
            Subject.objects.filter(knowledge_block=Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH).count()
        ),
        "total_score_records": 0,
        "unique_foundation_subject_records": 0,
        "valid_foundation_subject_count": 0,
        "foundation_scored_credits": 0,
        "foundation_passed_credits": 0,
        "foundation_weighted_total_score10": 0.0,
        # Dual-mode GPA:
        # - foundation_gpa_display_4: GPA học vụ để hiển thị UI (bậc thang).
        # - foundation_gpa_raw_4: GPA số thực để phục vụ scoring/ranking nội bộ.
        "foundation_avg_score10": None,
        "foundation_gpa_display_4": None,
        "foundation_gpa_raw_4": None,
        "foundation_gpa_4": None,
        "excluded_subjects": [],
        "excluded_reason_counts": {
            "old_attempt": 0,
            "missing_score": 0,
            "invalid_credits": 0,
            "missing_subject": 0,
        },
        "data_ready": False,
        "data_state": "no_data",
    }
    if not student:
        return metrics

    rows = list(
        ScoreRecord.objects.filter(
            student=student,
            section__subject__knowledge_block=Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH,
        )
        .select_related("section", "section__subject")
        .order_by("section__subject_id", "-updated_at", "-id")
    )
    metrics["total_score_records"] = len(rows)

    selected_attempts, grouped_attempts = select_best_attempts_by_subject(rows, _score_total)
    metrics["unique_foundation_subject_records"] = len(grouped_attempts)

    for subject_id, attempts in grouped_attempts.items():
        selected_record = selected_attempts.get(subject_id)
        for attempt in attempts:
            if selected_record is not None and int(getattr(attempt, "id", 0) or 0) == int(getattr(selected_record, "id", 0) or 0):
                continue
            subject = getattr(getattr(attempt, "section", None), "subject", None)
            metrics["excluded_reason_counts"]["old_attempt"] += 1
            metrics["excluded_subjects"].append(
                {
                    "subject_code": str(getattr(subject, "subject_code", "") or ""),
                    "subject_name": str(getattr(subject, "subject_name", "") or ""),
                    "reason": "old_attempt",
                }
            )

        record = selected_record
        subject = getattr(getattr(record, "section", None), "subject", None)
        subject_code = str(getattr(subject, "subject_code", "") or "")
        subject_name = str(getattr(subject, "subject_name", "") or "")

        total_score_10 = _clamp_score10(
            _score_total(getattr(record, "process_score", None), getattr(record, "final_exam_score", None))
        )
        if total_score_10 is None:
            metrics["excluded_reason_counts"]["missing_score"] += 1
            metrics["excluded_subjects"].append(
                {"subject_code": subject_code, "subject_name": subject_name, "reason": "missing_score"}
            )
            continue

        credits = int(getattr(subject, "credits", 0) or 0)
        if credits <= 0:
            metrics["excluded_reason_counts"]["invalid_credits"] += 1
            metrics["excluded_subjects"].append(
                {"subject_code": subject_code, "subject_name": subject_name, "reason": "invalid_credits"}
            )
            continue

        metrics["valid_foundation_subject_count"] += 1
        metrics["foundation_weighted_total_score10"] += float(total_score_10) * credits
        metrics["foundation_scored_credits"] += credits
        if float(total_score_10) >= 4:
            metrics["foundation_passed_credits"] += credits

    if int(metrics["foundation_scored_credits"] or 0) > 0:
        score10_avg = float(metrics["foundation_weighted_total_score10"]) / int(metrics["foundation_scored_credits"])
        metrics["foundation_avg_score10"] = float(score10_avg)
        metrics["foundation_gpa_display_4"] = float(convert_score10_to_gpa4(score10_avg))
        metrics["foundation_gpa_raw_4"] = float(convert_score10_to_gpa4_linear(score10_avg))
        # Backward-compatible key, mặc định bám GPA hiển thị/học vụ.
        metrics["foundation_gpa_4"] = float(metrics["foundation_gpa_display_4"])
    valid_subject_count = int(metrics.get("valid_foundation_subject_count") or 0)
    valid_credit_sum = int(metrics.get("foundation_scored_credits") or 0)
    metrics["data_ready"] = bool(
        valid_subject_count >= int(FOUNDATION_DATA_MIN_VALID_SUBJECTS)
        or valid_credit_sum >= int(FOUNDATION_DATA_MIN_VALID_CREDITS)
    )
    metrics["data_state"] = "ready" if bool(metrics["data_ready"]) else "no_data"
    return metrics


def _build_profile_from_admin_student(student):
    if not student:
        return {}
    return {
        "major": str(getattr(student, "major", "") or "").strip(),
        "class_name": str(getattr(student, "class_name", "") or "").strip(),
        "student_code": str(getattr(student, "student_code", "") or "").strip(),
        "academic_year": str(getattr(student, "academic_year", "") or "").strip(),
    }


def _compute_foundation_phase_progress(
    student,
    profile=None,
    program=None,
    min_elective_credits=0,
):
    metrics = {
        "required_total_subjects": 0,
        "required_passed_subjects": 0,
        "required_total_credits": 0,
        "required_passed_credits": 0,
        "required_all_passed": False,
        "elective_passed_credits": 0,
        "elective_counted_credits": 0,
        "elective_required_credits": max(int(min_elective_credits or 0), 0),
        "total_required_credits": 0,
        "completed_credits": 0,
        "passed": False,
    }
    if not student:
        return metrics

    selected_profile = profile or _build_profile_from_admin_student(student)
    selected_program = program or _resolve_student_program(selected_profile)

    def _load_foundation_courses(program_obj):
        if not program_obj:
            return []
        return list(
            TrainingProgramCourse.objects.filter(
                program=program_obj,
                subject__knowledge_block=Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH,
            )
            .select_related("subject", "elective_group")
            .order_by("display_order", "subject__subject_code", "id")
        )

    foundation_courses = _load_foundation_courses(selected_program)
    if not foundation_courses:
        profile_major = str(selected_profile.get("major") or getattr(selected_program, "major", "") or "").strip()
        profile_academic_year = _normalize_academic_year(selected_profile.get("academic_year", ""))
        profile_class_name = str(selected_profile.get("class_name") or "").strip()
        profile_student_code = str(selected_profile.get("student_code") or "").strip()
        cohort_hints = _extract_cohort_hints(profile_student_code, profile_class_name)

        fallback_q = TrainingProgram.objects.filter(is_published=True)
        if profile_major:
            major_key = _normalize_train_program_major_key(profile_major)
            major_q = Q()
            if major_key:
                for alias in _train_program_major_aliases_for_key(major_key):
                    alias_text = str(alias or "").strip()
                    if alias_text:
                        major_q |= Q(major__iexact=alias_text)
            else:
                major_q = Q(major__iexact=profile_major)
            if major_q:
                fallback_q = fallback_q.filter(major_q)

        fallback_programs = []
        if profile_academic_year:
            fallback_programs = list(
                fallback_q.filter(academic_year=profile_academic_year).order_by("-updated_at", "-id")
            )
        all_major_programs = list(fallback_q.order_by("-updated_at", "-id"))
        if not fallback_programs:
            fallback_programs = list(all_major_programs)

        ordered_candidates = []
        if cohort_hints:
            cohort_hint_set = {str(item or "").strip().lower() for item in cohort_hints if str(item or "").strip()}
            matched_candidates = [
                item
                for item in fallback_programs
                if str(getattr(item, "cohort", "") or "").strip().lower() in cohort_hint_set
            ]
            unmatched_candidates = [item for item in fallback_programs if item not in matched_candidates]
            ordered_candidates = [*matched_candidates, *unmatched_candidates]
        else:
            ordered_candidates = fallback_programs

        for candidate_program in ordered_candidates:
            candidate_courses = _load_foundation_courses(candidate_program)
            if candidate_courses:
                selected_program = candidate_program
                foundation_courses = candidate_courses
                break
        # Nếu CTĐT cùng niên khóa không có dữ liệu cơ sở ngành, mở rộng sang CTĐT cùng ngành khác niên khóa.
        if (not foundation_courses) and profile_academic_year:
            tried_program_ids = {int(getattr(item, "id", 0) or 0) for item in ordered_candidates}
            remaining_candidates = [
                item
                for item in all_major_programs
                if int(getattr(item, "id", 0) or 0) not in tried_program_ids
            ]
            for candidate_program in remaining_candidates:
                candidate_courses = _load_foundation_courses(candidate_program)
                if candidate_courses:
                    selected_program = candidate_program
                    foundation_courses = candidate_courses
                    break

    if not foundation_courses:
        metrics["required_all_passed"] = True
        metrics["passed"] = metrics["elective_passed_credits"] >= metrics["elective_required_credits"]
        return metrics

    required_subject_ids = set()
    required_subject_meta = {}
    elective_subject_meta = {}
    elective_group_required_by_id = {}
    for course in foundation_courses:
        subject = getattr(course, "subject", None)
        subject_id = int(getattr(subject, "id", 0) or 0)
        if subject_id <= 0:
            continue
        section_type_value = str(getattr(course, "section_type", "") or "").strip().lower()
        if section_type_value == TrainingProgramCourse.SECTION_ELECTIVE:
            elective_subject_meta[subject_id] = int(getattr(subject, "credits", 0) or 0)
            elective_group = getattr(course, "elective_group", None)
            elective_group_id = int(getattr(elective_group, "id", 0) or 0)
            if elective_group_id > 0:
                elective_group_required_by_id[elective_group_id] = int(
                    getattr(elective_group, "required_credits", 0) or 0
                )
        else:
            required_subject_ids.add(subject_id)
            required_subject_meta[subject_id] = int(getattr(subject, "credits", 0) or 0)

    foundation_subject_ids = set(required_subject_ids) | set(elective_subject_meta.keys())
    if not foundation_subject_ids:
        metrics["required_all_passed"] = True
        metrics["passed"] = True
        return metrics

    score_rows_qs = (
        ScoreRecord.objects.filter(
            student=student,
            section__subject_id__in=list(foundation_subject_ids),
        )
        .select_related("section", "section__subject")
        .order_by("section__subject_id", "-updated_at", "-id")
    )
    score_rows_qs = _exclude_auto_generated_score_records(score_rows_qs)
    score_rows = list(score_rows_qs)
    selected_attempts, _ = select_best_attempts_by_subject(score_rows, _score_total)

    passed_subject_ids = set()
    for subject_id, record in selected_attempts.items():
        total_score = _score_total(getattr(record, "process_score", None), getattr(record, "final_exam_score", None))
        if total_score is None or float(total_score) < 4:
            continue
        passed_subject_ids.add(int(subject_id or 0))

    required_total = len(required_subject_ids)
    required_passed = len(required_subject_ids & passed_subject_ids)
    required_total_credits = sum(int(required_subject_meta.get(subject_id) or 0) for subject_id in required_subject_ids)
    required_passed_credits = sum(
        int(required_subject_meta.get(subject_id) or 0)
        for subject_id in required_subject_ids
        if subject_id in passed_subject_ids
    )
    elective_passed_credits = sum(
        int(elective_subject_meta.get(subject_id) or 0)
        for subject_id in elective_subject_meta.keys()
        if subject_id in passed_subject_ids
    )
    elective_required_credits = sum(int(value or 0) for value in elective_group_required_by_id.values())
    if elective_required_credits <= 0:
        elective_required_credits = max(int(min_elective_credits or 0), 0)
    elective_counted_credits = min(int(elective_passed_credits), int(elective_required_credits))
    total_required_credits = int(required_total_credits) + int(elective_required_credits)
    completed_credits = int(required_passed_credits) + int(elective_counted_credits)

    metrics["required_total_subjects"] = int(required_total)
    metrics["required_passed_subjects"] = int(required_passed)
    metrics["required_total_credits"] = int(required_total_credits)
    metrics["required_passed_credits"] = int(required_passed_credits)
    metrics["required_all_passed"] = bool(required_passed >= required_total) if required_total > 0 else True
    metrics["elective_passed_credits"] = int(elective_passed_credits)
    metrics["elective_counted_credits"] = int(elective_counted_credits)
    metrics["elective_required_credits"] = int(elective_required_credits)
    metrics["total_required_credits"] = int(total_required_credits)
    metrics["completed_credits"] = int(completed_credits)
    metrics["passed"] = bool(
        metrics["required_all_passed"]
        and metrics["elective_passed_credits"] >= metrics["elective_required_credits"]
    )
    return metrics


def _parse_prerequisite_codes(raw_text):
    text = str(raw_text or "").strip()
    if not text:
        return []
    # Ưu tiên bắt các mã môn dạng ABC1234 kể cả khi được ngăn bởi khoảng trắng.
    code_matches = re.findall(r"\b[A-Za-z]{2,}\d{3,}\b", text)
    if code_matches:
        codes = []
        seen = set()
        for item in code_matches:
            code = str(item or "").strip().upper()
            if not code or code in seen:
                continue
            seen.add(code)
            codes.append(code)
        return codes
    parts = re.split(r"[,\n;/|]+", text)
    codes = []
    seen = set()
    for item in parts:
        code = str(item or "").strip().upper()
        if not code or code in seen:
            continue
        seen.add(code)
        codes.append(code)
    return codes


def _build_subject_label_map_by_codes(subject_codes):
    normalized_codes = {
        str(code or "").strip().upper()
        for code in (subject_codes or [])
        if str(code or "").strip()
    }
    if not normalized_codes:
        return {}
    rows = Subject.objects.filter(subject_code__in=list(normalized_codes)).values(
        "subject_code",
        "subject_name",
    )
    label_map = {}
    for row in rows:
        code = str(row.get("subject_code") or "").strip().upper()
        if not code:
            continue
        subject_name = str(row.get("subject_name") or "").strip()
        label_map[code] = f"{code} - {subject_name}" if subject_name else code
    for code in normalized_codes:
        label_map.setdefault(code, code)
    return label_map


CREDIT_FILTER_TEXT = {
    "all": "Hiển thị tất cả môn học",
    "tc1": "Các môn 1 tín chỉ",
    "tc2": "Các môn 2 tín chỉ",
    "tc3": "Các môn 3 tín chỉ",
    "tc4": "Các môn 4 tín chỉ",
}


STATUS_FILTER_TEXT = {
    "all": "Hiển thị tất cả môn học",
    "completed": "Hiển thị các môn đã hoàn thành",
    "studying": "Hiển thị các môn đang học",
    "not_started": "Hiển thị các môn chưa học",
    "debt": "Hiển thị các môn còn nợ",
}


def _normalize_credit_filter(value):
    normalized = str(value or "all").strip().lower()
    if normalized not in CREDIT_FILTER_TEXT:
        return "all"
    return normalized


def _normalize_status_filter(value):
    normalized = str(value or "all").strip().lower()
    if normalized not in STATUS_FILTER_TEXT:
        return "all"
    return normalized


def _credit_value_from_filter(credit_filter):
    if not str(credit_filter).startswith("tc"):
        return None
    try:
        return int(str(credit_filter).replace("tc", ""))
    except (TypeError, ValueError):
        return None


def _resolve_currently_studying_subject_ids(admin_student, subject_ids=None):
    """
    Nguồn logic thống nhất cho trạng thái "Đang học":
    - Sinh viên đã đăng ký chính thức (confirmed + active)
    - Lớp học phần có ít nhất một session đang hoạt động
    - Học kỳ của lớp đã được công bố lịch (SchedulePublication=published)
    """
    if not admin_student:
        return set()

    normalized_subject_ids = {
        int(subject_id)
        for subject_id in (subject_ids or [])
        if int(subject_id or 0) > 0
    }
    if not normalized_subject_ids:
        return set()

    published_terms = {
        (_normalize_academic_year(year), int(semester or 0))
        for year, semester in SchedulePublication.objects.filter(
            status=SchedulePublication.STATUS_PUBLISHED
        ).values_list("academic_year", "semester")
        if _normalize_academic_year(year) and int(semester or 0) > 0
    }
    if not published_terms:
        return set()

    registration_rows = list(
        SubjectRegistrationItem.objects.filter(
            registration__student=admin_student,
            registration__status=SubjectRegistration.STATUS_CONFIRMED,
            status=SubjectRegistrationItem.STATUS_ACTIVE,
            section__subject_id__in=normalized_subject_ids,
        ).values_list(
            "section_id",
            "section__subject_id",
            "section__academic_year",
            "section__semester",
        )
    )
    if not registration_rows:
        return set()

    section_ids = {int(section_id) for section_id, _, _, _ in registration_rows if int(section_id or 0) > 0}
    if not section_ids:
        return set()

    section_ids_with_sessions = set(
        OpenCourseSession.objects.filter(
            section_id__in=section_ids,
            is_active=True,
        ).values_list("section_id", flat=True)
    )
    if not section_ids_with_sessions:
        return set()

    studying_subject_ids = set()
    for section_id, subject_id, academic_year, semester in registration_rows:
        normalized_section_id = int(section_id or 0)
        normalized_subject_id = int(subject_id or 0)
        if normalized_section_id <= 0 or normalized_subject_id <= 0:
            continue
        if normalized_section_id not in section_ids_with_sessions:
            continue
        section_term_key = (_normalize_academic_year(academic_year), int(semester or 0))
        if section_term_key not in published_terms:
            continue
        studying_subject_ids.add(normalized_subject_id)

    return studying_subject_ids


def _empty_train_program_payload(profile, selected_major="", credit_filter="all", status_filter="all"):
    normalized_credit_filter = _normalize_credit_filter(credit_filter)
    normalized_status_filter = _normalize_status_filter(status_filter)
    major_text = selected_major or profile.get("major") or "Chưa có dữ liệu"
    return {
        "profile": {
            "full_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
            "current_major": str(profile.get("major") or "").strip(),
        },
        "program": {
            "id": 0,
            "major": major_text,
            "cohort": "--",
            "label": major_text,
        },
        "filters": {
            "majors": [],
            "academic_years": [],
            "semesters": [],
            "selected": {
                "major": selected_major,
                "academic_year": "",
                "semester": "",
                "credits": normalized_credit_filter,
                "status": normalized_status_filter,
            },
        },
        "progress": {
            "completed_credits": 0,
            "required_credits": 0,
            "remaining_credits": 0,
            "percent": 0,
        },
        "summary": {
            "semester_text": STATUS_FILTER_TEXT.get(
                normalized_status_filter,
                CREDIT_FILTER_TEXT.get(normalized_credit_filter, CREDIT_FILTER_TEXT["all"]),
            ),
            "credit_text": "TC",
        },
        "sections": [
            {
                "key": "dai_cuong",
                "title": "Kiến thức Đại cương",
                "completed_credits": 0,
                "total_credits": 0,
                "groups": [],
                "courses": [],
            },
            {
                "key": "co_so_nganh",
                "title": "Kiến thức Cơ sở ngành",
                "completed_credits": 0,
                "total_credits": 0,
                "groups": [],
                "courses": [],
            },
            {
                "key": "chuyen_nganh",
                "title": "Kiến thức Chuyên ngành",
                "completed_credits": 0,
                "total_credits": 0,
                "groups": [],
                "courses": [],
            },
        ],
    }


def _normalize_train_program_major_key(value):
    text = re.sub(r"\s+", " ", str(value or "").strip().lower())
    text = text.replace("&amp;", "&")
    text = re.sub(r"\s*&\s*", " & ", text)
    text = re.sub(r"\s+và\s+", " & ", text)
    text = re.sub(r"\s+va\s+", " & ", text)
    text = re.sub(r"\s+", " ", text).strip()
    alias_map = {
        "kĩ thuật phần mềm": "kỹ thuật phần mềm",
        "kỹ thuật phần mềm": "kỹ thuật phần mềm",
        "mạng máy tính & an toàn thông tin": "mạng máy tính & an toàn thông tin",
        "an toàn thông tin": "mạng máy tính & an toàn thông tin",
        "công nghệ thông tin": "mạng máy tính & an toàn thông tin",
        "môn học chung": "môn học chung",
        "tất cả chuyên ngành": "môn học chung",
        "robotics & trí tuệ nhân tạo": "robotics & trí tuệ nhân tạo",
        "khoa học dữ liệu": "khoa học dữ liệu",
        "thiết kế đồ họa": "thiết kế đồ họa",
        "thiết kế đồ hoạ": "thiết kế đồ họa",
        "hệ thống thông tin": "hệ thống thông tin",
    }
    return alias_map.get(text, text)


def _normalize_train_program_major_label(value):
    text = re.sub(r"\s+", " ", str(value or "").strip())
    if not text:
        return ""
    canonical_key = _normalize_train_program_major_key(text)
    canonical_labels = {
        "môn học chung": "Tất cả chuyên ngành",
        "robotics & trí tuệ nhân tạo": "Robotics & Trí tuệ nhân tạo",
        "khoa học dữ liệu": "Khoa học dữ liệu",
        "kỹ thuật phần mềm": "Kỹ thuật phần mềm",
        "thiết kế đồ họa": "Thiết kế đồ họa",
        "mạng máy tính & an toàn thông tin": "Mạng máy tính & An toàn thông tin",
        "hệ thống thông tin": "Hệ thống thông tin",
    }
    if canonical_key in canonical_labels:
        return canonical_labels[canonical_key]
    return text


def _train_program_major_aliases_for_key(major_key):
    alias_map = {
        "môn học chung": ["Môn học chung", "Tất cả chuyên ngành"],
        "robotics & trí tuệ nhân tạo": ["Robotics & Trí tuệ nhân tạo"],
        "khoa học dữ liệu": ["Khoa học dữ liệu"],
        "kỹ thuật phần mềm": ["Kỹ thuật phần mềm", "Kĩ thuật phần mềm"],
        "thiết kế đồ họa": ["Thiết kế đồ họa", "Thiết kế đồ hoạ"],
        "mạng máy tính & an toàn thông tin": [
            "Mạng máy tính & An toàn thông tin",
            "Mạng máy tính và an toàn thông tin",
            "An toàn thông tin",
            "Công nghệ thông tin",
        ],
        "hệ thống thông tin": ["Hệ thống thông tin"],
    }
    return alias_map.get(major_key, [major_key])


def _build_train_program_payload(request, credit_filter="all", status_filter="all"):
    profile = _resolve_student_profile(request)
    published_major = _resolve_student_published_major(profile.get("admin_student"))
    if published_major:
        profile = {**profile, "major": published_major}
    selected_major = str(request.GET.get("major", "")).strip()
    selected_academic_year = str(request.GET.get("academic_year", "")).strip()
    selected_semester = str(request.GET.get("semester", "")).strip()
    normalized_credit_filter = _normalize_credit_filter(credit_filter)
    normalized_status_filter = _normalize_status_filter(status_filter)

    published_programs_qs = TrainingProgram.objects.filter(is_published=True)
    cohort_hints = _extract_cohort_hints(profile.get("student_code", ""), profile.get("class_name", ""))
    scoped_programs_qs = published_programs_qs
    if cohort_hints:
        cohort_filter = Q()
        for hint in cohort_hints:
            hint_text = str(hint or "").strip()
            if hint_text:
                cohort_filter |= Q(cohort__iexact=hint_text)
        # Giữ ưu tiên lọc theo lớp/khóa cho mặc định ban đầu.
        # Khi người dùng đã chọn chuyên ngành cụ thể, cho phép đổi sang chuyên ngành khác.
        if cohort_filter and not selected_major:
            matched_qs = published_programs_qs.filter(cohort_filter)
            if matched_qs.exists():
                scoped_programs_qs = matched_qs

    major_options = {}
    # Dropdown chuyên ngành phải luôn cho phép xem/chọn đầy đủ chuyên ngành đã công bố.
    # Vì vậy nguồn option lấy từ toàn bộ chương trình đã publish, không khóa theo lớp/khóa.
    scoped_program_ids = list(published_programs_qs.values_list("id", flat=True))

    for item in TrainingProgramCourse.objects.filter(program_id__in=scoped_program_ids).values_list(
        "subject__major", flat=True
    ):
        raw_major = str(item or "").strip()
        if not raw_major:
            continue
        key = _normalize_train_program_major_key(raw_major)
        label = _normalize_train_program_major_label(raw_major)
        if not key or not label:
            continue
        if key not in major_options:
            major_options[key] = label

    for item in published_programs_qs.values_list("major", flat=True):
        raw_major = str(item or "").strip()
        if not raw_major:
            continue
        key = _normalize_train_program_major_key(raw_major)
        label = _normalize_train_program_major_label(raw_major)
        if not key or not label:
            continue
        if key not in major_options:
            major_options[key] = label

    if not major_options:
        # Fallback an toàn khi chưa có mapping theo lớp/khóa.
        for item in published_programs_qs.values_list("major", flat=True):
            raw_major = str(item or "").strip()
            if not raw_major:
                continue
            key = _normalize_train_program_major_key(raw_major)
            label = _normalize_train_program_major_label(raw_major)
            if not key or not label:
                continue
            if key not in major_options:
                major_options[key] = label

    preferred_major_order = [
        "môn học chung",
        "robotics & trí tuệ nhân tạo",
        "khoa học dữ liệu",
        "kỹ thuật phần mềm",
        "thiết kế đồ họa",
        "mạng máy tính & an toàn thông tin",
        "hệ thống thông tin",
    ]
    major_order_map = {value: index for index, value in enumerate(preferred_major_order)}
    majors_all = sorted(
        major_options.values(),
        key=lambda value: (
            major_order_map.get(_normalize_train_program_major_key(value), 999),
            str(value or "").lower(),
        ),
    )
    majors = [
        value
        for value in majors_all
        if _normalize_train_program_major_key(value) != "môn học chung"
    ]
    if not majors and majors_all:
        majors = list(majors_all)

    effective_major = _normalize_train_program_major_label(selected_major or profile.get("major") or "")
    if (
        not effective_major
        or _normalize_train_program_major_key(effective_major) == "môn học chung"
        or (majors and effective_major not in majors)
    ):
        effective_major = str(majors[0] or "").strip() if majors else effective_major
    effective_major_key = _normalize_train_program_major_key(effective_major)
    programs_qs = scoped_programs_qs.order_by("-updated_at", "-id")
    if effective_major_key:
        aliases = _train_program_major_aliases_for_key(effective_major_key)
        major_q = Q()
        for alias in aliases:
            alias_text = str(alias or "").strip()
            if not alias_text:
                continue
            major_q |= Q(major__iexact=alias_text)
            major_q |= Q(courses__subject__major__iexact=alias_text)
        if major_q:
            programs_qs = programs_qs.filter(major_q).distinct()

    programs = list(programs_qs)
    if not programs:
        payload = _empty_train_program_payload(
            profile,
            selected_major=effective_major,
            credit_filter=normalized_credit_filter,
            status_filter=normalized_status_filter,
        )
        fallback_header_major = str(effective_major or "").strip()
        if published_major:
            fallback_header_major = str(published_major or "").strip()
        payload["profile"]["header_major"] = fallback_header_major
        payload["filters"]["majors"] = majors
        payload["filters"]["academic_years"] = []
        payload["filters"]["semesters"] = []
        payload["filters"]["selected"]["major"] = effective_major
        payload["filters"]["selected"]["academic_year"] = selected_academic_year
        payload["filters"]["selected"]["semester"] = selected_semester
        payload["filters"]["selected"]["credits"] = normalized_credit_filter
        payload["filters"]["selected"]["status"] = normalized_status_filter
        return payload

    selected_program = programs[0]
    for hint in cohort_hints:
        matched = next(
            (
                program
                for program in programs
                if str(program.cohort or "").strip().lower() == hint.lower()
            ),
            None,
        )
        if matched:
            selected_program = matched
            break

    courses_qs = (
        TrainingProgramCourse.objects.filter(program=selected_program)
        .select_related("subject")
        .order_by("section_type", "display_order", "subject__subject_code")
    )
    courses = list(courses_qs)
    program_academic_year = _normalize_academic_year(selected_program.academic_year)
    expanded_program_years = _expand_program_academic_years(program_academic_year)
    academic_year_options = sorted(
        {
            _resolve_program_course_academic_year(program_academic_year, item.subject.academic_year)
            for item in courses
            if _resolve_program_course_academic_year(program_academic_year, item.subject.academic_year)
        },
        key=lambda value: _term_sort_key(value, 0),
    )
    if not academic_year_options and expanded_program_years:
        academic_year_options = list(expanded_program_years)
    semester_options = sorted(
        {
            *(
                int(item.subject.semester or 0)
                for item in courses
                if int(item.subject.semester or 0) > 0
            ),
        }
    )
    subject_ids = [item.subject_id for item in courses]
    if selected_academic_year and selected_academic_year not in academic_year_options:
        selected_academic_year = ""
    if selected_semester and selected_semester not in {str(item) for item in semester_options}:
        selected_semester = ""

    score_states = defaultdict(lambda: {"passed": False, "failed": False, "in_progress": False})
    studying_subject_ids = set()
    admin_student = profile.get("admin_student")
    if admin_student and subject_ids:
        records_qs = (
            ScoreRecord.objects.filter(student=admin_student, section__subject_id__in=subject_ids)
            .select_related("section", "section__subject")
            .order_by("-updated_at")
        )
        section_grading_type_map = _build_section_grading_type_map(
            [int(record.section_id or 0) for record in records_qs]
        )
        for record in records_qs:
            subject_id = record.section.subject_id
            state = score_states[subject_id]
            total_score = _score_total_for_record(record, section_grading_type_map)
            if total_score is None:
                state["in_progress"] = True
                continue
            if total_score >= 4:
                state["passed"] = True
            else:
                state["failed"] = True

        studying_subject_ids = _resolve_currently_studying_subject_ids(
            admin_student,
            subject_ids=subject_ids,
        )

    section_map = {
        "dai_cuong": {
            "key": "dai_cuong",
            "title": "Kiến thức Đại cương",
            "completed_credits": 0,
            "total_credits": 0,
            "groups": [],
            "courses": [],
        },
        "co_so_nganh": {
            "key": "co_so_nganh",
            "title": "Kiến thức Cơ sở ngành",
            "completed_credits": 0,
            "total_credits": 0,
            "groups": [],
            "courses": [],
        },
        "chuyen_nganh": {
            "key": "chuyen_nganh",
            "title": "Kiến thức Chuyên ngành",
            "completed_credits": 0,
            "total_credits": 0,
            "groups": [],
            "courses": [],
        },
    }

    status_labels = {
        "completed": "Đã đạt",
        "studying": "Đang học",
        "not_started": "Chưa học",
        "debt": "Còn nợ",
    }
    specialization_group_titles = [
        "Chuyên ngành Robotics và Trí tuệ nhân tạo",
        "Chuyên ngành Khoa học dữ liệu",
        "Chuyên ngành Kỹ thuật phần mềm",
        "Chuyên ngành Thiết kế đồ họa",
        "Chuyên ngành Mạng máy tính và an toàn thông tin",
        "Chuyên ngành Hệ thống thông tin",
    ]

    def _normalize_specialization_text(value):
        raw = str(value or "").strip().lower()
        normalized = unicodedata.normalize("NFKD", raw)
        normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
        normalized = normalized.replace("đ", "d").replace("Đ", "D")
        return re.sub(r"[^a-z0-9]+", " ", normalized).strip()

    specialization_alias_map = {
        "robotics va tri tue nhan tao": specialization_group_titles[0],
        "robotics tri tue nhan tao": specialization_group_titles[0],
        "khoa hoc du lieu": specialization_group_titles[1],
        "ky thuat phan mem": specialization_group_titles[2],
        "thiet ke do hoa": specialization_group_titles[3],
        "thiet ke do hoa va truyen thong da phuong tien": specialization_group_titles[3],
        "mang may tinh va an toan thong tin": specialization_group_titles[4],
        "mang may tinh an toan thong tin": specialization_group_titles[4],
        "he thong thong tin": specialization_group_titles[5],
    }

    def _resolve_specialization_group_title(raw_major_text):
        normalized_major = _normalize_specialization_text(raw_major_text)
        if not normalized_major:
            return ""
        if normalized_major in specialization_alias_map:
            return specialization_alias_map[normalized_major]
        for alias, title in specialization_alias_map.items():
            if normalized_major in alias or alias in normalized_major:
                return title
        return ""


    for item in courses:
        subject = item.subject
        subject_academic_year = _resolve_program_course_academic_year(program_academic_year, subject.academic_year)
        subject_semester = int(subject.semester or 0)
        if selected_academic_year and subject_academic_year != selected_academic_year:
            continue
        if selected_semester and str(subject_semester) != selected_semester:
            continue
        section_key = str(subject.knowledge_block or "").strip().lower()
        if section_key not in section_map:
            section_key = "chuyen_nganh"
        section_data = section_map[section_key]

        score_state = score_states.get(subject.id, {"passed": False, "failed": False, "in_progress": False})
        if score_state["passed"]:
            status = "completed"
        elif score_state["failed"]:
            status = "debt"
        elif subject.id in studying_subject_ids:
            status = "studying"
        else:
            status = "not_started"

        section_data["courses"].append(
            {
                "id": item.id,
                "subject_id": subject.id,
                "subject_code": subject.subject_code,
                "subject_name": subject.subject_name,
                "subject_major": str(subject.major or "").strip(),
                "credits": int(subject.credits or 0),
                "status": status,
                "status_label": status_labels[status],
                "is_currently_studying": bool(subject.id in studying_subject_ids),
                "section_type": str(item.section_type or TrainingProgramCourse.SECTION_MANDATORY),
                "section_type_label": (
                    "Bắt buộc"
                    if str(item.section_type or TrainingProgramCourse.SECTION_MANDATORY)
                    == TrainingProgramCourse.SECTION_MANDATORY
                    else "Tự chọn"
                ),
                "elective_group": {
                    "id": item.elective_group_id,
                    "group_code": str(item.elective_group.group_code or "").strip(),
                    "required_credits": int(item.elective_group.required_credits or 0),
                }
                if item.elective_group_id and item.elective_group
                else None,
                "mandatory_group": {
                    "id": item.mandatory_group_id,
                    "group_code": str(item.mandatory_group.group_code or "").strip(),
                    "required_credits": int(item.mandatory_group.required_credits or 0),
                }
                if item.mandatory_group_id and item.mandatory_group
                else None,
            }
        )

    all_courses = []
    for section_data in section_map.values():
        all_courses.extend(section_data["courses"])

    unique_courses_by_subject = {}
    for item in all_courses:
        subject_id = int(item.get("subject_id") or 0)
        if subject_id <= 0 or subject_id in unique_courses_by_subject:
            continue
        unique_courses_by_subject[subject_id] = item

    completed_credits = sum(
        int(item.get("credits") or 0)
        for item in unique_courses_by_subject.values()
        if str(item.get("status") or "") == "completed"
    )
    total_program_credits = sum(int(item.get("credits") or 0) for item in unique_courses_by_subject.values())

    credit_value_filter = _credit_value_from_filter(normalized_credit_filter)
    for section_data in section_map.values():
        all_section_courses = list(section_data["courses"])
        if credit_value_filter is not None:
            visible_courses = [
                course for course in all_section_courses if int(course.get("credits") or 0) == credit_value_filter
            ]
        else:
            visible_courses = all_section_courses
        if normalized_status_filter != "all":
            visible_courses = [
                course for course in visible_courses if str(course.get("status") or "") == normalized_status_filter
            ]
        section_data["courses"] = visible_courses
        section_data["completed_credits"] = sum(
            int(item["credits"]) for item in visible_courses if item["status"] == "completed"
        )
        section_data["total_credits"] = sum(int(item["credits"]) for item in visible_courses)

        mandatory_courses = [
            item
            for item in visible_courses
            if str(item.get("section_type") or TrainingProgramCourse.SECTION_MANDATORY)
            == TrainingProgramCourse.SECTION_MANDATORY
        ]
        elective_courses = [
            item
            for item in visible_courses
            if str(item.get("section_type") or "") == TrainingProgramCourse.SECTION_ELECTIVE
        ]

        groups = []
        mandatory_courses_by_group = defaultdict(list)
        ungrouped_mandatory_courses = []
        for course in mandatory_courses:
            mandatory_group = course.get("mandatory_group") or {}
            mandatory_group_id = int(mandatory_group.get("id") or 0)
            if mandatory_group_id > 0:
                mandatory_courses_by_group[mandatory_group_id].append(course)
            else:
                ungrouped_mandatory_courses.append(course)

        grouped_mandatory_meta = {}
        for course in all_section_courses:
            mandatory_group = course.get("mandatory_group") or {}
            mandatory_group_id = int(mandatory_group.get("id") or 0)
            if mandatory_group_id > 0 and mandatory_group_id not in grouped_mandatory_meta:
                grouped_mandatory_meta[mandatory_group_id] = {
                    "id": mandatory_group_id,
                    "group_code": str(mandatory_group.get("group_code") or "").strip(),
                    "required_credits": int(mandatory_group.get("required_credits") or 0),
                }

        if ungrouped_mandatory_courses:
            groups.append(
                {
                    "key": f"{section_data['key']}-mandatory",
                    "group_type": "mandatory",
                    "title": "Môn bắt buộc",
                    "required_credits": sum(int(item["credits"]) for item in ungrouped_mandatory_courses),
                    "actual_credits": sum(int(item["credits"]) for item in ungrouped_mandatory_courses),
                    "completed_credits": sum(
                        int(item["credits"]) for item in ungrouped_mandatory_courses if item["status"] == "completed"
                    ),
                    "courses": ungrouped_mandatory_courses,
                }
            )

        for group_id, group_meta in sorted(
            grouped_mandatory_meta.items(),
            key=lambda item: (str(item[1].get("group_code") or "").lower(), int(item[0])),
        ):
            group_courses = mandatory_courses_by_group.get(group_id, [])
            if not group_courses:
                continue
            groups.append(
                {
                    "key": f"{section_data['key']}-mandatory-{group_id}",
                    "group_type": "mandatory_group",
                    "title": str(group_meta.get("group_code") or f"Nhóm {group_id}"),
                    "required_credits": int(group_meta.get("required_credits") or 0),
                    "actual_credits": sum(int(item["credits"]) for item in group_courses),
                    "completed_credits": sum(
                        int(item["credits"]) for item in group_courses if item["status"] == "completed"
                    ),
                    "courses": group_courses,
                }
            )

        elective_courses_by_group = defaultdict(list)
        ungrouped_elective_courses = []
        for course in elective_courses:
            elective_group = course.get("elective_group") or {}
            elective_group_id = int(elective_group.get("id") or 0)
            if elective_group_id > 0:
                elective_courses_by_group[elective_group_id].append(course)
            else:
                ungrouped_elective_courses.append(course)

        grouped_elective_meta = {}
        for course in all_section_courses:
            elective_group = course.get("elective_group") or {}
            elective_group_id = int(elective_group.get("id") or 0)
            if elective_group_id > 0 and elective_group_id not in grouped_elective_meta:
                grouped_elective_meta[elective_group_id] = {
                    "id": elective_group_id,
                    "group_code": str(elective_group.get("group_code") or "").strip(),
                    "required_credits": int(elective_group.get("required_credits") or 0),
                }

        for group_id, group_meta in sorted(
            grouped_elective_meta.items(),
            key=lambda item: (str(item[1].get("group_code") or "").lower(), int(item[0])),
        ):
            group_courses = elective_courses_by_group.get(group_id, [])
            if not group_courses:
                continue
            group_code = str(group_meta.get("group_code") or "").strip()
            # Chỉ tách riêng block 0401 trong Kiến thức Chuyên ngành thành 6 chuyên ngành con.
            if section_data["key"] == "chuyen_nganh" and group_code == "0401":
                specialization_courses_map = {title: [] for title in specialization_group_titles}
                unmatched_courses = []
                for course in group_courses:
                    resolved_title = _resolve_specialization_group_title(course.get("subject_major"))
                    if resolved_title and resolved_title in specialization_courses_map:
                        specialization_courses_map[resolved_title].append(course)
                    else:
                        unmatched_courses.append(course)
                specialization_sections = []
                for specialization_title in specialization_group_titles:
                    specialization_courses = specialization_courses_map.get(specialization_title, [])
                    specialization_sections.append(
                        {
                            "title": specialization_title,
                            "actual_credits": sum(int(item["credits"]) for item in specialization_courses),
                            "completed_credits": sum(
                                int(item["credits"]) for item in specialization_courses if item["status"] == "completed"
                            ),
                            "courses": specialization_courses,
                        }
                    )
                if unmatched_courses:
                    specialization_sections.append(
                        {
                            "title": "Chưa phân loại chuyên ngành",
                            "actual_credits": sum(int(item["credits"]) for item in unmatched_courses),
                            "completed_credits": sum(
                                int(item["credits"]) for item in unmatched_courses if item["status"] == "completed"
                            ),
                            "courses": unmatched_courses,
                        }
                    )
                groups.append(
                    {
                        "key": f"{section_data['key']}-elective-{group_id}",
                        "group_type": "elective_group",
                        "title": group_code,
                        "required_credits": int(group_meta.get("required_credits") or 0),
                        "actual_credits": sum(int(item["credits"]) for item in group_courses),
                        "completed_credits": sum(
                            int(item["credits"]) for item in group_courses if item["status"] == "completed"
                        ),
                        "courses": group_courses,
                        "specialization_sections": specialization_sections,
                    }
                )
                continue
            groups.append(
                {
                    "key": f"{section_data['key']}-elective-{group_id}",
                    "group_type": "elective_group",
                    "title": str(group_meta.get("group_code") or f"Nhóm {group_id}"),
                    "required_credits": int(group_meta.get("required_credits") or 0),
                    "actual_credits": sum(int(item["credits"]) for item in group_courses),
                    "completed_credits": sum(
                        int(item["credits"]) for item in group_courses if item["status"] == "completed"
                    ),
                    "courses": group_courses,
                }
            )

        if ungrouped_elective_courses:
            groups.append(
                {
                    "key": f"{section_data['key']}-ungrouped-elective",
                    "group_type": "ungrouped_elective",
                    "title": "Môn tự chọn chưa gán nhóm",
                    "required_credits": sum(int(item["credits"]) for item in ungrouped_elective_courses),
                    "actual_credits": sum(int(item["credits"]) for item in ungrouped_elective_courses),
                    "completed_credits": sum(
                        int(item["credits"]) for item in ungrouped_elective_courses if item["status"] == "completed"
                    ),
                    "courses": ungrouped_elective_courses,
                }
            )

        section_data["groups"] = groups

    sections = [section_map["dai_cuong"], section_map["co_so_nganh"], section_map["chuyen_nganh"]]
    required_credits = int(selected_program.required_credits or 0) or total_program_credits
    remaining_credits = max(required_credits - completed_credits, 0)
    progress_percent = round((completed_credits * 100 / required_credits), 1) if required_credits > 0 else 0
    academic_year = _normalize_academic_year(selected_program.academic_year)
    program_label = f"{selected_program.major} - {selected_program.cohort}"
    if academic_year:
        program_label = f"{program_label} - {academic_year}"

    header_major = str(selected_program.major or "").strip()
    if published_major:
        header_major = str(published_major or "").strip()

    return {
        "profile": {
            "full_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
            "current_major": str(profile.get("major") or "").strip(),
            "header_major": header_major,
        },
        "program": {
            "id": selected_program.id,
            "major": selected_program.major,
            "cohort": selected_program.cohort,
            "academic_year": academic_year,
            "label": program_label,
        },
        "filters": {
            "majors": majors,
            "academic_years": academic_year_options,
            "semesters": [str(item) for item in semester_options],
            "selected": {
                "major": str(effective_major or selected_program.major or "").strip(),
                "academic_year": selected_academic_year,
                "semester": selected_semester,
                "credits": normalized_credit_filter,
                "status": normalized_status_filter,
            },
        },
        "progress": {
            "completed_credits": completed_credits,
            "required_credits": required_credits,
            "remaining_credits": remaining_credits,
            "percent": progress_percent,
        },
        "summary": {
            "semester_text": STATUS_FILTER_TEXT.get(
                normalized_status_filter,
                CREDIT_FILTER_TEXT.get(normalized_credit_filter, CREDIT_FILTER_TEXT["all"]),
            ),
            "credit_text": "TC",
        },
        "sections": sections,
    }


@login_required(login_url="webs:signin")
def train_program(request, semester="all"):
    payload = _build_train_program_payload(request, credit_filter="all", status_filter="all")
    context = {
        "semester": semester,
        "student_name": payload["profile"]["full_name"],
        "student_code": payload["profile"]["student_code"],
    }
    return render(request, "student/train-program/train-program.html", context)


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def train_program_dashboard_api(request):
    payload = _build_train_program_payload(
        request,
        credit_filter=request.GET.get("credits", "all"),
        status_filter=request.GET.get("status", "all"),
    )
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def home_dashboard_api(request):
    payload = _build_home_dashboard_payload(request)
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


# =========================================================
# course_status
# =========================================================
@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def course_status_dashboard_api(request):
    payload = _build_train_program_payload(
        request,
        credit_filter="all",
        status_filter=request.GET.get("status", "all"),
    )
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


@login_required(login_url="webs:signin")
def course_status(request, status="all"):
    profile = _resolve_student_profile(request)
    normalized_status_filter = _normalize_status_filter(status)

    status_text = {
        "all": "Hiển thị tất cả môn học",
        "completed": "Hiển thị các môn đã hoàn thành",
        "studying": "Hiển thị các môn đang học",
        "not_started": "Hiển thị các môn chưa học",
        "debt": "Hiển thị các môn còn nợ",
    }

    credit_text = {
        "all": "tc",
        "completed": "tc đã đạt",
        "studying": "tc đang học",
        "not_started": "tc chưa học",
        "debt": "tc còn nợ",
    }

    context = {
        "status": normalized_status_filter,
        "status_text": status_text.get(normalized_status_filter, "Hiển thị tất cả môn học"),
        "credit_text": credit_text.get(normalized_status_filter, "Tổng số tín chỉ"),
        "student_name": profile.get("full_name") or "Sinh viên",
        "student_code": profile.get("student_code") or "--",
    }

    return render(
        request,
        "student/train-program/filter-menu/course-status.html",
        context,
    )


# specialize
def specialize(request):
    return render(request, "student/train-program/filter-menu/specialize.html")


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def credits_dashboard_api(request):
    payload = _build_train_program_payload(
        request,
        credit_filter=request.GET.get("credits", "all"),
        status_filter="all",
    )
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


# credits
@login_required(login_url="webs:signin")
def credits(request, credits="all"):
    profile = _resolve_student_profile(request)
    normalized_credit_filter = _normalize_credit_filter(credits)

    credits_text = {
        "all": "Hiển thị tất cả môn học",
        "tc1": "Các môn 1 tín chỉ",
        "tc2": "Các môn 2 tín chỉ",
        "tc3": "Các môn 3 tín chỉ",
        "tc4": "Các môn 4 tín chỉ",
    }

    credit_text = {
        "all": "TC",
        "tc1": "TC",
        "tc2": "TC",
        "tc3": "TC",
        "tc4": "TC",
    }

    context = {
        "credits": normalized_credit_filter,
        "credits_text": credits_text.get(normalized_credit_filter, "Hiển thị tất cả môn học"),
        "credit_text": credit_text.get(normalized_credit_filter, "TC"),
        "student_name": profile.get("full_name") or "Sinh viên",
        "student_code": profile.get("student_code") or "--",
    }

    return render(
        request,
        "student/train-program/filter-menu/credits.html",
        context,
    )


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def term_filter_dashboard_api(request):
    payload = _build_train_program_payload(
        request,
        credit_filter="all",
        status_filter="all",
    )
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


@login_required(login_url="webs:signin")
def term_filter(request):
    profile = _resolve_student_profile(request)
    context = {
        "student_name": profile.get("full_name") or "Sinh viên",
        "student_code": profile.get("student_code") or "--",
    }

    return render(
        request,
        "student/train-program/filter-menu/term-filter.html",
        context,
    )


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def prerequisites_dashboard_api(request):
    base_payload = _build_train_program_payload(request, credit_filter="all", status_filter="all")
    program_info = base_payload.get("program") or {}
    program_id = int(program_info.get("id") or 0)
    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    web_student = profile.get("web_student")
    published_context = _resolve_student_published_major_context(admin_student)
    published_major = str(published_context.get("major") or "").strip()
    if not published_major and admin_student:
        published_major = str(getattr(admin_student, "major", "") or "").strip()
    profile_class_name = str(profile.get("class_name") or "").strip()
    profile_academic_year = _normalize_academic_year(profile.get("academic_year", ""))
    profile_major = str(profile.get("major") or "").strip()
    response_program = {
        **program_info,
        "major": published_major or str(program_info.get("major") or "").strip() or profile_major,
        "cohort": str(program_info.get("cohort") or "").strip() or profile_class_name,
        "academic_year": _normalize_academic_year(program_info.get("academic_year", "")) or profile_academic_year,
    }
    q = str(request.GET.get("q", "")).strip().lower()
    year = _normalize_academic_year(request.GET.get("academic_year", ""))
    semester_raw = str(request.GET.get("semester", "")).strip()
    try:
        semester = int(semester_raw) if semester_raw else 0
    except (TypeError, ValueError):
        semester = 0

    if program_id <= 0:
        return JsonResponse(
            {
                "profile": base_payload.get("profile") or {},
                "program": response_program,
                "filters": {
                    "years": [],
                    "semesters": [],
                    "selected": {
                        "academic_year": year,
                        "semester": semester,
                        "q": q,
                    },
                },
                "summary": {"total_courses": 0},
                "graph": {"nodes": [], "edges": []},
                "rows": [],
            },
            json_dumps_params={"ensure_ascii": False},
        )

    def _resolve_study_year_index(program_obj, subject_obj):
        raw_subject_year = str(getattr(subject_obj, "academic_year", "") or "").strip()
        if raw_subject_year.isdigit():
            value = int(raw_subject_year)
            if 1 <= value <= 10:
                return value
        resolved_year = _resolve_program_course_academic_year(
            getattr(program_obj, "academic_year", ""),
            raw_subject_year,
        )
        expanded_years = _expand_program_academic_years(getattr(program_obj, "academic_year", ""))
        normalized_resolved_year = _normalize_academic_year(resolved_year)
        if normalized_resolved_year and expanded_years:
            for index, year_value in enumerate(expanded_years, start=1):
                if _normalize_academic_year(year_value) == normalized_resolved_year:
                    return index
        return 0

    def _pick_program_by_major(major_text):
        normalized_major = str(major_text or "").strip()
        if not normalized_major:
            return None
        cohort_hints = []
        class_hints_sources = [
            str(profile.get("class_name") or "").strip(),
            str(getattr(web_student, "class_name", "") or "").strip(),
        ]
        for raw_class_name in class_hints_sources:
            if raw_class_name:
                # Ưu tiên tuyệt đối lớp thực tế đang lưu trên hồ sơ (ví dụ: 28TH1).
                cohort_hints.append(raw_class_name)
            cohort_hints.extend(_extract_cohort_hints(profile.get("student_code", ""), raw_class_name))
            class_text = str(raw_class_name or "").strip().upper()
            short_th_match = re.search(r"(\d{2}TH)(\d{1})\b", class_text, flags=re.IGNORECASE)
            if short_th_match:
                # Chỉ dùng dạng chuẩn hóa khi cần fallback nếu dữ liệu bảng khác format.
                cohort_hints.append(f"{short_th_match.group(1)}0{short_th_match.group(2)}".upper())
        unique_cohort_hints = []
        seen_hint_keys = set()
        for hint in cohort_hints:
            normalized_hint = str(hint or "").strip().upper()
            if not normalized_hint:
                continue
            key = normalized_hint.lower()
            if key in seen_hint_keys:
                continue
            seen_hint_keys.add(key)
            unique_cohort_hints.append(normalized_hint)

        programs = list(
            TrainingProgram.objects.filter(is_published=True, major__iexact=normalized_major).order_by("-updated_at", "-id")
        )
        if not programs:
            return None
        selected = programs[0]
        for hint in unique_cohort_hints:
            matched = next(
                (
                    item
                    for item in programs
                    if str(getattr(item, "cohort", "") or "").strip().lower() == str(hint or "").strip().lower()
                ),
                None,
            )
            if matched:
                selected = matched
                break
        return selected

    primary_program = (
        TrainingProgram.objects.filter(id=program_id, is_published=True).order_by("-updated_at", "-id").first()
        if program_id > 0
        else None
    )

    courses = []
    if published_major:
        published_major_key = _normalize_train_program_major_key(published_major)
        common_major_key = _normalize_train_program_major_key("Môn học chung")

        def _is_subject_in_published_track(subject_obj):
            subject_major_key = _normalize_train_program_major_key(getattr(subject_obj, "major", ""))
            if not subject_major_key:
                return True
            return subject_major_key in {published_major_key, common_major_key}

        legacy_major_candidates = [
            str(getattr(web_student, "major", "") or "").strip(),
            str(program_info.get("major") or "").strip(),
            str(profile.get("major") or "").strip(),
        ]
        legacy_major = ""
        for candidate in legacy_major_candidates:
            candidate_key = _normalize_train_program_major_key(candidate)
            if candidate_key and candidate_key != published_major_key:
                legacy_major = candidate
                break

        major_program = _pick_program_by_major(published_major) or primary_program
        common_program = _pick_program_by_major(legacy_major) if legacy_major else None
        if common_program is None:
            common_program = primary_program
        if common_program is None:
            common_program = _pick_program_by_major(str(program_info.get("major") or "").strip())

        merged_courses = []
        seen_subject_ids = set()
        seen_subject_codes = set()
        major_phase_count = 0

        def _append_courses_from_program(program_obj, include_year_indexes, subject_filter=None):
            if program_obj is None:
                return 0
            added_count = 0
            program_courses = list(
                TrainingProgramCourse.objects.filter(program=program_obj)
                .select_related("subject", "program")
                .order_by("display_order", "subject__subject_code")
            )
            for item in program_courses:
                subject_id = int(getattr(item, "subject_id", 0) or 0)
                subject_code = str(getattr(getattr(item, "subject", None), "subject_code", "") or "").strip().upper()
                if subject_id <= 0 or subject_id in seen_subject_ids:
                    continue
                if subject_code and subject_code in seen_subject_codes:
                    continue
                study_year_index = _resolve_study_year_index(program_obj, item.subject)
                if include_year_indexes(study_year_index):
                    if callable(subject_filter) and not bool(subject_filter(item.subject)):
                        continue
                    merged_courses.append(item)
                    seen_subject_ids.add(subject_id)
                    if subject_code:
                        seen_subject_codes.add(subject_code)
                    added_count += 1
            return added_count

        if major_program is not None:
            major_phase_count = _append_courses_from_program(
                major_program,
                lambda study_year_index: study_year_index >= 3 or study_year_index <= 0,
                subject_filter=_is_subject_in_published_track,
            )
        if major_phase_count <= 0 and primary_program is not None and (
            major_program is None or int(primary_program.id) != int(major_program.id)
        ):
            major_phase_count = _append_courses_from_program(
                primary_program,
                lambda study_year_index: study_year_index >= 3 or study_year_index <= 0,
                subject_filter=_is_subject_in_published_track,
            )

        if common_program is not None:
            _append_courses_from_program(common_program, lambda study_year_index: study_year_index in {1, 2})

        courses = merged_courses
        if not courses and primary_program is not None:
            courses = list(
                TrainingProgramCourse.objects.filter(program=primary_program)
                .select_related("subject", "program")
                .order_by("display_order", "subject__subject_code")
            )
    else:
        courses_qs = (
            TrainingProgramCourse.objects.filter(program_id=program_id)
            .select_related("subject", "program")
            .order_by("display_order", "subject__subject_code")
        )
        courses = list(courses_qs)
    codes_in_program = {
        str(item.subject.subject_code or "").strip().upper()
        for item in courses
        if str(item.subject.subject_code or "").strip()
    }

    course_terms = []
    course_term_by_subject_id = {}
    for item in courses:
        subject = item.subject
        subject_year = _resolve_program_course_academic_year(
            getattr(getattr(item, "program", None), "academic_year", "") or program_info.get("academic_year", ""),
            subject.academic_year,
        )
        subject_sem = int(subject.semester or 0)
        if subject_sem not in {1, 2, 3}:
            continue
        course_terms.append(
            {
                "subject_id": int(subject.id),
                "academic_year": subject_year,
                "semester": subject_sem,
            }
        )
        course_term_by_subject_id[int(subject.id)] = (subject_year, subject_sem)

    program_year = _normalize_academic_year(program_info.get("academic_year", ""))
    expanded_years = _expand_program_academic_years(program_year)
    section_years = sorted(
        {
            _normalize_academic_year(row.get("academic_year"))
            for row in course_terms
            if _normalize_academic_year(row.get("academic_year"))
        },
        reverse=True,
    )
    years = list(expanded_years)
    for year_item in section_years:
        if year_item not in years:
            years.append(year_item)

    if year and year not in years:
        year = ""

    semesters = sorted(
        {
            1,
            2,
            3,
            *(
                int(row.get("semester") or 0)
                for row in course_terms
                if int(row.get("semester") or 0) in {1, 2, 3}
                and (not year or _normalize_academic_year(row.get("academic_year")) == year)
            ),
        }
    )
    if semester > 0 and semester not in semesters:
        semester = 0

    status_by_code = {}
    for section in base_payload.get("sections") or []:
        for course in section.get("courses") or []:
            code = str(course.get("subject_code") or "").strip().upper()
            if not code:
                continue
            status_by_code[code] = {
                "status": str(course.get("status") or "not_started"),
                "status_label": str(course.get("status_label") or "Chưa học"),
            }

    def _normalize_search_text(value):
        raw = str(value or "").strip().lower()
        if not raw:
            return ""
        decomposed = unicodedata.normalize("NFD", raw)
        stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
        return re.sub(r"\s+", " ", stripped).strip()

    normalized_query = _normalize_search_text(q)

    nodes = []

    rows = []
    for item in courses:
        subject = item.subject
        code = str(subject.subject_code or "").strip().upper()
        if not code:
            continue
        name = str(subject.subject_name or "").strip()
        prerequisites = [
            prereq_code
            for prereq_code in _parse_prerequisite_codes(subject.prerequisites)
            if prereq_code in codes_in_program
        ]
        corequisites = [
            coreq_code
            for coreq_code in _parse_prerequisite_codes(subject.corequisites)
            if coreq_code in codes_in_program
        ]

        subject_term = course_term_by_subject_id.get(int(subject.id))
        if year and (not subject_term or _normalize_academic_year(subject_term[0]) != year):
            continue
        if semester > 0 and (not subject_term or int(subject_term[1]) != int(semester)):
            continue

        searchable_code = _normalize_search_text(code)
        searchable_name = _normalize_search_text(name)
        if normalized_query and normalized_query not in searchable_code and normalized_query not in searchable_name:
            continue

        status_info = status_by_code.get(code, {"status": "not_started", "status_label": "Chưa học"})
        node_item = {
            "subject_code": code,
            "subject_name": name,
            "credits": int(subject.credits or 0),
            "status": status_info["status"],
            "status_label": status_info["status_label"],
            "prerequisites": prerequisites,
            "corequisites": corequisites,
        }
        nodes.append(node_item)
        rows.append(node_item)

    visible_codes = {item["subject_code"] for item in nodes}
    edges = []
    seen_prereq_edges = set()
    seen_coreq_edges = set()

    for node in nodes:
        target_code = str(node.get("subject_code") or "").strip().upper()
        if not target_code:
            continue

        raw_prereqs = list(node.get("prerequisites") or [])
        raw_coreqs = list(node.get("corequisites") or [])

        filtered_prereqs = []
        seen_local_prereqs = set()
        for source_code in raw_prereqs:
            normalized_source = str(source_code or "").strip().upper()
            if (
                not normalized_source
                or normalized_source == target_code
                or normalized_source not in visible_codes
                or normalized_source in seen_local_prereqs
            ):
                continue
            seen_local_prereqs.add(normalized_source)
            filtered_prereqs.append(normalized_source)
            edge_key = (normalized_source, target_code)
            if edge_key in seen_prereq_edges:
                continue
            seen_prereq_edges.add(edge_key)
            edges.append({"from": normalized_source, "to": target_code, "type": "prerequisite"})
        node["prerequisites"] = filtered_prereqs

        filtered_coreqs = []
        seen_local_coreqs = set()
        for peer_code in raw_coreqs:
            normalized_peer = str(peer_code or "").strip().upper()
            if (
                not normalized_peer
                or normalized_peer == target_code
                or normalized_peer not in visible_codes
                or normalized_peer in seen_local_coreqs
            ):
                continue
            seen_local_coreqs.add(normalized_peer)
            filtered_coreqs.append(normalized_peer)
            pair = tuple(sorted([target_code, normalized_peer]))
            if pair in seen_coreq_edges:
                continue
            seen_coreq_edges.add(pair)
            edges.append({"from": pair[0], "to": pair[1], "type": "corequisite"})
        node["corequisites"] = filtered_coreqs

    rows.sort(key=lambda item: item["subject_code"])

    return JsonResponse(
        {
            "profile": base_payload.get("profile") or {},
            "program": response_program,
            "filters": {
                "years": years,
                "semesters": semesters,
                "selected": {
                    "academic_year": year,
                    "semester": semester,
                    "q": q,
                },
            },
            "summary": {"total_courses": len(rows)},
            "graph": {"nodes": nodes, "edges": edges},
            "rows": rows,
        },
        json_dumps_params={"ensure_ascii": False},
    )


# =========================================================
ROADMAP_KNOWLEDGE_BLOCK_VIEW = {
    Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH: {
        "label": "Chuyên ngành",
        "badge_class": "bg-blue-100 text-blue-600",
    },
    Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH: {
        "label": "Cơ sở ngành",
        "badge_class": "bg-green-200 text-green-600",
    },
    Subject.KNOWLEDGE_BLOCK_DAI_CUONG: {
        "label": "Đại cương",
        "badge_class": "bg-slate-200 text-slate-600",
    },
}

ROADMAP_RECOMMENDATION_GROUP_VIEW = {
    "retake": {
        "label": "Học lại",
        "description": "Môn còn nợ từ các học kỳ trước hoặc đã học nhưng chưa đạt.",
        "badge_class": "bg-rose-100 text-rose-700",
    },
    "mandatory": {
        "label": "Bắt buộc",
        "description": "Môn bắt buộc của học kỳ hiện tại theo CTĐT, đã đủ điều kiện học.",
        "badge_class": "bg-blue-100 text-blue-700",
    },
    "elective": {
        "label": "Tự chọn",
        "description": "Môn tự chọn phù hợp trong CTĐT của học kỳ hiện tại.",
        "badge_class": "bg-emerald-100 text-emerald-700",
    },
}
ROADMAP_RECOMMENDATION_GROUP_ORDER = ["retake", "mandatory", "elective"]
ROADMAP_TARGET_MAX_CREDITS = 20
ROADMAP_PUBLISHED_MAJOR_ELECTIVE_OVERRIDE_CODES_BY_SEMESTER = {
    1: {
        "robotics & trí tuệ nhân tạo": ["CHN0062", "INF1063"],
        "khoa học dữ liệu": ["CHN0062", "INF1063"],
        "kỹ thuật phần mềm": ["INF0653", "CHN0062"],
        "hệ thống thông tin": ["INF0653", "CHN0062"],
        "mạng máy tính & an toàn thông tin": ["INF0893", "CHN0062"],
        "thiết kế đồ họa": ["INF1413", "CHN0062"],
    },
    2: {
        "robotics & trí tuệ nhân tạo": ["INF1073", "INF1143"],
        "khoa học dữ liệu": ["INF1073", "INF1143"],
        "kỹ thuật phần mềm": ["INF0863", "INF1443"],
        "thiết kế đồ họa": ["INF1423", "INF1433"],
        "mạng máy tính & an toàn thông tin": ["INF0903", "INF1283"],
        "hệ thống thông tin": ["INF1053", "INF1363"],
    },
    3: {
        "robotics & trí tuệ nhân tạo": ["INF1203", "INF1213", "INF1473", "INF1083"],
        "khoa học dữ liệu": ["INF1463", "INF1473", "INF1023", "INF1203"],
        "kỹ thuật phần mềm": ["INF1303", "INF1263", "INF1353", "INF1203"],
        "thiết kế đồ họa": ["INF1483", "INF1493", "INF1502", "INF1203"],
        "mạng máy tính & an toàn thông tin": ["INF1243", "INF0953", "INF1273", "INF1203"],
        "hệ thống thông tin": ["INF1303", "INF0853", "INF1512", "INF1203"],
    },
}


def _empty_roadmap_recommendation_groups():
    groups = []
    for group_key in ROADMAP_RECOMMENDATION_GROUP_ORDER:
        meta = ROADMAP_RECOMMENDATION_GROUP_VIEW[group_key]
        groups.append(
            {
                "key": group_key,
                "label": meta["label"],
                "description": meta["description"],
                "badge_class": meta["badge_class"],
                "courses": [],
            }
        )
    return groups


def _resolve_roadmap_elective_override_codes(major_text, semester=0):
    major_key = _normalize_train_program_major_key(major_text)
    if not major_key:
        return []
    try:
        semester_value = int(semester or 0)
    except (TypeError, ValueError):
        semester_value = 0
    code_map = ROADMAP_PUBLISHED_MAJOR_ELECTIVE_OVERRIDE_CODES_BY_SEMESTER.get(semester_value, {})
    return [str(code).strip().upper() for code in code_map.get(major_key, []) if str(code).strip()]


def _roadmap_status_from_score_state(score_state, subject_id, studying_subject_ids):
    state = score_state or {"passed": False, "failed": False, "in_progress": False}
    if state.get("passed"):
        return "completed"
    if state.get("failed"):
        return "debt"
    # "Đang học" chỉ khi đã có lịch học thực tế hợp lệ.
    if int(subject_id or 0) in studying_subject_ids:
        return "studying"
    return "not_started"


def _resolve_average_credits_per_semester(program=None):
    setting = GeneralSetting.objects.order_by("-updated_at", "-id").first()
    for field_name in [
        "avg_credits_per_semester",
        "average_credits_per_semester",
        "recommended_credits_per_semester",
    ]:
        try:
            value = int(getattr(setting, field_name, 0) or 0)
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            return value
    if isinstance(program, TrainingProgram):
        try:
            total_credits = int(getattr(program, "required_credits", 0) or 0)
        except (TypeError, ValueError):
            total_credits = 0
        try:
            planned_semesters = int(getattr(program, "planned_semesters", 0) or 0)
        except (TypeError, ValueError):
            planned_semesters = 0
        if total_credits > 0 and planned_semesters > 0:
            return max(round(total_credits / planned_semesters), 1)
    return DEFAULT_AVG_CREDITS_PER_SEMESTER


def _format_remaining_years(remaining_years):
    years = max(round(float(remaining_years or 0), 1), 0)
    if years <= 0:
        return "0 năm"
    return f"{years:.1f} năm"


def _build_study_roadmap_payload(request, independent_term_by_roadmap=False):
    def _next_term_including_summer(academic_year, semester):
        year_text = _normalize_academic_year(academic_year)
        try:
            semester_value = int(semester or 0)
        except (TypeError, ValueError):
            semester_value = 0
        if not year_text or semester_value <= 0:
            return "", 0
        match = re.match(r"^(\d{4})-(\d{4})$", year_text)
        if semester_value == 1:
            return year_text, 2
        if semester_value == 2:
            return year_text, 3
        if semester_value == 3 and match:
            next_start = int(match.group(1)) + 1
            return f"{next_start}-{next_start + 1}", 1
        if semester_value == 3:
            return year_text, 1
        return year_text, 1

    def _resolve_next_roadmap_term_by_progress(student_obj):
        if not student_obj:
            return "", 0

        studied_term_keys = set()
        latest_score_term_key = None
        latest_confirmed_registration_term_key = None
        latest_pending_registration_term_key = None

        score_records_qs = (
            ScoreRecord.objects.filter(student=student_obj)
            .select_related("section")
            .order_by("-section__academic_year", "-section__semester", "-updated_at", "-id")
        )
        score_records_qs = _exclude_auto_generated_score_records(score_records_qs)
        score_records_qs = _filter_score_records_by_confirmed_registration(score_records_qs)
        for record in score_records_qs:
            year_text = _normalize_academic_year(getattr(getattr(record, "section", None), "academic_year", ""))
            try:
                semester_value = int(getattr(getattr(record, "section", None), "semester", 0) or 0)
            except (TypeError, ValueError):
                semester_value = 0
            if not year_text or semester_value <= 0:
                continue
            term_key = _term_sort_key(year_text, semester_value)
            studied_term_keys.add(term_key)
            if latest_score_term_key is None or term_key > latest_score_term_key:
                latest_score_term_key = term_key

        registrations_qs = SubjectRegistration.objects.filter(student=student_obj).order_by(
            "-academic_year", "-semester", "-updated_at", "-id"
        )
        for registration in registrations_qs:
            year_text = _normalize_academic_year(getattr(registration, "academic_year", ""))
            try:
                semester_value = int(getattr(registration, "semester", 0) or 0)
            except (TypeError, ValueError):
                semester_value = 0
            if not year_text or semester_value <= 0:
                continue
            term_key = _term_sort_key(year_text, semester_value)
            status_key = str(getattr(registration, "status", "") or "").strip().lower()
            if status_key == SubjectRegistration.STATUS_CONFIRMED:
                studied_term_keys.add(term_key)
                if latest_confirmed_registration_term_key is None or term_key > latest_confirmed_registration_term_key:
                    latest_confirmed_registration_term_key = term_key
            elif status_key == SubjectRegistration.STATUS_PENDING:
                studied_term_keys.add(term_key)
                if latest_pending_registration_term_key is None or term_key > latest_pending_registration_term_key:
                    latest_pending_registration_term_key = term_key

        anchor_term_key = (
            latest_score_term_key
            or latest_confirmed_registration_term_key
            or latest_pending_registration_term_key
        )
        if not anchor_term_key:
            return "", 0

        anchor_year = f"{int(anchor_term_key[0])}-{int(anchor_term_key[1])}"
        anchor_semester = int(anchor_term_key[2] or 0)
        candidate_year, candidate_semester = _next_term_including_summer(anchor_year, anchor_semester)
        max_hops = 24
        hop_count = 0
        while candidate_year and candidate_semester > 0 and hop_count < max_hops:
            candidate_key = _term_sort_key(candidate_year, candidate_semester)
            if candidate_key not in studied_term_keys:
                return candidate_year, candidate_semester
            candidate_year, candidate_semester = _next_term_including_summer(candidate_year, candidate_semester)
            hop_count += 1

        return candidate_year, candidate_semester

    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    web_student = profile.get("web_student")
    profile_major_before_switch = str(profile.get("major") or "").strip()
    profile_class_name = str(profile.get("class_name") or "").strip()
    profile_cohort_candidates = []
    if profile_class_name:
        profile_cohort_candidates.append(profile_class_name)
        class_text = profile_class_name.upper()
        short_th_match = re.search(r"(\d{2}TH)(\d{1})\b", class_text, flags=re.IGNORECASE)
        if short_th_match:
            profile_cohort_candidates.append(f"{short_th_match.group(1)}0{short_th_match.group(2)}".upper())
    profile_cohort_candidates.extend(_extract_cohort_hints(profile.get("student_code", ""), profile_class_name))
    profile_cohort_hints = []
    seen_profile_cohorts = set()
    for cohort in profile_cohort_candidates:
        normalized = str(cohort or "").strip().upper()
        if not normalized:
            continue
        key = normalized.lower()
        if key in seen_profile_cohorts:
            continue
        seen_profile_cohorts.add(key)
        profile_cohort_hints.append(normalized)
    profile_academic_year = _normalize_academic_year(profile.get("academic_year", ""))
    profile_year_match = re.match(r"^(\d{4})-(\d{4})$", profile_academic_year or "")
    if profile_year_match:
        profile_start_year = int(profile_year_match.group(1))
        current_year = f"{profile_start_year}-{profile_start_year + 1}"
    else:
        current_year = ""
    current_semester = 1
    lock_term_by_admin_open = False
    if not bool(independent_term_by_roadmap):
        admin_open_year, admin_open_semester = _resolve_current_registration_term()
        admin_open_year = _normalize_academic_year(admin_open_year)
        try:
            admin_open_semester = int(admin_open_semester or 0)
        except (TypeError, ValueError):
            admin_open_semester = 0
        lock_term_by_admin_open = bool(admin_open_year and admin_open_semester > 0)
        if lock_term_by_admin_open:
            current_year = admin_open_year
            current_semester = admin_open_semester
    if admin_student and not lock_term_by_admin_open:
        progress_year, progress_semester = _resolve_next_roadmap_term_by_progress(admin_student)
        if progress_year and int(progress_semester or 0) > 0:
            current_year = progress_year
            current_semester = int(progress_semester)
    published_context = _resolve_student_published_major_context(admin_student)
    published_major = str(published_context.get("major") or "").strip()
    # Roadmap phải bám chuyên ngành hiện tại của sinh viên trên hồ sơ.
    # Chỉ fallback sang major đã công bố khi hồ sơ hiện tại chưa có major.
    current_student_major = str(getattr(admin_student, "major", "") or "").strip() if admin_student else ""
    if not current_student_major and web_student:
        current_student_major = str(getattr(web_student, "major", "") or "").strip()
    if not current_student_major:
        current_student_major = profile_major_before_switch

    effective_major_for_roadmap = current_student_major or published_major
    if effective_major_for_roadmap:
        profile = {**profile, "major": effective_major_for_roadmap}

    # Override môn tự chọn phải theo chuyên ngành hiện tại của sinh viên.
    published_major_for_elective_override = str(effective_major_for_roadmap or "").strip()
    program = _resolve_student_program(profile)
    if program is None and published_major:
        legacy_major_candidates = [
            str(getattr(web_student, "major", "") or "").strip(),
            profile_major_before_switch,
        ]
        published_major_key = _normalize_train_program_major_key(published_major)
        for legacy_major in legacy_major_candidates:
            legacy_major_key = _normalize_train_program_major_key(legacy_major)
            if not legacy_major_key or legacy_major_key == published_major_key:
                continue
            fallback_profile = {**profile, "major": legacy_major}
            fallback_program = _resolve_student_program(fallback_profile)
            if fallback_program is not None:
                profile = fallback_profile
                program = fallback_program
                break
    if program is None:
        class_name = profile_class_name
        academic_year = _normalize_academic_year(profile.get("academic_year", ""))
        cohort_candidates = []
        if class_name:
            cohort_candidates.append(class_name)
            class_text = class_name.upper()
            short_th_match = re.search(r"(\d{2}TH)(\d{1})\b", class_text, flags=re.IGNORECASE)
            if short_th_match:
                cohort_candidates.append(f"{short_th_match.group(1)}0{short_th_match.group(2)}".upper())
        cohort_candidates.extend(_extract_cohort_hints(profile.get("student_code", ""), class_name))

        normalized_cohorts = []
        seen_cohorts = set()
        for cohort in cohort_candidates:
            normalized = str(cohort or "").strip()
            if not normalized:
                continue
            key = normalized.lower()
            if key in seen_cohorts:
                continue
            seen_cohorts.add(key)
            normalized_cohorts.append(normalized)

        fallback_qs = (
            TrainingProgram.objects.filter(is_published=True)
            .annotate(course_count=Count("courses"))
            .filter(course_count__gt=0)
        )
        if academic_year:
            fallback_qs = fallback_qs.filter(academic_year=academic_year)

        fallback_by_cohort = None
        for cohort in normalized_cohorts:
            fallback_by_cohort = fallback_qs.filter(cohort__iexact=cohort).order_by("-updated_at", "-id").first()
            if fallback_by_cohort is not None:
                break

        if fallback_by_cohort is None and not normalized_cohorts:
            fallback_by_cohort = fallback_qs.order_by("-updated_at", "-id").first()
        if fallback_by_cohort is not None:
            program = fallback_by_cohort
    specialization_gate = _resolve_specialization_gate_context(request, admin_student=admin_student)
    registration_year, registration_semester = _resolve_current_registration_term()
    registration_year = _normalize_academic_year(registration_year)
    try:
        registration_semester = int(registration_semester or 0)
    except (TypeError, ValueError):
        registration_semester = 0
    term_label = (
        f"Học kỳ {int(current_semester)} - {current_year}"
        if current_year and int(current_semester or 0) > 0
        else "Học kỳ hiện tại"
    )
    current_term_label = (
        f"Học kỳ {registration_semester} - {registration_year}"
        if registration_year and registration_semester > 0
        else term_label
    )
    if bool(independent_term_by_roadmap):
        # Trang study-roadmap phải hiển thị đúng kỳ roadmap theo tiến độ sinh viên,
        # không bị ghi đè bởi kỳ đăng ký mở toàn hệ thống.
        current_term_label = term_label
    academic_summary = (_build_academic_results_payload(request) or {}).get("summary") or {}
    try:
        student_required_credits = int(getattr(admin_student, "required_credits", 0) or 0)
    except (TypeError, ValueError):
        student_required_credits = 0
    fallback_required_credits = (
        student_required_credits
        if student_required_credits > 0
        else int(academic_summary.get("required_credits") or 0)
    )
    fallback_completed_credits = int(academic_summary.get("earned_credits") or 0)
    fallback_progress_percent = (
        round((fallback_completed_credits * 100 / fallback_required_credits), 1)
        if fallback_required_credits > 0
        else 0
    )
    fallback_remaining_credits = max(fallback_required_credits - fallback_completed_credits, 0)
    # Đồng bộ cách tính với luồng roadmap chuẩn: khung chuẩn 4 năm.
    fallback_standard_years = 4.0
    fallback_completion_ratio = (
        (fallback_completed_credits / fallback_required_credits)
        if fallback_required_credits > 0
        else 0.0
    )
    fallback_completion_ratio = max(0.0, min(float(fallback_completion_ratio), 1.0))
    fallback_remaining_years = round(
        max(min(fallback_standard_years * (1.0 - fallback_completion_ratio), fallback_standard_years), 0.0),
        1,
    )

    empty_payload = {
        "profile": {
            "full_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
        },
        "term": {
            "academic_year": current_year,
            "semester": int(current_semester or 0),
            "label": term_label,
            "current_label": current_term_label,
        },
        "summary": {
            "recommended_credits": 0,
            "slider_credits": 0,
            "max_credits": ROADMAP_TARGET_MAX_CREDITS,
            "registered_credits": 0,
            "available_to_add": 0,
            "completed_credits": fallback_completed_credits,
            "total_program_credits": fallback_required_credits,
            "required_credits": fallback_required_credits,
            "remaining_credits": fallback_remaining_credits,
            "progress_percent": fallback_progress_percent,
            "avg_credits_per_semester": _resolve_average_credits_per_semester(program),
            "remaining_years": fallback_remaining_years,
            "remaining_years_text": _format_remaining_years(fallback_remaining_years),
        },
        "recommended_groups": _empty_roadmap_recommendation_groups(),
        "recommended_courses": [],
    }

    if not program:
        return empty_payload

    courses = list(
        TrainingProgramCourse.objects.filter(program=program)
        .select_related("subject")
        .order_by("section_type", "display_order", "subject__subject_code")
    )
    if not courses:
        # Fallback đúng phạm vi roadmap: nếu CTĐT resolve ban đầu chưa có mapping môn,
        # thử lấy CTĐT có dữ liệu môn để tránh payload rỗng 0/0.
        major_text = str(profile.get("major") or "").strip()
        profile_academic_year = _normalize_academic_year(profile.get("academic_year", ""))
        fallback_program = None
        if major_text:
            major_fallback_qs = (
                TrainingProgram.objects.filter(is_published=True, major__iexact=major_text)
                .annotate(course_count=Count("courses"))
                .filter(course_count__gt=0)
            )
            if profile_cohort_hints:
                cohort_filter = Q()
                for hint in profile_cohort_hints:
                    cohort_filter |= Q(cohort__iexact=hint)
                major_fallback_qs = major_fallback_qs.filter(cohort_filter)
            fallback_program = major_fallback_qs.order_by("-updated_at", "-id").first()
        if fallback_program is None and profile_academic_year:
            year_fallback_qs = (
                TrainingProgram.objects.filter(
                    is_published=True,
                    academic_year=profile_academic_year,
                )
                .annotate(course_count=Count("courses"))
                .filter(course_count__gt=0)
            )
            if profile_cohort_hints:
                cohort_filter = Q()
                for hint in profile_cohort_hints:
                    cohort_filter |= Q(cohort__iexact=hint)
                year_fallback_qs = year_fallback_qs.filter(cohort_filter)
            fallback_program = year_fallback_qs.order_by("-updated_at", "-id").first()
        if fallback_program is None:
            if not profile_cohort_hints:
                fallback_program = (
                    TrainingProgram.objects.filter(is_published=True)
                    .annotate(course_count=Count("courses"))
                    .filter(course_count__gt=0)
                    .order_by("-updated_at", "-id")
                    .first()
                )
        if fallback_program is not None:
            program = fallback_program
            courses = list(
                TrainingProgramCourse.objects.filter(program=program)
                .select_related("subject")
                .order_by("section_type", "display_order", "subject__subject_code")
            )
    if not courses:
        # Fallback cuối: nếu không có dữ liệu môn trong CTĐT, vẫn hiển thị đề xuất cơ bản
        # từ các lớp mở thật theo học kỳ cấu hình để UI không bị trống.
        year_text = _normalize_academic_year(current_year)
        try:
            semester_value = int(current_semester or 0)
        except (TypeError, ValueError):
            semester_value = 0

        if not year_text or semester_value <= 0:
            return empty_payload

        sections_qs = (
            OpenCourseSection.objects.select_related("subject")
            .filter(
                status=OpenCourseSection.STATUS_OPEN,
                subject__is_active=True,
                academic_year=year_text,
                semester=semester_value,
            )
            .order_by("subject__subject_code", "class_code", "id")
        )
        sections_qs = _exclude_auto_generated_sections(sections_qs)

        major_text = str(profile.get("major") or "").strip()
        if major_text:
            sections_qs = sections_qs.filter(
                Q(subject__major__iexact=major_text) | Q(subject__major__iexact="Môn học chung")
            )

        sections = list(sections_qs)

        sections_by_subject_id = {}
        for section in sections:
            subject_id = int(getattr(section, "subject_id", 0) or 0)
            if subject_id > 0 and subject_id not in sections_by_subject_id:
                sections_by_subject_id[subject_id] = section

        passed_codes = set()
        if admin_student:
            records_qs = (
                ScoreRecord.objects.filter(student=admin_student)
                .select_related("section", "section__subject")
                .order_by("-updated_at", "-id")
            )
            records_qs = _exclude_auto_generated_score_records(records_qs)
            records_qs = _filter_score_records_by_confirmed_registration(records_qs)
            for record in records_qs:
                total_score = _score_total(record.process_score, record.final_exam_score)
                if total_score is not None and total_score >= 4:
                    passed_codes.add(str(record.section.subject.subject_code or "").strip().upper())

        registered_subject_ids = set()
        if admin_student:
            registered_subject_ids = {
                int(subject_id)
                for subject_id in SubjectRegistrationItem.objects.filter(
                    registration__student=admin_student,
                    registration__academic_year=year_text,
                    registration__semester=semester_value,
                    registration__status__in=[
                        SubjectRegistration.STATUS_PENDING,
                        SubjectRegistration.STATUS_CONFIRMED,
                    ],
                    status=SubjectRegistrationItem.STATUS_ACTIVE,
                ).values_list("section__subject_id", flat=True)
                if int(subject_id or 0) > 0
            }

        registration_opened_by_admin = _is_registration_opened_by_admin(
            program=program,
            academic_year=year_text,
            semester=semester_value,
            profile=profile,
        )
        max_credits = _resolve_registration_max_credits(
            program=program,
            academic_year=year_text,
            semester=semester_value,
            profile=profile,
        )
        max_credits = max(min(int(max_credits or ROADMAP_TARGET_MAX_CREDITS), ROADMAP_TARGET_MAX_CREDITS), 1)
        credit_totals = (
            _resolve_registration_credit_totals(admin_student, year_text, semester_value)
            if admin_student
            else {"total_credits": 0}
        )
        registered_credits = int(credit_totals.get("total_credits") or 0)

        dependency_codes = set()
        for section in sections_by_subject_id.values():
            subject = getattr(section, "subject", None)
            dependency_codes.update(_parse_prerequisite_codes(getattr(subject, "prerequisites", "")))
            dependency_codes.update(_parse_prerequisite_codes(getattr(subject, "corequisites", "")))
        subject_label_map = _build_subject_label_map_by_codes(dependency_codes)

        payload_courses = []
        for subject_id, section in sections_by_subject_id.items():
            subject = section.subject
            subject_code = str(subject.subject_code or "").strip().upper()
            if subject_code in passed_codes:
                continue

            prerequisite_codes = _parse_prerequisite_codes(subject.prerequisites)
            missing_prerequisites = [code for code in prerequisite_codes if code and code not in passed_codes]
            prerequisite_recommendation_lines = []
            for code in missing_prerequisites:
                normalized_code = str(code or "").strip().upper()
                label_text = normalized_code
                prerequisite_recommendation_lines.append(f"Khuyến nghị môn học trước {label_text}")
            corequisite_codes = _parse_prerequisite_codes(subject.corequisites)
            corequisite_recommendation_lines = [
                f"Nên học cùng {subject_label_map.get(str(code or '').strip().upper(), str(code or '').strip().upper())}"
                for code in corequisite_codes
                if code
            ]
            is_registered = subject_id in registered_subject_ids
            can_register = bool(not is_registered)

            if is_registered:
                action_label = "Đã đăng ký"
                action_class = "bg-emerald-100 text-emerald-700"
                action_icon = "check_circle"
            elif can_register and registration_opened_by_admin:
                action_label = "Thêm"
                action_class = "bg-primary text-white"
                action_icon = "add_circle"
            else:
                action_label = "Chờ mở đăng ký"
                action_class = "bg-slate-200 text-slate-600"
                action_icon = "event_busy"

            knowledge_view = ROADMAP_KNOWLEDGE_BLOCK_VIEW.get(
                str(subject.knowledge_block or "").strip().lower(),
                ROADMAP_KNOWLEDGE_BLOCK_VIEW[Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH],
            )

            payload_courses.append(
                {
                    "subject_code": str(subject.subject_code or "").strip(),
                    "subject_name": str(subject.subject_name or "").strip(),
                    "subject_id": subject_id,
                    "credits": int(subject.credits or 0),
                    "knowledge_block_label": knowledge_view["label"],
                    "knowledge_block_badge_class": knowledge_view["badge_class"],
                    "action_label": action_label,
                    "action_badge_class": action_class,
                    "action_icon": action_icon,
                    "status": "not_started",
                    "has_open_section": True,
                    "is_in_cart": False,
                    "is_registered": is_registered,
                    "can_add_to_cart": bool(can_register and registration_opened_by_admin),
                    "is_specialization_subject": bool(_is_specialization_subject(subject)),
                    "specialization_locked": False,
                    "specialization_lock_reason": "",
                    "registration_open": bool(registration_opened_by_admin),
                    "preferred_section_id": int(section.id or 0),
                    "add_mode": "section",
                    "open_section_count": 1,
                    "wishlist_registered_count": 0,
                    "show_high_demand_hint": False,
                    "high_demand_hint_text": "",
                    "high_demand_threshold": int(ROADMAP_WISHLIST_HIGH_DEMAND_THRESHOLD),
                    "prerequisite_codes": prerequisite_codes,
                    "missing_prerequisites": missing_prerequisites,
                    "corequisite_codes": corequisite_codes,
                    "prerequisite_recommendation_lines": prerequisite_recommendation_lines,
                    "corequisite_recommendation_lines": corequisite_recommendation_lines,
                    "opening_status_label": "Đang mở",
                    "opening_status_badge_class": "bg-emerald-100 text-emerald-700",
                    "registration_mode_label": "Đăng ký chính thức",
                    "recommendation_group_key": "mandatory",
                    "recommendation_group_label": ROADMAP_RECOMMENDATION_GROUP_VIEW["mandatory"]["label"],
                    "recommendation_group_badge_class": ROADMAP_RECOMMENDATION_GROUP_VIEW["mandatory"]["badge_class"],
                }
            )

        payload_courses.sort(
            key=lambda row: (
                0 if row.get("can_add_to_cart") else 1,
                int(row.get("credits") or 0) * -1,
                str(row.get("subject_code") or ""),
            )
        )

        if not payload_courses:
            subject_qs = Subject.objects.filter(is_active=True, semester=semester_value).order_by(
                "subject_code",
                "id",
            )
            if major_text:
                subject_qs = subject_qs.filter(
                    Q(major__iexact=major_text) | Q(major__iexact="Môn học chung")
                )
            candidate_subjects = list(subject_qs[:30])
            if not candidate_subjects:
                # Fallback rộng hơn khi dữ liệu môn theo ngành/kỳ chưa được chuẩn hóa.
                candidate_subjects = list(
                    Subject.objects.filter(is_active=True).order_by("semester", "subject_code", "id")[:30]
                )
            for subject in candidate_subjects:
                subject_code = str(subject.subject_code or "").strip().upper()
                if not subject_code:
                    continue
                is_passed = subject_code in passed_codes
                knowledge_view = ROADMAP_KNOWLEDGE_BLOCK_VIEW.get(
                    str(subject.knowledge_block or "").strip().lower(),
                    ROADMAP_KNOWLEDGE_BLOCK_VIEW[Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH],
                )
                payload_courses.append(
                    {
                        "subject_code": str(subject.subject_code or "").strip(),
                        "subject_name": str(subject.subject_name or "").strip(),
                        "subject_id": int(subject.id or 0),
                        "credits": int(subject.credits or 0),
                        "knowledge_block_label": knowledge_view["label"],
                        "knowledge_block_badge_class": knowledge_view["badge_class"],
                        "action_label": "Đã đạt" if is_passed else "Chưa mở lớp",
                        "action_badge_class": (
                            "bg-emerald-100 text-emerald-700" if is_passed else "bg-slate-200 text-slate-600"
                        ),
                        "action_icon": "check_circle" if is_passed else "schedule",
                        "status": "completed" if is_passed else "not_started",
                        "has_open_section": False,
                        "is_in_cart": False,
                        "is_registered": False,
                        "can_add_to_cart": False,
                        "is_specialization_subject": bool(_is_specialization_subject(subject)),
                        "specialization_locked": False,
                        "specialization_lock_reason": "",
                        "registration_open": bool(registration_opened_by_admin),
                        "preferred_section_id": 0,
                        "add_mode": "section",
                        "open_section_count": 0,
                        "wishlist_registered_count": 0,
                        "show_high_demand_hint": False,
                        "high_demand_hint_text": "",
                        "high_demand_threshold": int(ROADMAP_WISHLIST_HIGH_DEMAND_THRESHOLD),
                        "prerequisite_codes": [],
                        "missing_prerequisites": [],
                        "corequisite_codes": [],
                        "opening_status_label": "Chưa mở lớp",
                        "opening_status_badge_class": "bg-slate-200 text-slate-600",
                        "registration_mode_label": "Chờ mở lớp",
                        "recommendation_group_key": "mandatory",
                        "recommendation_group_label": ROADMAP_RECOMMENDATION_GROUP_VIEW["mandatory"]["label"],
                        "recommendation_group_badge_class": ROADMAP_RECOMMENDATION_GROUP_VIEW["mandatory"]["badge_class"],
                    }
                )
            payload_courses.sort(
                key=lambda row: (
                    int(row.get("credits") or 0) * -1,
                    str(row.get("subject_code") or ""),
                )
            )

        groups = _empty_roadmap_recommendation_groups()
        for group in groups:
            if str(group.get("key") or "") == "mandatory":
                group["courses"] = payload_courses

        fallback_payload = dict(empty_payload)
        fallback_payload["summary"] = {
            **(empty_payload.get("summary") or {}),
            "max_credits": int(max(max_credits or ROADMAP_TARGET_MAX_CREDITS, 1)),
            "registered_credits": max(int(registered_credits or 0), 0),
            "slider_credits": max(int(registered_credits or 0), 0),
            "available_to_add": max(int(max_credits or ROADMAP_TARGET_MAX_CREDITS) - int(registered_credits or 0), 0),
            "recommended_credits": sum(
                int(item.get("credits") or 0) for item in payload_courses if bool(item.get("can_add_to_cart"))
            ),
            "registration_open": bool(registration_opened_by_admin),
        }
        fallback_payload["recommended_groups"] = groups
        fallback_payload["recommended_courses"] = payload_courses
        return fallback_payload

    base_year, base_semester = current_year, current_semester
    # Học kỳ roadmap bám theo CTĐT + tiến độ điểm riêng của sinh viên, không ép cứng toàn hệ thống.
    current_year, current_semester = base_year, base_semester
    subject_ids = [item.subject_id for item in courses]
    is_preview_next_term = False
    failed_previous_term_subject_ids = set()
    program_academic_year = _normalize_academic_year(getattr(program, "academic_year", ""))
    course_contexts = []
    for item in courses:
        subject = item.subject
        resolved_year = _resolve_program_course_academic_year(program_academic_year, subject.academic_year)
        normalized_subject_year = _normalize_academic_year(resolved_year)
        subject_semester = int(subject.semester or 0)
        term_key = None
        if normalized_subject_year and subject_semester > 0:
            term_key = _term_sort_key(normalized_subject_year, subject_semester)
        course_contexts.append(
            {
                "program_course": item,
                "subject_id": int(subject.id),
                "subject_code": str(subject.subject_code or "").strip().upper(),
                "subject_semester": subject_semester,
                "subject_year": normalized_subject_year,
                "term_key": term_key,
            }
        )

    available_terms = sorted(
        {
            term_key
            for term_key in (ctx.get("term_key") for ctx in course_contexts)
            if term_key and isinstance(term_key, tuple) and len(term_key) == 3 and int(term_key[2] or 0) > 0
        }
    )

    # Roadmap theo từng sinh viên:
    # - Ưu tiên kỳ chưa "chốt điểm" gần nhất để bám sát kỳ đang học thực tế.
    # - Nếu tất cả kỳ đã chốt thì giữ kỳ cuối của CTĐT.
    if available_terms and admin_student and not lock_term_by_admin_open:
        def _term_study_state(year_value, semester_value):
            if _is_term_scores_finalized_for_student(admin_student, year_value, semester_value):
                return True, True
            term_records = ScoreRecord.objects.filter(
                student=admin_student,
                section__academic_year=str(year_value or "").strip(),
                section__semester=int(semester_value or 0),
            )
            term_records = _exclude_auto_generated_score_records(term_records)
            term_records = _filter_score_records_by_confirmed_registration(term_records)
            if not term_records.exists():
                return False, False
            has_missing_component = term_records.filter(
                Q(process_score__isnull=True) | Q(final_exam_score__isnull=True)
            ).exists()
            return not has_missing_component, True

        resolved_term_key = available_terms[-1]
        latest_unfinished_with_data = None
        for term_key in reversed(available_terms):
            term_year = f"{int(term_key[0])}-{int(term_key[1])}"
            term_semester = int(term_key[2] or 0)
            is_finalized, has_study_data = _term_study_state(term_year, term_semester)
            if has_study_data and not is_finalized:
                latest_unfinished_with_data = term_key
                break

        if latest_unfinished_with_data is not None:
            resolved_term_key = latest_unfinished_with_data
        else:
            for term_key in available_terms:
                term_year = f"{int(term_key[0])}-{int(term_key[1])}"
                term_semester = int(term_key[2] or 0)
                is_finalized, _has_study_data = _term_study_state(term_year, term_semester)
                if not is_finalized:
                    resolved_term_key = term_key
                    break

        current_year = f"{int(resolved_term_key[0])}-{int(resolved_term_key[1])}"
        current_semester = int(resolved_term_key[2] or 0)
    elif available_terms and not lock_term_by_admin_open:
        resolved_term_key = available_terms[0]
        if profile_cohort_hints:
            cohort_open_sections_qs = OpenCourseSection.objects.filter(status=OpenCourseSection.STATUS_OPEN)
            cohort_open_sections_qs = _exclude_auto_generated_sections(cohort_open_sections_qs)
            cohort_filter = Q()
            for hint in profile_cohort_hints:
                cohort_filter |= Q(cohort__iexact=str(hint or "").strip())
            cohort_latest = (
                cohort_open_sections_qs.filter(cohort_filter)
                .exclude(academic_year="")
                .exclude(semester__lte=0)
                .order_by("-academic_year", "-semester")
                .values("academic_year", "semester")
                .first()
            )
            if cohort_latest:
                cohort_year = _normalize_academic_year(cohort_latest.get("academic_year"))
                try:
                    cohort_semester = int(cohort_latest.get("semester") or 0)
                except (TypeError, ValueError):
                    cohort_semester = 0
                cohort_term_key = None
                if cohort_year and cohort_semester > 0:
                    cohort_term_key = _term_sort_key(cohort_year, cohort_semester)
                if cohort_term_key in available_terms:
                    resolved_term_key = cohort_term_key
        current_year = f"{int(resolved_term_key[0])}-{int(resolved_term_key[1])}"
        current_semester = int(resolved_term_key[2] or 0)
    else:
        fallback_year, fallback_semester = _resolve_current_registration_term()
        current_year = _normalize_academic_year(current_year or fallback_year)
        try:
            current_semester = int(current_semester or fallback_semester or 1)
        except (TypeError, ValueError):
            current_semester = 1

    normalized_current_year = _normalize_academic_year(current_year)
    current_term_key = None
    current_frame_subject_ids = set()
    if current_semester > 0:
        if normalized_current_year:
            current_term_key = _term_sort_key(normalized_current_year, current_semester)
            current_frame_subject_ids = {
                int(ctx["subject_id"])
                for ctx in course_contexts
                if ctx.get("term_key") == current_term_key
            }
        # Chỉ fallback theo "cùng số học kỳ" khi hệ thống không có năm học hiện tại.
        # Nếu đã có current_academic_year thì không được kéo môn từ năm học khác sang.
        if not normalized_current_year and not current_frame_subject_ids:
            current_frame_subject_ids = {
                int(ctx["subject_id"])
                for ctx in course_contexts
                if int(ctx.get("subject_semester") or 0) == int(current_semester)
            }
    has_previous_curriculum_term = False
    if current_term_key:
        has_previous_curriculum_term = any(
            ctx.get("term_key") and ctx["term_key"] < current_term_key
            for ctx in course_contexts
        )
    elif current_semester > 0:
        has_previous_curriculum_term = any(
            int(ctx.get("subject_semester") or 0) > 0
            and int(ctx.get("subject_semester") or 0) < int(current_semester)
            for ctx in course_contexts
        )
    show_retake_group = bool(has_previous_curriculum_term)

    score_states = defaultdict(lambda: {"passed": False, "failed": False, "in_progress": False})
    passed_codes = set()

    if admin_student and subject_ids:
        records_qs = (
            ScoreRecord.objects.filter(student=admin_student, section__subject_id__in=subject_ids)
            .select_related("section", "section__subject")
            .order_by("-updated_at")
        )
        for record in records_qs:
            subject_id = int(record.section.subject_id)
            total_score = _score_total(record.process_score, record.final_exam_score)
            if total_score is None:
                score_states[subject_id]["in_progress"] = True
                continue
            if total_score >= 4:
                score_states[subject_id]["passed"] = True
                passed_codes.add(str(record.section.subject.subject_code or "").strip().upper())
            else:
                score_states[subject_id]["failed"] = True

    has_debt_subjects = any(bool(state.get("failed")) for state in score_states.values())
    show_retake_group = bool(has_previous_curriculum_term or has_debt_subjects)

    if current_year and current_semester > 0:
        term_label = f"Học kỳ {current_semester} - {current_year}"
        sections_qs = OpenCourseSection.objects.select_related("subject").filter(
            status=OpenCourseSection.STATUS_OPEN,
            subject__is_active=True,
            academic_year=current_year,
            semester=current_semester,
        )
        sections_qs = _exclude_auto_generated_sections(sections_qs)
    else:
        sections_qs = OpenCourseSection.objects.none()
        term_label = "Chưa cấu hình học kỳ đăng ký"
    # Không l?c c?ng theo chuyên ngành ? roadmap.
    # Danh sách môn roadmap đã giới hạn theo CTĐT của sinh viên (subject_ids),
    # nên cần giữ lại cả các môn "mở thật" như Môn học chung nếu có trong CTĐT.

    sections_by_subject = defaultdict(list)
    for section in sections_qs.filter(subject_id__in=subject_ids):
        sections_by_subject[int(section.subject_id)].append(section)
    open_subject_ids = set(sections_by_subject.keys())
    registration_opened_by_admin = _is_registration_opened_by_admin(
        program=program,
        academic_year=current_year,
        semester=current_semester,
        profile=profile,
    )

    studying_subject_ids = {
        int(subject_id)
        for subject_id, state in score_states.items()
        if state.get("in_progress")
    }
    selected_subject_ids = set()
    selected_subject_codes = set()
    registered_subject_ids = set()
    registered_subject_codes = set()
    selected_credits = 0
    if admin_student and current_year and current_semester > 0:
        confirmed_items_qs = SubjectRegistrationItem.objects.filter(
            registration__student=admin_student,
            registration__academic_year=current_year,
            registration__semester=current_semester,
            registration__status=SubjectRegistration.STATUS_CONFIRMED,
            status=SubjectRegistrationItem.STATUS_ACTIVE,
            section__subject_id__in=subject_ids,
        )
        confirmed_subject_ids = confirmed_items_qs.values_list("section__subject_id", flat=True)
        registered_subject_ids.update(int(subject_id) for subject_id in confirmed_subject_ids)
        registered_subject_codes.update(
            str(code or "").strip().upper()
            for code in confirmed_items_qs.values_list("section__subject__subject_code", flat=True)
            if str(code or "").strip()
        )

        pending_registration = _pending_registration_for_term(admin_student, current_year, current_semester)
        if pending_registration:
            pending_items = list(
                SubjectRegistrationItem.objects.filter(
                    registration=pending_registration,
                    status=SubjectRegistrationItem.STATUS_ACTIVE,
                ).select_related("section", "section__subject")
            )
            selected_subject_ids = {
                int(item.section.subject_id or 0)
                for item in pending_items
                if item.section_id and item.section and item.section.subject_id
            }
            selected_subject_codes = {
                str(item.section.subject.subject_code or "").strip().upper()
                for item in pending_items
                if item.section_id and item.section and item.section.subject
            }
            selected_credits = sum(
                int(item.section.subject.credits or 0)
                for item in pending_items
                if item.section_id and item.section and item.section.subject
            )
        wishlist_cart_items = list(
            SubjectRegistrationWishlist.objects.select_related("subject").filter(
                student=admin_student,
                academic_year=current_year,
                semester=current_semester,
                status=SubjectRegistrationWishlist.STATUS_CART,
            )
        )
        wishlist_requested_items = list(
            SubjectRegistrationWishlist.objects.select_related("subject").filter(
                student=admin_student,
                academic_year=current_year,
                semester=current_semester,
                status__in=[
                    SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
                    SubjectRegistrationWishlist.STATUS_APPROVED,
                    SubjectRegistrationWishlist.STATUS_REJECTED,
                ],
            )
        )
        selected_subject_ids.update(
            int(item.subject_id or 0)
            for item in wishlist_cart_items
            if int(item.subject_id or 0) > 0
        )
        selected_subject_codes.update(
            str(getattr(getattr(item, "subject", None), "subject_code", "") or "").strip().upper()
            for item in wishlist_cart_items
            if str(getattr(getattr(item, "subject", None), "subject_code", "") or "").strip()
        )
        selected_subject_ids.update(
            int(item.subject_id or 0)
            for item in wishlist_requested_items
            if int(item.subject_id or 0) > 0
        )
        selected_subject_codes.update(
            str(getattr(getattr(item, "subject", None), "subject_code", "") or "").strip().upper()
            for item in wishlist_requested_items
            if str(getattr(getattr(item, "subject", None), "subject_code", "") or "").strip()
        )
    wishlist_counts_by_subject = {}
    if current_year and current_semester > 0 and subject_ids:
        wishlist_counts_by_subject = dict(
            SubjectRegistrationWishlist.objects.filter(
                academic_year=current_year,
                semester=current_semester,
                status__in=[
                    SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
                    SubjectRegistrationWishlist.STATUS_APPROVED,
                    SubjectRegistrationWishlist.STATUS_REJECTED,
                ],
                subject_id__in=subject_ids,
            )
            .values("subject_id")
            .annotate(total=Count("id"))
            .values_list("subject_id", "total")
        )

    max_credits = _resolve_registration_max_credits(
        program,
        current_year,
        current_semester,
        profile=profile,
    )
    max_credits = max(min(int(max_credits or ROADMAP_TARGET_MAX_CREDITS), ROADMAP_TARGET_MAX_CREDITS), 1)
    registered_credits = 0
    if admin_student and current_year and current_semester > 0:
        credit_totals = _resolve_registration_credit_totals(admin_student, current_year, current_semester)
        registered_credits = int(credit_totals.get("total_credits") or 0)
    else:
        registered_credits = int(selected_credits or 0)
    registered_credits = max(min(registered_credits, max_credits), 0)

    goal_year = _normalize_academic_year(current_year)
    goal_semester = int(current_semester or 0)
    if profile_cohort_hints:
        cohort_open_sections_qs = OpenCourseSection.objects.filter(status=OpenCourseSection.STATUS_OPEN)
        cohort_open_sections_qs = _exclude_auto_generated_sections(cohort_open_sections_qs)
        cohort_filter = Q()
        for hint in profile_cohort_hints:
            cohort_filter |= Q(cohort__iexact=str(hint or "").strip())
        cohort_open_sections_qs = cohort_open_sections_qs.filter(cohort_filter)
        cohort_latest = (
            cohort_open_sections_qs.exclude(academic_year="")
            .exclude(semester__lte=0)
            .order_by("-academic_year", "-semester")
            .values("academic_year", "semester")
            .first()
        )
        if cohort_latest:
            cohort_year = _normalize_academic_year(cohort_latest.get("academic_year"))
            try:
                cohort_semester = int(cohort_latest.get("semester") or 0)
            except (TypeError, ValueError):
                cohort_semester = 0
            if cohort_year and cohort_semester > 0:
                goal_year = cohort_year
                goal_semester = cohort_semester

    goal_max_credits = max_credits
    goal_registered_credits = registered_credits
    if admin_student and goal_year and goal_semester > 0:
        goal_max_credits = _resolve_registration_max_credits(
            program,
            goal_year,
            goal_semester,
            profile=profile,
        )
        goal_max_credits = max(min(int(goal_max_credits or ROADMAP_TARGET_MAX_CREDITS), ROADMAP_TARGET_MAX_CREDITS), 1)
        goal_credit_totals = _resolve_registration_credit_totals(admin_student, goal_year, goal_semester)
        goal_registered_credits = int(goal_credit_totals.get("total_credits") or 0)
        goal_registered_credits = max(min(goal_registered_credits, goal_max_credits), 0)
    credit_goal_label = (
        f"Học kỳ {int(goal_semester)} - {goal_year}"
        if goal_year and int(goal_semester or 0) > 0
        else term_label
    )

    target_credits = max_credits
    remaining_to_target = max(int(target_credits or 0) - int(registered_credits or 0), 0)

    roadmap_rows = []
    for ctx in course_contexts:
        item = ctx["program_course"]
        subject = item.subject
        subject_id = int(subject.id)
        subject_code = str(subject.subject_code or "").strip().upper()
        status = _roadmap_status_from_score_state(score_states.get(subject_id), subject_id, studying_subject_ids)
        is_in_cart = (subject_id in selected_subject_ids) or (subject_code in selected_subject_codes)
        is_registered = (subject_id in registered_subject_ids) or (subject_code in registered_subject_codes)
        # Roadmap phải luôn hiển thị đầy đủ môn CTĐT của học kỳ hiện tại,
        # kể cả đã đạt/đang học; chỉ thay đổi trạng thái hiển thị, không ẩn môn.
        prerequisite_codes = _parse_prerequisite_codes(subject.prerequisites)
        missing_prerequisites = [code for code in prerequisite_codes if code and code not in passed_codes]

        is_before_current_term = False
        if current_term_key and ctx.get("term_key"):
            is_before_current_term = ctx["term_key"] < current_term_key
        elif current_semester > 0:
            subject_semester = int(ctx.get("subject_semester") or 0)
            is_before_current_term = subject_semester > 0 and subject_semester < int(current_semester)

        is_current_frame = subject_id in current_frame_subject_ids
        is_strict_current_term_match = bool(
            normalized_current_year
            and current_semester > 0
            and str(ctx.get("subject_year") or "").strip() == normalized_current_year
            and int(ctx.get("subject_semester") or 0) == int(current_semester)
        )
        section_type_value = str(item.section_type or TrainingProgramCourse.SECTION_MANDATORY)
        if status == "debt":
            if not show_retake_group:
                continue
            if is_preview_next_term and subject_id not in failed_previous_term_subject_ids:
                continue
            recommendation_group_key = "retake"
        elif is_current_frame:
            # Môn tự chọn phải bám đúng năm học + học kỳ hiện tại của CTĐT,
            # không dùng fallback theo riêng học kỳ để tránh kéo nhầm môn từ kỳ khác.
            has_explicit_course_term = bool(
                str(ctx.get("subject_year") or "").strip()
                and int(ctx.get("subject_semester") or 0) > 0
            )
            if (
                section_type_value == TrainingProgramCourse.SECTION_ELECTIVE
                and has_explicit_course_term
                and normalized_current_year
                and current_semester > 0
                and not is_strict_current_term_match
            ):
                continue
            recommendation_group_key = (
                "elective"
                if section_type_value == TrainingProgramCourse.SECTION_ELECTIVE
                else "mandatory"
            )
        else:
            continue

        recommendation_group_meta = ROADMAP_RECOMMENDATION_GROUP_VIEW[recommendation_group_key]
        knowledge_view = ROADMAP_KNOWLEDGE_BLOCK_VIEW.get(
            str(subject.knowledge_block or "").strip().lower(),
            ROADMAP_KNOWLEDGE_BLOCK_VIEW[Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH],
        )
        has_open_section = subject_id in open_subject_ids
        is_specialization_subject = _is_specialization_subject(subject)
        can_register = status in {"not_started", "debt"}
        if is_specialization_subject and not bool(specialization_gate.get("eligible")):
            can_register = False

        row = {
            "subject_id": subject_id,
            "subject_code": str(subject.subject_code or "").strip(),
            "subject_name": str(subject.subject_name or "").strip(),
            "credits": int(subject.credits or 0),
            "knowledge_block_label": knowledge_view["label"],
            "knowledge_block_badge_class": knowledge_view["badge_class"],
            "status": status,
            "has_open_section": has_open_section,
            "can_register": can_register,
            "prerequisite_codes": prerequisite_codes,
            "missing_prerequisites": missing_prerequisites,
            "is_in_cart": is_in_cart,
            "is_registered": is_registered,
            "already_in_cart": is_in_cart,
            "is_elective": section_type_value == TrainingProgramCourse.SECTION_ELECTIVE,
            "is_specialization_subject": bool(is_specialization_subject),
            "section_type": section_type_value,
            "display_order": int(item.display_order or 0),
            "open_section_count": len(sections_by_subject.get(subject_id) or []),
            "wishlist_registered_count": int(wishlist_counts_by_subject.get(subject_id) or 0),
            "recommendation_group_key": recommendation_group_key,
            "recommendation_group_label": recommendation_group_meta["label"],
            "recommendation_group_badge_class": recommendation_group_meta["badge_class"],
        }
        roadmap_rows.append(row)

    active_recommendation_group_order = (
        [group_key for group_key in ROADMAP_RECOMMENDATION_GROUP_ORDER if group_key != "retake"]
        if not show_retake_group
        else list(ROADMAP_RECOMMENDATION_GROUP_ORDER)
    )
    group_priority_map = {
        group_key: index
        for index, group_key in enumerate(active_recommendation_group_order)
    }

    def _roadmap_sort_key(course):
        return (
            group_priority_map.get(str(course.get("recommendation_group_key") or ""), 99),
            0 if course["status"] == "debt" else 1,
            0 if course["has_open_section"] else 1,
            0 if course["can_register"] and not course.get("already_in_cart") else 1,
            1 if str(course.get("section_type") or "") == TrainingProgramCourse.SECTION_ELECTIVE else 0,
            abs(remaining_to_target - int(course.get("credits") or 0)),
            int(course.get("open_section_count") or 0) * -1,
            int(course.get("display_order") or 0),
            str(course.get("subject_code") or ""),
        )

    roadmap_rows.sort(key=_roadmap_sort_key)

    elective_override_codes = _resolve_roadmap_elective_override_codes(
        published_major_for_elective_override,
        current_semester,
    )
    if elective_override_codes:
        override_code_set = {str(code).strip().upper() for code in elective_override_codes if str(code).strip()}
        # Khi đã có ngành published và có mapping theo học kỳ hiện tại,
        # nhóm Tự chọn phải bám chặt danh sách mapping này (kể cả khi CTĐT có môn tự chọn dư).
        if override_code_set:
            current_row_subject_codes = {
                str(row.get("subject_code") or "").strip().upper()
                for row in roadmap_rows
                if str(row.get("subject_code") or "").strip()
            }
            has_override_match_in_current_rows = bool(current_row_subject_codes & override_code_set)
            if not has_override_match_in_current_rows:
                override_code_set = set()
        if override_code_set:
            overridden_rows = []
            seen_override_subject_codes = set()
            for row in roadmap_rows:
                group_key = str(row.get("recommendation_group_key") or "")
                if group_key == "retake":
                    overridden_rows.append(row)
                    continue
                subject_code = str(row.get("subject_code") or "").strip().upper()
                if subject_code in override_code_set:
                    if subject_code in seen_override_subject_codes:
                        continue
                    seen_override_subject_codes.add(subject_code)
                    overridden_rows.append(
                        {
                            **row,
                            "recommendation_group_key": "elective",
                            "recommendation_group_label": ROADMAP_RECOMMENDATION_GROUP_VIEW["elective"]["label"],
                            "recommendation_group_badge_class": ROADMAP_RECOMMENDATION_GROUP_VIEW["elective"][
                                "badge_class"
                            ],
                        }
                    )
                    continue
                # Khi đã có major published, nhóm Tự chọn chỉ được giữ các môn mapping của major đó.
                if group_key == "elective":
                    continue
                overridden_rows.append(row)
            roadmap_rows = overridden_rows

    # Chống trùng theo mã môn trong danh sách đề xuất.
    # Ưu tiên phần tử xuất hiện trước theo thứ tự sort hiện tại (đã phản ánh đúng kỳ, trạng thái, độ ưu tiên).
    deduped_rows = []
    seen_subject_codes = set()
    for row in roadmap_rows:
        subject_code = str(row.get("subject_code") or "").strip().upper()
        if subject_code and subject_code in seen_subject_codes:
            continue
        if subject_code:
            seen_subject_codes.add(subject_code)
        deduped_rows.append(row)
    roadmap_rows = deduped_rows

    display_courses = roadmap_rows

    unique_program_subject_credits = {}
    completed_subject_ids = set()
    for item in courses:
        subject_id = int(item.subject_id or 0)
        if subject_id <= 0:
            continue
        if subject_id not in unique_program_subject_credits:
            unique_program_subject_credits[subject_id] = int(item.subject.credits or 0)
        if (
            _roadmap_status_from_score_state(
                score_states.get(subject_id),
                subject_id,
                studying_subject_ids,
            )
            == "completed"
        ):
            completed_subject_ids.add(subject_id)

    completed_credits = sum(
        int(unique_program_subject_credits.get(subject_id) or 0)
        for subject_id in completed_subject_ids
    )
    # Tiến độ hoàn thành roadmap tính theo "đã đạt + đang học/đang có điểm tạm"
    # để phản ánh đúng trạng thái hoàn tất CTĐT ở kỳ cuối.
    studying_subject_ids_for_progress = {
        int(subject_id)
        for subject_id in unique_program_subject_credits.keys()
        if _roadmap_status_from_score_state(
            score_states.get(int(subject_id)),
            int(subject_id),
            studying_subject_ids,
        ) == "studying"
    }
    completed_credits += sum(
        int(unique_program_subject_credits.get(subject_id) or 0)
        for subject_id in studying_subject_ids_for_progress
        if int(subject_id) not in completed_subject_ids
    )
    student_required_credits = 0
    if admin_student is not None:
        try:
            student_required_credits = int(getattr(admin_student, "required_credits", 0) or 0)
        except (TypeError, ValueError):
            student_required_credits = 0

    program_required_credits = 0
    try:
        program_required_credits = int(getattr(program, "required_credits", 0) or 0)
    except (TypeError, ValueError):
        program_required_credits = 0

    # Ưu tiên tổng tín chỉ chuẩn theo CTĐT đã map (program.required_credits).
    # Chỉ fallback về student.required_credits khi CTĐT không có giá trị.
    total_program_credits = (
        program_required_credits
        if program_required_credits > 0
        else (
            student_required_credits
            if student_required_credits > 0
            else sum(unique_program_subject_credits.values())
        )
    )
    remaining_credits = max(total_program_credits - completed_credits, 0)
    progress_percent = (
        round((completed_credits * 100 / total_program_credits), 1)
        if total_program_credits > 0
        else 0
    )
    avg_credits_per_semester = _resolve_average_credits_per_semester(program)
    # Nghiệp vụ BDU CNTT: khung chuẩn hiển thị "Số năm còn lại" là 4 năm.
    # Không dùng planned_semesters để tránh vượt chuẩn (ví dụ 12 HK -> 6 năm).
    standard_years = 4.0
    completion_ratio = (completed_credits / total_program_credits) if total_program_credits > 0 else 0.0
    completion_ratio = max(0.0, min(float(completion_ratio), 1.0))
    remaining_ratio = 1.0 - completion_ratio
    remaining_years = round(max(min(standard_years * remaining_ratio, standard_years), 0.0), 1)

    recommended_credits_raw = sum(
        int(item["credits"])
        for item in display_courses
        if item["can_register"] and not item.get("already_in_cart")
    )
    recommended_credits = min(recommended_credits_raw, max_credits)
    slider_credits = registered_credits

    roadmap_dependency_codes = set()
    for course in display_courses:
        roadmap_dependency_codes.update(list(course.get("prerequisite_codes") or []))
        subject_id = int(course.get("subject_id") or 0)
        for section in sections_by_subject.get(subject_id) or []:
            subject = getattr(section, "subject", None)
            roadmap_dependency_codes.update(_parse_prerequisite_codes(getattr(subject, "corequisites", "")))
    roadmap_subject_label_map = _build_subject_label_map_by_codes(roadmap_dependency_codes)

    payload_courses = []
    for course in display_courses:
        status = str(course["status"])
        preferred_section = None
        if course["has_open_section"]:
            section_items = sorted(
                sections_by_subject.get(int(course.get("subject_id") or 0)) or [],
                key=lambda section: (str(section.class_code or ""), int(section.id or 0)),
            )
            preferred_section = section_items[0] if section_items else None
        preferred_section_id = int(preferred_section.id) if preferred_section else 0
        is_wishlist_mode = preferred_section_id <= 0
        wishlist_registered_count = int(course.get("wishlist_registered_count") or 0)
        show_high_demand_hint = wishlist_registered_count >= ROADMAP_WISHLIST_HIGH_DEMAND_THRESHOLD
        prerequisite_recommendation_lines = []
        for code in list(course.get("missing_prerequisites") or []):
            normalized_code = str(code or "").strip().upper()
            label_text = normalized_code
            if normalized_code in selected_subject_codes or normalized_code in registered_subject_codes:
                prerequisite_recommendation_lines.append(f"Khuyến nghị học trước/học cùng {label_text}")
            else:
                prerequisite_recommendation_lines.append(f"Khuyến nghị môn học trước {label_text}")
        corequisite_codes = []
        for section in sections_by_subject.get(int(course.get("subject_id") or 0)) or []:
            corequisite_codes = _parse_prerequisite_codes(getattr(section.subject, "corequisites", ""))
            if corequisite_codes:
                break
        corequisite_recommendation_lines = [
            f"Nên học cùng {roadmap_subject_label_map.get(str(code or '').strip().upper(), str(code or '').strip().upper())}"
            for code in corequisite_codes
            if code
        ]

        waiting_open_class = (
            not bool(course["has_open_section"])
            and not bool(registration_opened_by_admin)
        )

        if status == "completed":
            action_label = "Đã đạt"
            action_class = "bg-emerald-100 text-emerald-700"
            icon_name = "check_circle"
        elif status == "studying":
            action_label = "Đã đăng ký"
            action_class = "bg-emerald-100 text-emerald-700"
            icon_name = "check_circle"
        elif course.get("is_registered"):
            action_label = "Đã đăng ký"
            action_class = "bg-emerald-100 text-emerald-700"
            icon_name = "check_circle"
        elif course.get("is_in_cart"):
            action_label = "Đã thêm"
            action_class = "bg-sky-100 text-sky-700"
            icon_name = "playlist_add_check"
        elif course["can_register"] and registration_opened_by_admin and course["has_open_section"]:
            action_label = "Thêm"
            action_class = "bg-primary text-white"
            icon_name = "add_circle"
        elif (
            course["can_register"]
            and registration_opened_by_admin
            and not course["has_open_section"]
            and not (
                course.get("is_specialization_subject")
                and not bool(specialization_gate.get("eligible"))
            )
        ):
            action_label = "Thêm"
            action_class = "bg-amber-100 text-amber-700"
            icon_name = "add_circle"
        elif course.get("is_specialization_subject") and not bool(specialization_gate.get("eligible")):
            action_label = "Ch? xét chuyên ngành"
            action_class = "bg-slate-200 text-slate-600"
            icon_name = "lock"
        elif not registration_opened_by_admin and status in {"not_started", "debt"}:
            action_label = "Chờ mở đăng ký"
            action_class = "bg-slate-200 text-slate-600"
            icon_name = "schedule"
        else:
            action_label = "Chưa mở lớp"
            action_class = "bg-slate-200 text-slate-600"
            icon_name = "event_busy"

        payload_courses.append(
            {
                "subject_code": course["subject_code"],
                "subject_name": course["subject_name"],
                "subject_id": int(course.get("subject_id") or 0),
                "credits": int(course["credits"]),
                "knowledge_block_label": course["knowledge_block_label"],
                "knowledge_block_badge_class": course["knowledge_block_badge_class"],
                "action_label": action_label,
                "action_badge_class": action_class,
                "action_icon": icon_name,
                "status": status,
                "has_open_section": bool(course["has_open_section"]),
                "is_in_cart": bool(course.get("is_in_cart")),
                "is_registered": bool(course.get("is_registered")),
                "can_add_to_cart": bool(
                    course["can_register"]
                    and registration_opened_by_admin
                    and not course.get("is_in_cart")
                    and not course.get("is_registered")
                ),
                "is_specialization_subject": bool(course.get("is_specialization_subject")),
                "specialization_locked": bool(
                    course.get("is_specialization_subject")
                    and not bool(specialization_gate.get("eligible"))
                ),
                "specialization_lock_reason": str(specialization_gate.get("message") or ""),
                "registration_open": bool(registration_opened_by_admin),
                "preferred_section_id": preferred_section_id,
                "add_mode": "wishlist" if is_wishlist_mode else "section",
                "open_section_count": int(course.get("open_section_count") or 0),
                "wishlist_registered_count": wishlist_registered_count,
                "show_high_demand_hint": bool(show_high_demand_hint),
                "high_demand_hint_text": (
                    "Môn này có nhi?u nhu c?u ? kh? nang m? cao"
                    if show_high_demand_hint
                    else ""
                ),
                "high_demand_threshold": int(ROADMAP_WISHLIST_HIGH_DEMAND_THRESHOLD),
                "prerequisite_codes": list(course.get("prerequisite_codes") or []),
                "missing_prerequisites": list(course.get("missing_prerequisites") or []),
                "corequisite_codes": corequisite_codes,
                "prerequisite_recommendation_lines": prerequisite_recommendation_lines,
                "corequisite_recommendation_lines": corequisite_recommendation_lines,
                "opening_status_label": "Đang mở" if course["has_open_section"] else "Chờ mở lớp",
                "opening_status_badge_class": (
                    "bg-emerald-100 text-emerald-700"
                    if course["has_open_section"]
                    else (
                        "bg-slate-200 text-slate-600"
                        if waiting_open_class
                        else "bg-amber-100 text-amber-700"
                    )
                ),
                "registration_mode_label": (
                    "Đăng ký chính thức"
                    if course["has_open_section"]
                    else ("Chờ mở lớp" if waiting_open_class else "Đăng ký nguyện vọng")
                ),
                "recommendation_group_key": str(course.get("recommendation_group_key") or ""),
                "recommendation_group_label": str(course.get("recommendation_group_label") or ""),
                "recommendation_group_badge_class": str(course.get("recommendation_group_badge_class") or ""),
            }
        )

    # Chỉ dùng fallback "gợi ý mềm" khi thiếu ngữ cảnh năm học hiện tại.
    # Nếu đã có current_academic_year + semester rõ ràng, danh sách phải bám CTĐT thật của kỳ đó.
    if not payload_courses and (not normalized_current_year or int(current_semester or 0) <= 0):
        sections_qs = (
            OpenCourseSection.objects.select_related("subject")
            .filter(
                status=OpenCourseSection.STATUS_OPEN,
                subject__is_active=True,
                academic_year=current_year,
                semester=current_semester,
            )
            .order_by("subject__subject_code", "class_code", "id")
        )
        sections_qs = _exclude_auto_generated_sections(sections_qs)
        major_text = str(profile.get("major") or "").strip()
        if major_text:
            sections_qs = sections_qs.filter(
                Q(subject__major__iexact=major_text) | Q(subject__major__iexact="Môn học chung")
            )
        fallback_sections = list(sections_qs[:30])
        for section in fallback_sections:
            subject = section.subject
            payload_courses.append(
                {
                    "subject_code": str(subject.subject_code or "").strip(),
                    "subject_name": str(subject.subject_name or "").strip(),
                    "subject_id": int(subject.id or 0),
                    "credits": int(subject.credits or 0),
                    "knowledge_block_label": ROADMAP_KNOWLEDGE_BLOCK_VIEW.get(
                        str(subject.knowledge_block or "").strip().lower(),
                        ROADMAP_KNOWLEDGE_BLOCK_VIEW[Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH],
                    )["label"],
                    "knowledge_block_badge_class": ROADMAP_KNOWLEDGE_BLOCK_VIEW.get(
                        str(subject.knowledge_block or "").strip().lower(),
                        ROADMAP_KNOWLEDGE_BLOCK_VIEW[Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH],
                    )["badge_class"],
                    "action_label": "Chưa mở đăng ký" if not registration_opened_by_admin else "Thêm",
                    "action_badge_class": (
                        "bg-slate-200 text-slate-600"
                        if not registration_opened_by_admin
                        else "bg-primary text-white"
                    ),
                    "action_icon": "event_busy" if not registration_opened_by_admin else "add_circle",
                    "status": "not_started",
                    "has_open_section": True,
                    "is_in_cart": False,
                    "is_registered": False,
                    "can_add_to_cart": bool(registration_opened_by_admin and int(section.id or 0) > 0),
                    "is_specialization_subject": bool(_is_specialization_subject(subject)),
                    "specialization_locked": False,
                    "specialization_lock_reason": "",
                    "registration_open": bool(registration_opened_by_admin),
                    "preferred_section_id": int(section.id or 0),
                    "add_mode": "section",
                    "open_section_count": 1,
                    "wishlist_registered_count": 0,
                    "show_high_demand_hint": False,
                    "high_demand_hint_text": "",
                    "high_demand_threshold": int(ROADMAP_WISHLIST_HIGH_DEMAND_THRESHOLD),
                    "prerequisite_codes": [],
                    "missing_prerequisites": [],
                    "corequisite_codes": [],
                    "opening_status_label": "Đang mở",
                    "opening_status_badge_class": "bg-emerald-100 text-emerald-700",
                    "registration_mode_label": "Đăng ký chính thức",
                    "recommendation_group_key": "mandatory",
                    "recommendation_group_label": ROADMAP_RECOMMENDATION_GROUP_VIEW["mandatory"]["label"],
                    "recommendation_group_badge_class": ROADMAP_RECOMMENDATION_GROUP_VIEW["mandatory"]["badge_class"],
                }
            )
        if not payload_courses:
            subject_qs = Subject.objects.filter(is_active=True, semester=current_semester).order_by(
                "subject_code",
                "id",
            )
            if major_text:
                subject_qs = subject_qs.filter(
                    Q(major__iexact=major_text) | Q(major__iexact="Môn học chung")
                )
            subject_rows = list(subject_qs[:30])
            if not subject_rows:
                subject_rows = list(Subject.objects.filter(is_active=True).order_by("semester", "subject_code", "id")[:30])
            for subject in subject_rows:
                payload_courses.append(
                    {
                        "subject_code": str(subject.subject_code or "").strip(),
                        "subject_name": str(subject.subject_name or "").strip(),
                        "subject_id": int(subject.id or 0),
                        "credits": int(subject.credits or 0),
                        "knowledge_block_label": ROADMAP_KNOWLEDGE_BLOCK_VIEW.get(
                            str(subject.knowledge_block or "").strip().lower(),
                            ROADMAP_KNOWLEDGE_BLOCK_VIEW[Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH],
                        )["label"],
                        "knowledge_block_badge_class": ROADMAP_KNOWLEDGE_BLOCK_VIEW.get(
                            str(subject.knowledge_block or "").strip().lower(),
                            ROADMAP_KNOWLEDGE_BLOCK_VIEW[Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH],
                        )["badge_class"],
                        "action_label": "Chưa mở lớp",
                        "action_badge_class": "bg-slate-200 text-slate-600",
                        "action_icon": "schedule",
                        "status": "not_started",
                        "has_open_section": False,
                        "is_in_cart": False,
                        "is_registered": False,
                        "can_add_to_cart": False,
                        "is_specialization_subject": bool(_is_specialization_subject(subject)),
                        "specialization_locked": False,
                        "specialization_lock_reason": "",
                        "registration_open": bool(registration_opened_by_admin),
                        "preferred_section_id": 0,
                        "add_mode": "section",
                        "open_section_count": 0,
                        "wishlist_registered_count": 0,
                        "show_high_demand_hint": False,
                        "high_demand_hint_text": "",
                        "high_demand_threshold": int(ROADMAP_WISHLIST_HIGH_DEMAND_THRESHOLD),
                        "prerequisite_codes": [],
                        "missing_prerequisites": [],
                        "corequisite_codes": [],
                        "opening_status_label": "Chưa mở lớp",
                        "opening_status_badge_class": "bg-slate-200 text-slate-600",
                        "registration_mode_label": "Chờ mở lớp",
                        "recommendation_group_key": "mandatory",
                        "recommendation_group_label": ROADMAP_RECOMMENDATION_GROUP_VIEW["mandatory"]["label"],
                        "recommendation_group_badge_class": ROADMAP_RECOMMENDATION_GROUP_VIEW["mandatory"]["badge_class"],
                    }
                )

    grouped_payload_map = {}
    for group_key in active_recommendation_group_order:
        meta = ROADMAP_RECOMMENDATION_GROUP_VIEW[group_key]
        grouped_payload_map[group_key] = {
            "key": group_key,
            "label": meta["label"],
            "description": meta["description"],
            "badge_class": meta["badge_class"],
            "courses": [],
        }
    for course in payload_courses:
        group_key = str(course.get("recommendation_group_key") or "")
        if group_key not in grouped_payload_map:
            continue
        grouped_payload_map[group_key]["courses"].append(course)
    payload_groups = [grouped_payload_map[key] for key in active_recommendation_group_order]

    return {
        "profile": {
            "full_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
        },
        "term": {
            "academic_year": current_year,
            "semester": current_semester,
            "label": term_label,
            "credit_goal_label": credit_goal_label,
            "credit_goal_academic_year": goal_year,
            "credit_goal_semester": int(goal_semester or 0),
            "current_label": current_term_label,
            "is_preview_next_term": bool(is_preview_next_term),
            "base_academic_year": base_year,
            "base_semester": int(base_semester or 0),
        },
        "summary": {
            "recommended_credits": recommended_credits,
            "slider_credits": goal_registered_credits,
            "max_credits": goal_max_credits,
            "registered_credits": goal_registered_credits,
            "available_to_add": max(goal_max_credits - goal_registered_credits, 0),
            "completed_credits": completed_credits,
            "total_program_credits": total_program_credits,
            "required_credits": total_program_credits,
            "remaining_credits": remaining_credits,
            "progress_percent": progress_percent,
            "avg_credits_per_semester": avg_credits_per_semester,
            "remaining_years": remaining_years,
            "remaining_years_text": _format_remaining_years(remaining_years),
            "registration_open": bool(registration_opened_by_admin),
        },
        "recommended_groups": payload_groups,
        "recommended_courses": payload_courses,
    }


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def study_roadmap_dashboard_api(request):
    payload = _build_study_roadmap_payload(request, independent_term_by_roadmap=True)
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


# =========================================================
@login_required(login_url="webs:signin")
def study_roadmap(request):
    payload = _build_study_roadmap_payload(request, independent_term_by_roadmap=True)
    return render(
        request,
        "student/study-roadmap/study-roadmap.html",
        {
            "student_name": payload["profile"]["full_name"],
            "student_code": payload["profile"]["student_code"],
            "study_roadmap_initial_payload": payload,
        },
    )


@login_required(login_url="webs:signin")
def prerequisites(request):
    profile = _resolve_student_profile(request)
    return render(
        request,
        "student/prerequisites/prerequisites.html",
        {
            "student_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
        },
    )


# =========================================================
SCHEDULE_WEEKDAY_LABELS = {
    2: "Thứ 2",
    3: "Thứ 3",
    4: "Thứ 4",
    5: "Thứ 5",
    6: "Thứ 6",
    7: "Thứ 7",
    8: "Chủ nhật",
}

SCHEDULE_COLOR_PALETTES = [
    {"bg": "bg-blue-100 dark:bg-blue-900/30", "border": "border-blue-500", "text": "text-blue-900 dark:text-blue-100"},
    {
        "bg": "bg-emerald-100 dark:bg-emerald-900/30",
        "border": "border-emerald-500",
        "text": "text-emerald-900 dark:text-emerald-100",
    },
    {"bg": "bg-amber-100 dark:bg-amber-900/30", "border": "border-amber-500", "text": "text-amber-900 dark:text-amber-100"},
    {"bg": "bg-violet-100 dark:bg-violet-900/30", "border": "border-violet-500", "text": "text-violet-900 dark:text-violet-100"},
    {"bg": "bg-cyan-100 dark:bg-cyan-900/30", "border": "border-cyan-500", "text": "text-cyan-900 dark:text-cyan-100"},
    {"bg": "bg-rose-100 dark:bg-rose-900/30", "border": "border-rose-500", "text": "text-rose-900 dark:text-rose-100"},
]


def _term_sort_key(academic_year, semester):
    year_text = _normalize_academic_year(academic_year)
    match = re.match(r"^(\d{4})-(\d{4})$", year_text)
    if match:
        start_year = int(match.group(1))
        end_year = int(match.group(2))
    else:
        start_year = 0
        end_year = 0
    return (start_year, end_year, int(semester or 0))


def _parse_schedule_period(raw_text):
    text = str(raw_text or "").strip().lower()
    if not text:
        return None, None

    range_match = re.search(r"ti[?e]t\s*(\d{1,2})\s*[-–]\s*(\d{1,2})", text, flags=re.IGNORECASE)
    if range_match:
        start_period = int(range_match.group(1))
        end_period = int(range_match.group(2))
        return min(start_period, end_period), max(start_period, end_period)

    single_match = re.search(r"ti[?e]t\s*(\d{1,2})", text, flags=re.IGNORECASE)
    if single_match:
        period = int(single_match.group(1))
        return period, period

    generic_range_match = re.search(r"\b(\d{1,2})\s*[-–]\s*(\d{1,2})\b", text)
    if generic_range_match:
        start_period = int(generic_range_match.group(1))
        end_period = int(generic_range_match.group(2))
        return min(start_period, end_period), max(start_period, end_period)

    generic_single_match = re.search(r"\b(\d{1,2})\b", text)
    if generic_single_match:
        period = int(generic_single_match.group(1))
        return period, period

    return None, None


def _parse_schedule_slots(schedule_text):
    text = str(schedule_text or "").strip()
    if not text:
        return []

    normalized = re.sub(r"[\n;|]+", ",", text)
    raw_parts = [part.strip() for part in normalized.split(",") if part.strip()]

    parsed_slots = []
    seen = set()
    for raw_part in raw_parts:
        part = re.sub(r"\s+", " ", raw_part).strip()
        lower_part = part.lower()

        day_code = None
        day_label = ""

        if re.search(r"\b(ch(?:ủ|u|\?)\s*nh(?:ậ|a)t|cn)\b", lower_part):
            day_code = 8
            day_label = SCHEDULE_WEEKDAY_LABELS[8]
        else:
            weekday_match = re.search(r"th(?:ứ|u|\?)\s*([2-7])", lower_part)
            if weekday_match:
                day_code = int(weekday_match.group(1))
                day_label = SCHEDULE_WEEKDAY_LABELS.get(day_code, "")

        if day_code is None:
            continue

        start_period, end_period = _parse_schedule_period(part)
        if start_period is None:
            continue

        start_period = max(min(start_period, 12), 1)
        end_period = max(min(end_period, 12), start_period)
        period_label = f"Tiết {start_period}" if start_period == end_period else f"Tiết {start_period}-{end_period}"

        key = (day_code, start_period, end_period)
        if key in seen:
            continue
        seen.add(key)
        parsed_slots.append(
            {
                "day_of_week": day_code,
                "day_label": day_label,
                "start_period": start_period,
                "end_period": end_period,
                "period_label": period_label,
            }
        )

    parsed_slots.sort(key=lambda item: (item["day_of_week"], item["start_period"], item["end_period"]))
    return parsed_slots


def _session_day_to_student_day(day_of_week):
    value = int(day_of_week or 0)
    if value < 1 or value > 7:
        return 0
    if value == 7:
        return 8
    return value + 1


def _resolve_schedule_scope_publication_status(academic_year, semester, cohort=""):
    year_text = _normalize_academic_year(academic_year)
    semester_value = int(semester or 0)
    normalized_cohort = str(cohort or "").strip().upper()
    if not year_text or semester_value <= 0 or not normalized_cohort:
        return SchedulePublication.STATUS_DRAFT

    cohort_variants = _build_class_name_variants(class_name=normalized_cohort, student_code="")
    cohort_q = Q()
    for item in cohort_variants:
        cohort_q |= Q(section_cohort__iexact=item)
    if not cohort_q:
        cohort_q = Q(section_cohort__iexact=normalized_cohort)

    latest_entry = (
        ScheduleSessionHistory.objects.filter(
            action_key=ScheduleSessionHistory.ACTION_PUBLICATION_UPDATED,
            section_academic_year=year_text,
            section_semester=semester_value,
        )
        .filter(cohort_q)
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
        if after_text == "đã công bố":
            return SchedulePublication.STATUS_PUBLISHED
        if after_text == "nháp":
            return SchedulePublication.STATUS_DRAFT
    return SchedulePublication.STATUS_DRAFT


def _is_schedule_term_published(academic_year, semester, cohort=""):
    year_text = _normalize_academic_year(academic_year)
    semester_value = int(semester or 0)
    normalized_cohort = str(cohort or "").strip().upper()
    if not year_text or semester_value <= 0 or not normalized_cohort:
        return False
    return (
        _resolve_schedule_scope_publication_status(
            academic_year=year_text,
            semester=semester_value,
            cohort=normalized_cohort,
        )
        == SchedulePublication.STATUS_PUBLISHED
    )


def _build_schedule_rows(records):
    rows = []
    for record in records:
        section = getattr(record, "section", None) or record
        if not section:
            continue
        subject = section.subject
        raw_sessions = list(
            OpenCourseSession.objects.filter(section=section, is_active=True)
            .order_by("day_of_week", "period_start", "id")
        )
        sessions = []
        slots = []
        for session in raw_sessions:
            day_code = _session_day_to_student_day(session.day_of_week)
            if day_code <= 0:
                continue

            start_raw = int(session.period_start or 0)
            end_raw = int(session.period_end or 0)
            if start_raw <= 0 or end_raw <= 0:
                continue

            start_period = max(min(start_raw, 12), 1)
            end_period = max(min(end_raw, 12), start_period)
            period_label = (
                f"Tiết {start_period}"
                if start_period == end_period
                else f"Tiết {start_period}-{end_period}"
            )
            day_label = SCHEDULE_WEEKDAY_LABELS.get(day_code, "Thứ ?")
            sessions.append(session)
            slots.append(
                {
                    "day_of_week": day_code,
                    "day_label": day_label,
                    "start_period": start_period,
                    "end_period": end_period,
                    "period_label": period_label,
                    "start_date": session.start_date.isoformat() if session.start_date else "",
                    "end_date": session.end_date.isoformat() if session.end_date else "",
                }
            )

        # Trang study-schedule chỉ hiển thị học phần đã có session thực tế hợp lệ.
        if not sessions or not slots:
            continue

        slot_texts = [f'{item["day_label"]} ({item["period_label"]})' for item in slots]
        rows.append(
            {
                "section_id": section.id,
                "subject_code": str(subject.subject_code or "").strip(),
                "subject_name": str(subject.subject_name or "").strip(),
                "credits": int(subject.credits or 0),
                "class_code": str(section.class_code or "").strip(),
                "instructor_name": str((sessions[0].instructor_name if sessions else section.instructor_name) or "").strip(),
                "room": str((sessions[0].room if sessions else section.room) or "").strip(),
                "schedule_text": str(section.schedule_text or "").strip() or "--",
                "schedule_slots": slots,
                "schedule_slot_texts": slot_texts if slot_texts else [str(section.schedule_text or "").strip() or "--"],
            }
        )
    rows.sort(key=lambda item: (item["subject_code"], item["class_code"]))
    return rows


def _parse_iso_date_safe(value):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def _slot_is_active_on_weekday_date(slot, weekday_date):
    if not isinstance(weekday_date, date):
        return False
    start_date = _parse_iso_date_safe((slot or {}).get("start_date"))
    end_date = _parse_iso_date_safe((slot or {}).get("end_date"))
    if isinstance(start_date, date) and (start_date.year < 2000 or start_date.year > 2100):
        start_date = None
    if isinstance(end_date, date) and (end_date.year < 2000 or end_date.year > 2100):
        end_date = None

    if start_date and end_date and end_date < start_date:
        start_date, end_date = end_date, start_date

    if start_date and weekday_date < start_date:
        return False
    if end_date and weekday_date > end_date:
        return False
    return True


def _resolve_term_start_date(selected_records, selected_year="", selected_semester=0):
    section_ids = []
    for item in (selected_records or []):
        section = getattr(item, "section", None) or item
        section_id = int(getattr(section, "id", 0) or 0)
        if section_id > 0:
            section_ids.append(section_id)
    section_ids = [value for value in section_ids if value > 0]

    if section_ids:
        year_bounds = None
        year_match = re.match(r"^\s*(\d{4})\s*[-/]\s*(\d{4})\s*$", str(selected_year or "").strip())
        if year_match:
            bound_start = int(year_match.group(1))
            bound_end = int(year_match.group(2))
            if bound_end < bound_start:
                bound_start, bound_end = bound_end, bound_start
            year_bounds = (bound_start, bound_end)

        session_start_dates = OpenCourseSession.objects.filter(
            is_active=True,
            section_id__in=section_ids,
            start_date__isnull=False,
        ).order_by("start_date", "id").values_list("start_date", flat=True)

        for candidate in session_start_dates:
            if not isinstance(candidate, date):
                continue
            candidate_year = int(candidate.year or 0)
            if candidate_year < 2000 or candidate_year > 2100:
                continue
            if year_bounds and not (year_bounds[0] <= candidate_year <= year_bounds[1]):
                continue
            return candidate
    return None


def _build_week_info(week_offset=None, term_start_date=None):
    week_offset_value = int(week_offset or 0) if week_offset is not None else 0
    today = timezone.localdate()
    current_monday = today - timedelta(days=today.weekday())

    if isinstance(term_start_date, date):
        anchor_monday = term_start_date - timedelta(days=term_start_date.weekday())
        min_offset = -((-(anchor_monday - current_monday).days) // 7)
        if week_offset is None:
            # Khi chưa có offset tuần cụ thể, ưu tiên mở đúng tuần bắt đầu
            # c?a h?c k? dang ch?n d? không b? tr?ng l?ch ? h?c k? cu.
            week_offset_value = min_offset
        elif week_offset_value < min_offset:
            week_offset_value = min_offset

    week_start = current_monday + timedelta(days=week_offset_value * 7)
    week_end = week_start + timedelta(days=6)
    iso_week_number = int(week_start.strftime("%V"))

    display_week_number = iso_week_number
    if isinstance(term_start_date, date):
        anchor_monday = term_start_date - timedelta(days=term_start_date.weekday())
        display_week_number = ((week_start - anchor_monday).days // 7) + 1

    day_dates = []
    for day_code in range(2, 9):
        day_date = week_start + timedelta(days=day_code - 2)
        day_dates.append(
            {
                "day_of_week": day_code,
                "day_label": SCHEDULE_WEEKDAY_LABELS[day_code],
                "date_text": day_date.strftime("%d/%m"),
                "iso_date": day_date.isoformat(),
            }
        )

    if display_week_number < 1:
        week_label = f"Trước tuần học [{week_start:%d/%m} - {week_end:%d/%m, %Y}]"
    else:
        week_label = f"Tuần {int(display_week_number)} [{week_start:%d/%m} - {week_end:%d/%m, %Y}]"

    return {
        "offset": week_offset_value,
        "week_number": int(display_week_number),
        "iso_week_number": iso_week_number,
        "start_date": week_start.isoformat(),
        "end_date": week_end.isoformat(),
        "label": week_label,
        "day_dates": day_dates,
    }


def _build_schedule_dashboard_payload(request, week_offset=0):
    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    # Ưu tiên niên khóa đã resolve trong profile (gồm cả dữ liệu suy luận chuẩn hóa).
    student_academic_year = _normalize_academic_year(profile.get("academic_year", ""))
    if not student_academic_year:
        student_academic_year = _normalize_academic_year(getattr(admin_student, "academic_year", "")) if admin_student else ""
    if not student_academic_year:
        student_academic_year = _normalize_academic_year(
            _infer_student_academic_year(
                student_code=profile.get("student_code", ""),
                class_name=profile.get("class_name", ""),
            )
        )
    if not student_academic_year:
        student_academic_year = _normalize_academic_year(_resolve_student_program_info(profile).get("academic_year", ""))
    valid_years_by_student = _expand_program_academic_years(student_academic_year)

    week_info = _build_week_info(week_offset)
    empty_payload = {
        "profile": {
            "full_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
        },
        "filters": {
            "years": [],
            "semesters": [],
            "selected": {
                "academic_year": "",
                "semester": 0,
            },
        },
        "summary": {
            "subject_count": 0,
            "credit_count": 0,
        },
        "publication": {
            "status": "draft",
            "is_published": False,
        },
        "rows": [],
        "week": week_info,
        "weekly_events": [],
    }

    registration_items = []
    if admin_student:
        registration_items = list(
            SubjectRegistrationItem.objects.filter(
                registration__student=admin_student,
                registration__status=SubjectRegistration.STATUS_CONFIRMED,
                status=SubjectRegistrationItem.STATUS_ACTIVE,
            ).select_related("section", "section__subject")
        )
    sections_by_id = {}
    for item in registration_items:
        section = getattr(item, "section", None)
        section_id = int(getattr(section, "id", 0) or 0)
        if section_id <= 0:
            continue
        class_code = str(getattr(section, "class_code", "") or "").strip()
        if class_code.startswith("CTDT"):
            continue
        if section_id not in sections_by_id:
            sections_by_id[section_id] = section
    registered_sections = list(sections_by_id.values())

    term_pairs = sorted(
        {
        (_normalize_academic_year(item.academic_year), int(item.semester or 0))
        for item in registered_sections
        if _normalize_academic_year(item.academic_year) and int(item.semester or 0) > 0
        },
        key=lambda value: _term_sort_key(value[0], value[1]),
        reverse=True,
    )
    years_from_records = sorted({item[0] for item in term_pairs}, key=lambda value: _term_sort_key(value, 0), reverse=True)
    years = list(valid_years_by_student) if valid_years_by_student else years_from_records

    selected_year = _normalize_academic_year(request.GET.get("academic_year", ""))

    if selected_year not in years:
        selected_year = years[0] if years else ""

    if selected_year:
        # Danh sách học kỳ hợp lệ luôn cố định theo năm học trong niên khóa.
        available_semesters = [1, 2, 3]
    else:
        available_semesters = []
    semester_raw = str(request.GET.get("semester", "")).strip()
    selected_semester = int(semester_raw) if semester_raw.isdigit() else 0
    semester_filter_explicit = semester_raw.isdigit() and selected_semester > 0
    semesters_from_records = sorted(
        {
            int(semester or 0)
            for year, semester in term_pairs
            if _normalize_academic_year(year) == selected_year and int(semester or 0) > 0
        },
        reverse=True,
    )
    if selected_semester not in available_semesters:
        if not semester_filter_explicit and semesters_from_records:
            selected_semester = semesters_from_records[0]
        else:
            selected_semester = available_semesters[0] if available_semesters else 0

    selected_records = [
        item
        for item in registered_sections
        if _normalize_academic_year(item.academic_year) == selected_year and int(item.semester or 0) == selected_semester
    ]
    term_start_date = _resolve_term_start_date(
        selected_records,
        selected_year=selected_year,
        selected_semester=selected_semester,
    )
    week_info = _build_week_info(week_offset, term_start_date=term_start_date)
    student_cohort = str(getattr(admin_student, "class_name", "") or "").strip()
    if not student_cohort:
        student_cohort = str(profile.get("class_name") or "").strip()
    is_published = _is_schedule_term_published(
        selected_year,
        selected_semester,
        cohort=student_cohort,
    )
    # Với study-schedule, nếu sinh viên đã có lịch đăng ký ở kỳ đang chọn
    # thì vẫn hiển thị để tránh rỗng dữ liệu khi trạng thái công bố chưa đồng bộ.
    rows = _build_schedule_rows(selected_records) if (is_published or selected_records) else []

    subject_count = len({item["section_id"] for item in rows})
    credit_count = sum(int(item["credits"] or 0) for item in rows)

    week_day_dates_by_code = {
        int(item.get("day_of_week") or 0): _parse_iso_date_safe(item.get("iso_date"))
        for item in (week_info.get("day_dates") or [])
    }
    weekly_events = []
    deferred_events_without_date_check = []
    for row in rows:
        color = SCHEDULE_COLOR_PALETTES[int(row["section_id"]) % len(SCHEDULE_COLOR_PALETTES)]
        for slot in row.get("schedule_slots") or []:
            day_code = int(slot.get("day_of_week") or 0)
            weekday_date = week_day_dates_by_code.get(day_code)
            if day_code < 2 or day_code > 8:
                continue
            start_period = int(slot["start_period"])
            end_period = int(slot["end_period"])
            start_period = max(min(start_period, 9), 1)
            end_period = max(min(end_period, 9), start_period)
            event_item = {
                "day_of_week": day_code,
                "top": (start_period - 1) * 80,
                "height": max((end_period - start_period + 1) * 80 - 2, 78),
                "subject_code": row["subject_code"],
                "subject_name": row["subject_name"],
                "room": row["room"],
                "instructor_name": row["instructor_name"],
                "period_label": slot["period_label"],
                "class_code": row["class_code"],
                "color": color,
            }
            if _slot_is_active_on_weekday_date(slot, weekday_date):
                weekly_events.append(event_item)
            else:
                deferred_events_without_date_check.append(event_item)

    # Nếu tuần đang xem lệch xa khoảng ngày hiệu lực của session (ví dụ còn lưu offset cũ),
    # vẫn ưu tiên hiển thị lịch học của học kỳ thay vì để bảng trống hoàn toàn.
    if not weekly_events and deferred_events_without_date_check:
        weekly_events = list(deferred_events_without_date_check)

    weekly_events.sort(key=lambda item: (item["day_of_week"], item["top"], item["subject_code"]))

    return {
        "profile": {
            "full_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
        },
        "filters": {
            "years": years,
            "semesters": available_semesters,
            "selected": {
                "academic_year": selected_year,
                "semester": selected_semester,
            },
        },
        "summary": {
            "subject_count": subject_count,
            "credit_count": credit_count,
        },
        "publication": {
            "status": "published" if is_published else "draft",
            "is_published": is_published,
        },
        "rows": rows,
        "week": week_info,
        "weekly_events": weekly_events,
    }


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def study_schedule_dashboard_api(request):
    week_offset_raw = request.GET.get("week_offset", None)
    if week_offset_raw is None:
        week_offset = None
    else:
        week_offset_text = str(week_offset_raw).strip()
        if week_offset_text == "":
            week_offset = None
        elif re.match(r"^-?\d+$", week_offset_text):
            week_offset = int(week_offset_text)
        else:
            week_offset = 0
    payload = _build_schedule_dashboard_payload(request, week_offset=week_offset)
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def semester_schedule_dashboard_api(request):
    payload = _build_schedule_dashboard_payload(request, week_offset=0)
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


@login_required(login_url="webs:signin")
def study_schedule(request):
    payload = _build_schedule_dashboard_payload(request, week_offset=None)
    return render(
        request,
        "student/study-schedule/study-schedule.html",
        {
            "student_name": payload["profile"]["full_name"],
            "student_code": payload["profile"]["student_code"],
            "study_schedule_initial_payload": payload,
        },
    )


@login_required(login_url="webs:signin")
def semester_schedule(request):
    payload = _build_schedule_dashboard_payload(request, week_offset=0)
    return render(
        request,
        "student/study-schedule/semester-schedule.html",
        {
            "student_name": payload["profile"]["full_name"],
            "student_code": payload["profile"]["student_code"],
            "semester_schedule_initial_payload": payload,
        },
    )


@login_required(login_url="webs:signin")
def exam_schedule(request):
    profile = _resolve_student_profile(request)
    payload = _build_student_exam_schedule_payload(request)
    return render(
        request,
        "student/exam-schedule/exam-schedule.html",
        {
            "student_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
            "exam_schedule_payload": payload,
        },
    )


def _student_exam_schedule_table_columns():
    try:
        with connection.cursor() as cursor:
            cursor.execute("SHOW COLUMNS FROM adminpanel_examschedule")
            rows = cursor.fetchall() or []
        return {str(row[0]).strip() for row in rows if row and row[0]}
    except Exception:
        return set()


def _student_exam_schedule_schema_mode():
    columns = _student_exam_schedule_table_columns()
    if not columns:
        return "unknown"
    current_required = {"class_name", "subject_id", "academic_year", "semester", "exam_type", "is_published"}
    legacy_required = {"section_id", "exam_format", "status"}
    if current_required.issubset(columns):
        return "current"
    if legacy_required.issubset(columns):
        return "legacy"
    return "unknown"


def _build_student_exam_schedule_payload(request):
    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    student_academic_year = _normalize_academic_year(getattr(admin_student, "academic_year", "")) if admin_student else ""
    if not student_academic_year:
        student_academic_year = _normalize_academic_year(profile.get("academic_year", ""))
    if not student_academic_year:
        student_academic_year = _normalize_academic_year(
            _infer_student_academic_year(
                student_code=profile.get("student_code", ""),
                class_name=profile.get("class_name", ""),
            )
        )
    if not student_academic_year:
        student_academic_year = _normalize_academic_year(_resolve_student_program_info(profile).get("academic_year", ""))
    years_by_student = sorted(
        _expand_program_academic_years(student_academic_year),
        key=lambda value: _term_sort_key(value, 0),
        reverse=True,
    )
    selected_year_raw = str(request.GET.get("academic_year", "")).strip()
    selected_year = _normalize_academic_year(selected_year_raw)
    semester_raw = str(request.GET.get("semester", "")).strip()
    selected_semester = int(semester_raw) if semester_raw.isdigit() else 0
    year_filter_explicit = bool(selected_year_raw)
    semester_filter_explicit = semester_raw.isdigit() and selected_semester > 0

    current_year, current_semester = _resolve_current_registration_term()
    current_year = _normalize_academic_year(current_year)
    try:
        current_semester = int(current_semester or 0)
    except (TypeError, ValueError):
        current_semester = 0

    def _choose_non_future_year(options, reference_year):
        normalized_options = []
        for option in list(options or []):
            year_text = _normalize_academic_year(option)
            if year_text:
                normalized_options.append(year_text)
        if not normalized_options:
            return ""
        if not reference_year:
            normalized_options.sort(key=lambda value: _term_sort_key(value, 0))
            return normalized_options[-1]
        ref_key = _term_sort_key(reference_year, 0)
        non_future = []
        for option in normalized_options:
            option_key = _term_sort_key(option, 0)
            if option_key and option_key <= ref_key:
                non_future.append(option)
        if non_future:
            non_future.sort(key=lambda value: _term_sort_key(value, 0), reverse=True)
            return non_future[0]
        normalized_options.sort(key=lambda value: _term_sort_key(value, 0))
        return normalized_options[0]

    initial_default_year = selected_year
    if initial_default_year not in years_by_student:
        if current_year in years_by_student:
            initial_default_year = current_year
        else:
            initial_default_year = _choose_non_future_year(years_by_student, current_year)

    initial_default_semester = selected_semester if selected_semester in {1, 2, 3} else 0
    if initial_default_semester == 0 and not semester_filter_explicit and initial_default_year == current_year and current_semester in {1, 2, 3}:
        initial_default_semester = current_semester

    empty_payload = {
        "filters": {
            "years": years_by_student,
            "semesters": [1, 2, 3],
            "selected_year": initial_default_year,
            "selected_semester": initial_default_semester,
        },
        "rows": [],
    }
    if not admin_student:
        return empty_payload

    allowed_registration_statuses = ["pending", "confirmed", "approved", "registered"]
    active_registration_items = list(
        SubjectRegistrationItem.objects.filter(
            registration__student=admin_student,
            registration__status__in=allowed_registration_statuses,
        )
        .exclude(status=SubjectRegistrationItem.STATUS_DROPPED)
        .select_related("registration", "section", "section__subject")
    )
    if not active_registration_items:
        return empty_payload

    registration_terms = set()
    registered_sections_by_id = {}
    registered_term_keys = set()
    registered_classes = set()
    registered_subject_ids = set()
    for item in active_registration_items:
        section = getattr(item, "section", None)
        subject = getattr(section, "subject", None) if section else None
        section_id = int(getattr(section, "id", 0) or 0)
        subject_id = int(getattr(subject, "id", 0) or 0)
        year_text = _normalize_academic_year(getattr(section, "academic_year", "")) if section else ""
        try:
            semester_value = int(getattr(section, "semester", 0) or 0) if section else 0
        except (TypeError, ValueError):
            semester_value = 0
        class_name = str(getattr(section, "cohort", "") or "").strip().upper()
        if not class_name:
            class_name = str(getattr(section, "class_code", "") or "").strip().upper()
        if section_id <= 0 or subject_id <= 0 or not year_text or semester_value not in {1, 2, 3}:
            continue
        registered_sections_by_id[section_id] = {
            "class_name": class_name,
            "subject_id": subject_id,
            "academic_year": year_text,
            "semester": semester_value,
        }
        registration_terms.add((year_text, semester_value))
        registered_term_keys.add((class_name, subject_id, year_text, semester_value))
        registered_classes.add(class_name)
        registered_subject_ids.add(subject_id)
    if not registered_sections_by_id:
        return empty_payload

    schema_mode = _student_exam_schedule_schema_mode()
    published_rows = []
    if schema_mode == "legacy":
        section_ids = sorted(registered_sections_by_id.keys())
        placeholders = ", ".join(["%s"] * len(section_ids))
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"""
                    SELECT
                        es.id,
                        es.section_id,
                        COALESCE(sub.subject_code, ''),
                        COALESCE(sub.subject_name, ''),
                        es.exam_date,
                        COALESCE(es.exam_shift, ''),
                        COALESCE(es.exam_room, ''),
                        COALESCE(es.exam_format, ''),
                        es.published_at
                    FROM adminpanel_examschedule es
                    LEFT JOIN adminpanel_opencoursesection sec ON sec.id = es.section_id
                    LEFT JOIN adminpanel_subject sub ON sub.id = sec.subject_id
                    WHERE es.section_id IN ({placeholders})
                      AND (LOWER(COALESCE(es.status, '')) = 'published' OR es.published_at IS NOT NULL)
                    ORDER BY es.exam_date ASC, es.exam_shift ASC, es.id DESC
                    """,
                    section_ids,
                )
                for row in cursor.fetchall():
                    row_id, section_id, subject_code, subject_name, exam_date, exam_shift, exam_room, exam_format, published_at = row
                    section_meta = registered_sections_by_id.get(int(section_id or 0))
                    if not section_meta:
                        continue
                    format_text = str(exam_format or "").strip().lower()
                    exam_type_label = "Trắc nghiệm" if ("trắc" in format_text or "multiple" in format_text) else "Tự luận"
                    published_at_text = ""
                    if published_at:
                        local_published_at = timezone.localtime(published_at) if timezone.is_aware(published_at) else published_at
                        published_at_text = local_published_at.strftime("%d/%m/%Y %H:%M")
                    published_rows.append(
                        {
                            "id": int(row_id or 0),
                            "section_id": int(section_id or 0),
                            "class_name": str(section_meta.get("class_name") or ""),
                            "subject_code": str(subject_code or ""),
                            "subject_name": str(subject_name or ""),
                            "academic_year": str(section_meta.get("academic_year") or ""),
                            "semester": int(section_meta.get("semester") or 0),
                            "exam_date": exam_date,
                            "exam_shift": str(exam_shift or ""),
                            "exam_room": str(exam_room or ""),
                            "exam_type_label": exam_type_label,
                            "published_at_text": published_at_text,
                        }
                    )
        except (ProgrammingError, OperationalError):
            published_rows = []
    else:
        try:
            schedules_qs = (
                ExamSchedule.objects.filter(
                    Q(is_published=True) | Q(published_at__isnull=False),
                    subject_id__in=registered_subject_ids,
                    class_name__in=registered_classes,
                )
                .select_related("subject")
                .order_by("exam_date", "exam_shift", "-id")
            )
            for row in schedules_qs:
                row_class_name = str(getattr(row, "class_name", "") or "").strip().upper()
                row_year = _normalize_academic_year(getattr(row, "academic_year", ""))
                try:
                    row_semester = int(getattr(row, "semester", 0) or 0)
                except (TypeError, ValueError):
                    row_semester = 0
                row_subject_id = int(getattr(row, "subject_id", 0) or 0)
                if (row_class_name, row_subject_id, row_year, row_semester) not in registered_term_keys:
                    continue
                published_at = getattr(row, "published_at", None)
                published_at_text = ""
                if published_at:
                    local_published_at = timezone.localtime(published_at) if timezone.is_aware(published_at) else published_at
                    published_at_text = local_published_at.strftime("%d/%m/%Y %H:%M")
                exam_type = str(getattr(row, "exam_type", "") or "").strip()
                published_rows.append(
                    {
                        "id": int(row.id or 0),
                        "section_id": 0,
                        "class_name": row_class_name,
                        "subject_code": str(getattr(row.subject, "subject_code", "") or ""),
                        "subject_name": str(getattr(row.subject, "subject_name", "") or ""),
                        "academic_year": row_year,
                        "semester": row_semester,
                        "exam_date": getattr(row, "exam_date", None),
                        "exam_shift": str(getattr(row, "exam_shift", "") or ""),
                        "exam_room": str(getattr(row, "exam_room", "") or ""),
                        "exam_type_label": "Tự luận" if exam_type == ExamSchedule.EXAM_TYPE_ESSAY else "Trắc nghiệm",
                        "published_at_text": published_at_text,
                    }
                )
        except (ProgrammingError, OperationalError):
            published_rows = []

    years = list(years_by_student)
    for year_item, _semester_item in sorted(
        registration_terms,
        key=lambda value: _term_sort_key(value[0], value[1]),
        reverse=True,
    ):
        if year_item and year_item not in years:
            years.append(year_item)
    published_term_pairs = sorted(
        {
            (
                _normalize_academic_year(item.get("academic_year", "")),
                int(item.get("semester") or 0),
            )
            for item in published_rows
            if _normalize_academic_year(item.get("academic_year", "")) and int(item.get("semester") or 0) in {1, 2, 3}
        },
        key=lambda value: _term_sort_key(value[0], value[1]),
        reverse=True,
    )
    if selected_year not in years:
        if year_filter_explicit:
            selected_year = _choose_non_future_year(years, current_year)
        elif current_year in years and (current_year, current_semester) in set(published_term_pairs) | set(registration_terms):
            selected_year = current_year
        elif published_term_pairs:
            selected_year = published_term_pairs[0][0]
        elif registration_terms:
            latest_registration_term = sorted(
                registration_terms,
                key=lambda value: _term_sort_key(value[0], value[1]),
                reverse=True,
            )[0]
            selected_year = latest_registration_term[0]
        elif current_year in years:
            selected_year = current_year
        else:
            selected_year = _choose_non_future_year(years, current_year)
    if selected_semester not in {0, 1, 2, 3}:
        selected_semester = 0
    if selected_semester == 0 and not semester_filter_explicit:
        semesters_with_exam_data = sorted(
            {
                int(item.get("semester") or 0)
                for item in published_rows
                if _normalize_academic_year(item.get("academic_year", "")) == selected_year
                and int(item.get("semester") or 0) in {1, 2, 3}
            }
        )
        semesters_with_registration = sorted(
            {
                int(semester_value or 0)
                for year_text, semester_value in registration_terms
                if _normalize_academic_year(year_text) == selected_year
                and int(semester_value or 0) in {1, 2, 3}
            }
        )
        if selected_year == current_year and current_semester in {1, 2, 3}:
            if current_semester in semesters_with_exam_data:
                selected_semester = current_semester
            elif semesters_with_exam_data:
                selected_semester = semesters_with_exam_data[-1]
            elif current_semester in semesters_with_registration:
                selected_semester = current_semester
            elif semesters_with_registration:
                selected_semester = semesters_with_registration[-1]
        else:
            if semesters_with_exam_data:
                selected_semester = semesters_with_exam_data[-1]
            elif semesters_with_registration:
                selected_semester = semesters_with_registration[-1]
    filtered_rows = []
    for item in published_rows:
        item_year = _normalize_academic_year(item.get("academic_year", ""))
        item_semester = int(item.get("semester", 0) or 0)
        if selected_year and item_year != selected_year:
            continue
        if selected_semester in {1, 2, 3} and item_semester != selected_semester:
            continue
        exam_date = item.get("exam_date")
        exam_date_text = ""
        if exam_date:
            exam_date_text = exam_date.strftime("%d/%m/%Y") if hasattr(exam_date, "strftime") else str(exam_date)
        filtered_rows.append(
            {
                **item,
                "exam_date_text": exam_date_text,
            }
        )
    filtered_rows.sort(
        key=lambda row: (
            _term_sort_key(str(row.get("academic_year") or ""), int(row.get("semester") or 0)) or (0, 0),
            row.get("exam_date_text") or "",
            str(row.get("exam_shift") or ""),
        ),
        reverse=True,
    )
    return {
        "filters": {
            "years": years,
            "semesters": [1, 2, 3],
            "selected_year": selected_year,
            "selected_semester": selected_semester,
        },
        "rows": filtered_rows,
    }


# =========================================================
def _grade_4_and_letter(score_10):
    if score_10 is None:
        return None, "--"
    score = float(score_10)
    if score >= 8.5:
        return 4.0, "A"
    if score >= 8.0:
        return 3.5, "B+"
    if score >= 7.0:
        return 3.0, "B"
    if score >= 6.5:
        return 2.5, "C+"
    if score >= 5.5:
        return 2.0, "C"
    if score >= 5.0:
        return 1.5, "D+"
    if score >= 4.0:
        return 1.0, "D"
    return 0.0, "F"


def _academic_rank_from_gpa(gpa_4):
    try:
        gpa = float(gpa_4)
    except (TypeError, ValueError):
        return "__"
    if gpa < 0:
        return "__"
    if gpa >= 3.6:
        return "Xuất sắc"
    if gpa >= 3.2:
        return "Giỏi"
    if gpa >= 2.5:
        return "Khá"
    if gpa >= 2.0:
        return "Trung bình"
    if gpa >= 1.0:
        return "Yếu"
    return "Kém"


def _warning_thresholds_from_setting():
    setting = GeneralSetting.objects.order_by("id").first()
    return warning_thresholds_from_values(
        level_3=getattr(setting, "warning_level_3_gpa", 1.0),
        level_2=getattr(setting, "warning_level_2_gpa", 1.5),
        level_1=getattr(setting, "warning_level_1_gpa", 2.0),
    )


def _warning_level_from_cumulative_gpa(cumulative_gpa, thresholds):
    return warning_level_from_cumulative_gpa(cumulative_gpa, thresholds)


def _build_academic_results_payload(request, prefer_non_future_default=False):
    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    program = _resolve_student_program(profile)
    program_subject_ids = set()

    # Tổng tín chỉ chuẩn: ưu tiên theo CTĐT đã map, chỉ fallback về hồ sơ sinh viên khi CTĐT thiếu dữ liệu.
    resolved_required_credits = 0
    student_required_credits = 0
    if admin_student is not None:
        try:
            student_required_credits = int(getattr(admin_student, "required_credits", 0) or 0)
        except (TypeError, ValueError):
            student_required_credits = 0

    if program is not None:
        try:
            resolved_required_credits = int(getattr(program, "required_credits", 0) or 0)
        except (TypeError, ValueError):
            resolved_required_credits = 0
        if resolved_required_credits <= 0:
            program_courses = (
                TrainingProgramCourse.objects.filter(program=program)
                .select_related("subject")
                .order_by("subject__subject_code")
            )
            seen_subject_ids = set()
            resolved_required_credits = 0
            for item in program_courses:
                subject_id = int(item.subject_id or 0)
                if subject_id <= 0 or subject_id in seen_subject_ids:
                    continue
                seen_subject_ids.add(subject_id)
                program_subject_ids.add(subject_id)
                resolved_required_credits += int(item.subject.credits or 0)
        else:
            program_subject_ids = {
                int(subject_id)
                for subject_id in TrainingProgramCourse.objects.filter(program=program).values_list("subject_id", flat=True)
                if int(subject_id or 0) > 0
            }
    if resolved_required_credits <= 0 and student_required_credits > 0:
        resolved_required_credits = student_required_credits

    knowledge_meta = {
        Subject.KNOWLEDGE_BLOCK_DAI_CUONG: {"label": "Đại cương", "color_class": "bg-emerald-500"},
        Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH: {"label": "Cơ sở ngành", "color_class": "bg-primary"},
        Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH: {"label": "Chuyên ngành", "color_class": "bg-indigo-400"},
    }
    knowledge_block_alias_map = {
        Subject.KNOWLEDGE_BLOCK_DAI_CUONG: Subject.KNOWLEDGE_BLOCK_DAI_CUONG,
        Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH: Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH,
        Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH: Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH,
        "dai cuong": Subject.KNOWLEDGE_BLOCK_DAI_CUONG,
        "đại cương": Subject.KNOWLEDGE_BLOCK_DAI_CUONG,
        "co so nganh": Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH,
        "cơ sở ngành": Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH,
        "chuyen nganh": Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH,
        "chuyên ngành": Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH,
    }

    def _resolve_knowledge_block_key(raw_value):
        normalized_key = str(raw_value or "").strip().lower()
        return knowledge_block_alias_map.get(
            normalized_key,
            Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH,
        )

    def _build_knowledge_blocks(passed_subject_ids):
        knowledge_progress_map = {
            Subject.KNOWLEDGE_BLOCK_DAI_CUONG: {"total_credits": 0, "earned_credits": 0},
            Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH: {"total_credits": 0, "earned_credits": 0},
            Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH: {"total_credits": 0, "earned_credits": 0},
        }
        normalized_passed_subject_ids = {
            int(subject_id)
            for subject_id in (passed_subject_ids or set())
            if int(subject_id or 0) > 0
        }
        passed_subject_codes = {
            str(subject_code or "").strip().upper()
            for subject_code in Subject.objects.filter(id__in=normalized_passed_subject_ids).values_list(
                "subject_code",
                flat=True,
            )
            if str(subject_code or "").strip()
        }

        def _subject_dedupe_key(subject_obj):
            subject_code = str(getattr(subject_obj, "subject_code", "") or "").strip().upper()
            if subject_code:
                return f"code:{subject_code}"
            return f"id:{int(getattr(subject_obj, 'id', 0) or 0)}"

        program_courses = []
        if program:
            program_courses = list(
                TrainingProgramCourse.objects.filter(program=program)
                .select_related("subject")
                .order_by("subject__subject_code")
            )

        if program_courses:
            seen_subject_keys = set()
            for item in program_courses:
                subject = item.subject
                subject_id = int(subject.id or 0)
                dedupe_key = _subject_dedupe_key(subject)
                if dedupe_key in seen_subject_keys:
                    continue
                seen_subject_keys.add(dedupe_key)

                block_key = _resolve_knowledge_block_key(subject.knowledge_block)
                credits = int(subject.credits or 0)
                knowledge_progress_map[block_key]["total_credits"] += credits
                subject_code_key = str(subject.subject_code or "").strip().upper()
                if subject_code_key in passed_subject_codes or subject_id in normalized_passed_subject_ids:
                    knowledge_progress_map[block_key]["earned_credits"] += credits
        else:
            # Fallback an toàn: nếu chưa map được CTĐT theo TrainingProgramCourse,
            # lấy mẫu số theo danh mục môn Subject đang active để tránh hiển thị 0/0.
            seen_subject_keys = set()
            for subject in Subject.objects.filter(is_active=True).order_by("subject_code"):
                dedupe_key = _subject_dedupe_key(subject)
                if dedupe_key in seen_subject_keys:
                    continue
                seen_subject_keys.add(dedupe_key)
                block_key = _resolve_knowledge_block_key(subject.knowledge_block)
                credits = int(subject.credits or 0)
                knowledge_progress_map[block_key]["total_credits"] += credits
                subject_id = int(subject.id or 0)
                subject_code_key = str(subject.subject_code or "").strip().upper()
                if subject_code_key in passed_subject_codes or subject_id in normalized_passed_subject_ids:
                    knowledge_progress_map[block_key]["earned_credits"] += credits

        knowledge_blocks = []
        for block_key in [
            Subject.KNOWLEDGE_BLOCK_DAI_CUONG,
            Subject.KNOWLEDGE_BLOCK_CO_SO_NGANH,
            Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH,
        ]:
            block_data = knowledge_progress_map[block_key]
            total_block_credits = int(block_data["total_credits"] or 0)
            earned_block_credits = min(int(block_data["earned_credits"] or 0), total_block_credits)
            percent = min(round((earned_block_credits / total_block_credits) * 100), 100) if total_block_credits > 0 else 0
            knowledge_blocks.append(
                {
                    "key": block_key,
                    "label": knowledge_meta[block_key]["label"],
                    "earned_credits": earned_block_credits,
                    "total_credits": total_block_credits,
                    "percent": percent,
                    "color_class": knowledge_meta[block_key]["color_class"],
                }
            )
        return knowledge_blocks

    selected_year_raw = str(request.GET.get("academic_year", "")).strip()
    selected_year = _normalize_academic_year(selected_year_raw)
    semester_raw = str(request.GET.get("semester", "")).strip()
    selected_semester = int(semester_raw) if semester_raw.isdigit() else 0
    year_filter_explicit = bool(selected_year_raw)
    semester_filter_explicit = semester_raw.isdigit() and selected_semester > 0
    semester_all_selected = semester_raw == "0"
    current_year_default, current_semester_default = _resolve_current_registration_term()
    current_year_default = _normalize_academic_year(current_year_default)
    try:
        current_semester_default = int(current_semester_default or 0)
    except (TypeError, ValueError):
        current_semester_default = 0
    student_academic_year = _normalize_academic_year(getattr(admin_student, "academic_year", "")) if admin_student else ""
    if not student_academic_year:
        student_academic_year = _normalize_academic_year(profile.get("academic_year", ""))
    if not student_academic_year:
        student_academic_year = _normalize_academic_year(
            _infer_student_academic_year(
                student_code=profile.get("student_code", ""),
                class_name=profile.get("class_name", ""),
            )
        )
    if not student_academic_year:
        student_academic_year = _normalize_academic_year(_resolve_student_program_info(profile).get("academic_year", ""))
    valid_years_by_student = sorted(
        _expand_program_academic_years(student_academic_year),
        key=lambda value: _term_sort_key(value, 0),
        reverse=True,
    )

    empty_payload = {
        "profile": {
            "full_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
        },
        "filters": {
            "years": [],
            "semesters": [],
            "selected": {"academic_year": "", "semester": 0},
        },
        "summary": {
            "cumulative_gpa": 0,
            "semester_gpa": 0,
            "earned_credits": 0,
            "required_credits": int(resolved_required_credits or 0),
            "has_evaluable_data": False,
            "progress_percent": 0,
            "rank_label": "__",
            "failed_courses": 0,
            "failed_credits": 0,
            "warning_level": 0,
            "warning_title": "Không có cảnh báo",
            "warning_message": "Bạn hiện không có cảnh báo học vụ.",
            "registered_credits": 0,
        },
        "credit_chart": [],
        "knowledge_blocks": [
            *_build_knowledge_blocks(set()),
        ],
        "knowledge_summary": {
            "remaining_credits": int(resolved_required_credits or 0),
        },
        "rows": [],
        "term_summary": {
            "registered_credits": 0,
            "earned_credits": 0,
            "failed_courses": 0,
            "semester_gpa": 0,
        },
    }

    preferred_year_default, preferred_semester_default = _resolve_subject_registration_term(
        profile,
        admin_student=admin_student,
        program=program,
    )
    preferred_year_default = _normalize_academic_year(preferred_year_default)
    try:
        preferred_semester_default = int(preferred_semester_default or 0)
    except (TypeError, ValueError):
        preferred_semester_default = 0

    def _pick_closest_non_future_year(options, reference_year):
        normalized_ref = _normalize_academic_year(reference_year)
        if not options:
            return ""
        if normalized_ref and normalized_ref in options:
            return normalized_ref
        ref_key = _term_sort_key(normalized_ref, 0) if normalized_ref else None
        if ref_key:
            non_future = [
                year_item
                for year_item in options
                if _term_sort_key(year_item, 0) <= ref_key
            ]
            if non_future:
                return non_future[0]
        return options[-1]

    years = list(valid_years_by_student)
    if selected_year not in years:
        if bool(prefer_non_future_default):
            selected_year = _pick_closest_non_future_year(
                years,
                preferred_year_default or current_year_default,
            )
        elif current_year_default and current_year_default in years:
            selected_year = current_year_default
        else:
            selected_year = years[0] if years else ""
    semesters = [1, 2, 3] if selected_year else []
    if selected_semester not in semesters:
        if semester_all_selected:
            selected_semester = 0
        elif (
            bool(prefer_non_future_default)
            and selected_year == preferred_year_default
            and preferred_semester_default in semesters
        ):
            selected_semester = preferred_semester_default
        elif selected_year == current_year_default and current_semester_default in semesters:
            selected_semester = current_semester_default
        else:
            selected_semester = semesters[0] if semesters else 0
    empty_payload["filters"] = {
        "years": years,
        "semesters": semesters,
        "selected": {"academic_year": selected_year, "semester": selected_semester},
    }

    if not admin_student:
        return empty_payload

    records_qs = (
        ScoreRecord.objects.filter(student=admin_student)
        .select_related("section", "section__subject")
        .order_by("-updated_at", "-id")
    )
    records_qs = records_qs.exclude(section__subject__subject_code__iexact="INF0283")
    records_qs = _exclude_auto_generated_score_records(records_qs)
    records_qs = _filter_score_records_by_confirmed_registration(records_qs)
    all_records = list(records_qs)
    if not all_records:
        if not year_filter_explicit and not semester_filter_explicit and years:
            # Không chọn năm học tương lai khi chưa có dữ liệu điểm.
            if bool(prefer_non_future_default):
                selected_year = _pick_closest_non_future_year(
                    years,
                    preferred_year_default or current_year_default,
                )
                if selected_year == preferred_year_default and preferred_semester_default in {1, 2, 3}:
                    selected_semester = preferred_semester_default
                else:
                    selected_semester = 1
            else:
                # Legacy fallback cho luồng không yêu cầu chặn năm tương lai.
                selected_year = years[-1]
                selected_semester = 1
            empty_payload["filters"]["selected"] = {
                "academic_year": selected_year,
                "semester": selected_semester,
            }
        empty_payload["summary"]["required_credits"] = int(resolved_required_credits or 0)
        return empty_payload

    section_ids = {int(item.section_id or 0) for item in all_records if int(item.section_id or 0) > 0}
    section_records_map = defaultdict(list)
    if section_ids:
        section_records_qs = ScoreRecord.objects.filter(section_id__in=section_ids).only(
            "section_id",
            "process_score",
            "final_exam_score",
            "published_process_score",
            "published_final_exam_score",
        )
        for section_record in section_records_qs:
            section_records_map[int(section_record.section_id)].append(section_record)
    section_grading_type_map = {
        section_id: _resolve_section_grading_type(section_records_map.get(section_id, []))
        for section_id in section_ids
    }

    def _record_grading_type(record):
        return section_grading_type_map.get(int(getattr(record, "section_id", 0) or 0), "30_70")

    def _record_total_10(record):
        return _score_total_by_grading_type(
            getattr(record, "process_score", None),
            getattr(record, "final_exam_score", None),
            _record_grading_type(record),
        )

    term_pairs = sorted(
        {
            (_normalize_academic_year(item.section.academic_year), int(item.section.semester or 0))
            for item in all_records
            if _normalize_academic_year(item.section.academic_year) and int(item.section.semester or 0) > 0
        },
        key=lambda value: _term_sort_key(value[0], value[1]),
        reverse=True,
    )
    years_from_records = sorted({item[0] for item in term_pairs}, key=lambda value: _term_sort_key(value, 0), reverse=True)
    years = list(valid_years_by_student)
    for year_item in years_from_records:
        if year_item not in years:
            years.append(year_item)
    if not year_filter_explicit and bool(prefer_non_future_default) and years_from_records:
        # Với academic-warning: mặc định phải bám kỳ đã có dữ liệu thật của sinh viên,
        # tránh nhảy lên năm tương lai chỉ vì nằm trong lộ trình 4 năm.
        selected_year = years_from_records[0]
    if selected_year not in years:
        if bool(prefer_non_future_default):
            selected_year = _pick_closest_non_future_year(
                years,
                preferred_year_default or current_year_default,
            )
        elif current_year_default and current_year_default in years:
            selected_year = current_year_default
        else:
            selected_year = years[0] if years else ""

    semesters = [1, 2, 3] if selected_year else []
    semesters_from_records = sorted(
        {item[1] for item in term_pairs if item[0] == selected_year and int(item[1] or 0) in {1, 2, 3}},
        reverse=True,
    )
    if selected_semester not in semesters:
        if semester_all_selected:
            selected_semester = 0
        elif not semester_filter_explicit and bool(prefer_non_future_default) and semesters_from_records:
            selected_semester = semesters_from_records[0]
        elif (
            bool(prefer_non_future_default)
            and selected_year == preferred_year_default
            and preferred_semester_default in semesters
        ):
            selected_semester = preferred_semester_default
        elif selected_year == current_year_default and current_semester_default in semesters:
            selected_semester = current_semester_default
        else:
            selected_semester = semesters_from_records[0] if semesters_from_records else (semesters[0] if semesters else 0)

    latest_record_by_subject = {}
    for record in all_records:
        subject_id = int(record.section.subject_id)
        if subject_id not in latest_record_by_subject:
            latest_record_by_subject[subject_id] = record

    # Tín chỉ tích lũy: chỉ cộng 1 lần theo mỗi môn đã có kết quả đạt hợp lệ.
    subject_credit_map = {}
    passed_subject_ids = set()
    failed_subject_ids = set()
    for record in all_records:
        subject_id = int(record.section.subject_id or 0)
        if subject_id <= 0:
            continue
        if program_subject_ids and subject_id not in program_subject_ids:
            continue
        subject_credit_map[subject_id] = int(record.section.subject.credits or 0)
        final_10 = _record_total_10(record)
        if final_10 is None:
            continue
        if final_10 >= 4:
            passed_subject_ids.add(subject_id)
            failed_subject_ids.discard(subject_id)
        elif subject_id not in passed_subject_ids:
            failed_subject_ids.add(subject_id)

    earned_credits = sum(int(subject_credit_map.get(subject_id) or 0) for subject_id in passed_subject_ids)
    failed_subject_ids = {subject_id for subject_id in failed_subject_ids if subject_id not in passed_subject_ids}
    failed_credits = sum(int(subject_credit_map.get(subject_id) or 0) for subject_id in failed_subject_ids)
    failed_courses = len(failed_subject_ids)

    weighted_total_all = Decimal("0")
    total_credits_all = 0
    for record in latest_record_by_subject.values():
        subject = record.section.subject
        credits = int(subject.credits or 0)
        final_10 = _record_total_10(record)
        if final_10 is None:
            continue
        grade_4, _ = _grade_4_and_letter(final_10)
        weighted_total_all += Decimal(str(grade_4 or 0)) * Decimal(str(credits))
        total_credits_all += credits

    cumulative_gpa = round(float(weighted_total_all / Decimal(str(total_credits_all))), 2) if total_credits_all else 0
    warning_thresholds = _warning_thresholds_from_setting()
    # Chỉ cảnh báo học vụ khi đã có điểm kết thúc (điểm có thể đủ điều kiện tính GPA).
    if total_credits_all > 0:
        warning_level, warning_title = _warning_level_from_cumulative_gpa(cumulative_gpa, warning_thresholds)
    else:
        warning_level, warning_title = 0, "Không có cảnh báo"

    selected_records = [
        record
        for record in all_records
        if _normalize_academic_year(record.section.academic_year) == selected_year
        and (selected_semester <= 0 or int(record.section.semester or 0) == selected_semester)
    ]
    rows = []
    weighted_total_term = Decimal("0")
    total_credits_term = 0
    registered_credits = 0
    earned_credits_term = 0
    failed_courses_term = 0
    failed_credits_term = 0
    selected_section_ids = {int(record.section_id or 0) for record in selected_records if int(record.section_id or 0) > 0}
    selected_section_ids_with_sessions = set(
        OpenCourseSession.objects.filter(
            section_id__in=selected_section_ids,
            is_active=True,
        ).values_list("section_id", flat=True)
    ) if selected_section_ids else set()
    published_terms = {
        (_normalize_academic_year(year), int(semester or 0))
        for year, semester in SchedulePublication.objects.filter(
            status=SchedulePublication.STATUS_PUBLISHED
        ).values_list("academic_year", "semester")
        if _normalize_academic_year(year) and int(semester or 0) > 0
    }
    selected_record_ids = [int(record.id or 0) for record in selected_records if int(record.id or 0) > 0]
    pending_review_by_subject_id = {}
    if admin_student and selected_record_ids:
        pending_reviews = (
            GradeReviewRequest.objects.filter(
                student=admin_student,
                score_record_id__in=selected_record_ids,
                status=GradeReviewRequest.STATUS_PENDING,
            )
            .select_related("subject")
            .order_by("-created_at", "-id")
        )
        for review in pending_reviews:
            subject_id = int(getattr(review, "subject_id", 0) or 0)
            if subject_id > 0 and subject_id not in pending_review_by_subject_id:
                pending_review_by_subject_id[subject_id] = review

    regrade_window_days = 7
    now_dt = timezone.now()
    for record in selected_records:
        section = record.section
        subject = section.subject
        credits = int(subject.credits or 0)

        process_score = float(record.process_score) if record.process_score is not None else None
        final_exam_score = float(record.final_exam_score) if record.final_exam_score is not None else None
        grading_type = _record_grading_type(record)
        total_10 = _record_total_10(record)
        grade_4, letter = _grade_4_and_letter(total_10)

        section_id = int(section.id or 0)
        section_term_key = (
            _normalize_academic_year(section.academic_year),
            int(section.semester or 0),
        )
        has_real_schedule = (
            section_id > 0
            and section_id in selected_section_ids_with_sessions
            and section_term_key in published_terms
        )
        has_real_score_data = bool(
            total_10 is not None
            or record.process_score is not None
            or record.final_exam_score is not None
            or record.published_process_score is not None
            or record.published_final_exam_score is not None
        )
        # Chỉ hiển thị môn khi đã có lịch học công bố hoặc có dữ liệu điểm thật.
        # Tránh hiển thị "Chưa học" chỉ vì bản ghi điểm placeholder từ CTĐT/đồng bộ cũ.
        if (not has_real_schedule) and (not has_real_score_data):
            continue

        registered_credits += credits
        status_key = "studying" if has_real_schedule else "not_started"
        status_label = "Đang học" if has_real_schedule else "Chưa học"
        status_badge = (
            "bg-blue-100 text-blue-800 dark:bg-blue-900/30 dark:text-blue-300"
            if has_real_schedule
            else "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
        )
        row_class = "hover:bg-slate-50/50 dark:hover:bg-slate-800/30 transition-colors"
        if total_10 is not None:
            weighted_total_term += Decimal(str(grade_4 or 0)) * Decimal(str(credits))
            total_credits_term += credits
            if total_10 >= 4:
                status_key = "passed"
                status_label = "Đã đạt" if grading_type == "0_100" else "Đạt"
                status_badge = "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-400"
                earned_credits_term += credits
            else:
                status_key = "failed"
                status_label = "Không đạt" if grading_type == "0_100" else "Chưa đạt"
                status_badge = "bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-400"
                row_class = "bg-red-50/30 dark:bg-red-950/10 hover:bg-red-50/50 dark:hover:bg-red-950/20 transition-colors"
                failed_courses_term += 1
                failed_credits_term += credits

        regrade_state = "hidden"
        if total_10 is not None:
            has_pending_review = int(subject.id or 0) in pending_review_by_subject_id
            if has_pending_review:
                regrade_state = "submitted"
            else:
                published_at = getattr(record, "updated_at", None)
                if published_at:
                    regrade_deadline = published_at + timedelta(days=regrade_window_days)
                    regrade_state = "available" if now_dt <= regrade_deadline else "expired"
                else:
                    regrade_state = "expired"

        rows.append(
            {
                "score_record_id": int(record.id or 0),
                "subject_id": int(subject.id or 0),
                "subject_code": str(subject.subject_code or "").strip(),
                "subject_name": str(subject.subject_name or "").strip(),
                "credits": credits,
                "process_score_text": "-" if grading_type == "0_100" else (f"{process_score:.1f}" if process_score is not None else "--"),
                "final_exam_score_text": f"{final_exam_score:.1f}" if final_exam_score is not None else "--",
                "total_score_text": f"{float(total_10):.1f}" if total_10 is not None else "--",
                "grade_4_text": f"{float(grade_4):.1f}" if grade_4 is not None else "--",
                "grade_letter": letter if total_10 is not None else "--",
                "status_key": status_key,
                "status_label": status_label,
                "status_badge": status_badge,
                "row_class": row_class,
                "regrade_state": regrade_state,
            }
        )
    rows.sort(key=lambda item: item["subject_code"])

    semester_gpa = round(float(weighted_total_term / Decimal(str(total_credits_term))), 2) if total_credits_term else 0
    required_credits = int(resolved_required_credits or 0)
    progress_percent = min(round((earned_credits / required_credits) * 100), 100) if required_credits > 0 else 0

    chart_source_records = list(all_records)
    if selected_year:
        chart_source_records = [
            record
            for record in chart_source_records
            if _normalize_academic_year(record.section.academic_year) == selected_year
        ]
    if semester_filter_explicit and selected_semester > 0:
        chart_source_records = [
            record
            for record in chart_source_records
            if int(record.section.semester or 0) == selected_semester
        ]

    by_term_records = defaultdict(list)
    for record in chart_source_records:
        year = _normalize_academic_year(record.section.academic_year)
        sem = int(record.section.semester or 0)
        if not year or sem <= 0:
            continue
        by_term_records[(year, sem)].append(record)

    # Nghiệp vụ tín chỉ:
    # - target_credits: tổng tín chỉ đăng ký thực tế của SV theo đúng năm + kỳ
    # - achieved_credits: tổng tín chỉ các môn đã có điểm và đạt theo đúng năm + kỳ
    registered_credits_by_term = defaultdict(int)
    if admin_student:
        registration_items_qs = (
            SubjectRegistrationItem.objects.filter(
                registration__student=admin_student,
                registration__status=SubjectRegistration.STATUS_CONFIRMED,
                status=SubjectRegistrationItem.STATUS_ACTIVE,
            )
            .select_related("registration", "section", "section__subject")
            .exclude(section__class_code__startswith="CTDT")
        )
        if selected_year:
            registration_items_qs = registration_items_qs.filter(registration__academic_year=selected_year)
        if semester_filter_explicit and selected_semester > 0:
            registration_items_qs = registration_items_qs.filter(registration__semester=selected_semester)

        for item in registration_items_qs:
            year = _normalize_academic_year(getattr(item.registration, "academic_year", ""))
            sem = int(getattr(item.registration, "semester", 0) or 0)
            if not year or sem <= 0:
                continue
            section_obj = getattr(item, "section", None)
            subject_obj = getattr(section_obj, "subject", None)
            credits = int(getattr(subject_obj, "credits", 0) or 0)
            registered_credits_by_term[(year, sem)] += max(credits, 0)

    term_keys = set(by_term_records.keys()) | set(registered_credits_by_term.keys())
    if selected_year and semester_filter_explicit and selected_semester > 0:
        term_keys.add((selected_year, selected_semester))

    chart_items = []
    for year, sem in sorted(term_keys, key=lambda value: _term_sort_key(value[0], value[1])):
        term_records = by_term_records.get((year, sem), [])
        weight = Decimal("0")
        credit_count = 0
        achieved_credits = 0
        for record in term_records:
            credits = int(record.section.subject.credits or 0)
            total_10 = _record_total_10(record)
            if total_10 is None:
                continue
            grade_4, _ = _grade_4_and_letter(total_10)
            weight += Decimal(str(grade_4 or 0)) * Decimal(str(credits))
            credit_count += credits
            if total_10 >= 4:
                achieved_credits += credits
        gpa_term = round(float(weight / Decimal(str(credit_count))), 2) if credit_count else 0
        target_credits = int(registered_credits_by_term.get((year, sem), 0) or 0)
        chart_items.append(
            {
                "label": f"HK{sem}/{str(year)[2:4]}",
                "achieved_credits": achieved_credits,
                "target_credits": target_credits,
                "remaining_credits": max(target_credits - achieved_credits, 0),
                "achieved_percent": min(round((achieved_credits / target_credits) * 100), 100) if target_credits else 0,
                "remaining_percent": max(100 - min(round((achieved_credits / target_credits) * 100), 100), 0)
                if target_credits
                else 0,
                "gpa": gpa_term,
                "has_gpa_data": credit_count > 0,
                "year": year,
                "semester": sem,
            }
        )

    term_gpa_map = {}
    term_keys_sorted = []
    if all_records:
        records_by_term = defaultdict(list)
        for record in all_records:
            year = _normalize_academic_year(record.section.academic_year)
            sem = int(record.section.semester or 0)
            if not year or sem <= 0:
                continue
            records_by_term[(year, sem)].append(record)

        term_keys_sorted = sorted(records_by_term.keys(), key=lambda value: _term_sort_key(value[0], value[1]))
        for term_key in term_keys_sorted:
            term_records = records_by_term[term_key]
            weighted_sum = Decimal("0")
            term_credits = 0
            for record in term_records:
                credits = int(record.section.subject.credits or 0)
                total_10 = _record_total_10(record)
                if total_10 is None:
                    continue
                grade_4, _ = _grade_4_and_letter(total_10)
                weighted_sum += Decimal(str(grade_4 or 0)) * Decimal(str(credits))
                term_credits += credits
            term_gpa_map[term_key] = round(float(weighted_sum / Decimal(str(term_credits))), 2) if term_credits > 0 else 0.0

    current_term_key = None
    if term_keys_sorted:
        if selected_year and selected_semester > 0 and (selected_year, selected_semester) in term_gpa_map:
            current_term_key = (selected_year, selected_semester)
        elif selected_year:
            year_terms = [key for key in term_keys_sorted if key[0] == selected_year]
            if year_terms:
                current_term_key = year_terms[-1]
        if current_term_key is None:
            current_term_key = term_keys_sorted[-1]

    semester_gpa_delta = 0.0
    if current_term_key and current_term_key in term_gpa_map:
        try:
            current_index = term_keys_sorted.index(current_term_key)
        except ValueError:
            current_index = -1
        if current_index > 0:
            previous_term_key = term_keys_sorted[current_index - 1]
            semester_gpa_delta = round(
                float(term_gpa_map.get(current_term_key) or 0) - float(term_gpa_map.get(previous_term_key) or 0),
                2,
            )

    cumulative_gpa_delta = 0.0
    if total_credits_all > 0 and current_term_key is not None:
        current_sort_key = _term_sort_key(current_term_key[0], current_term_key[1])
        latest_prev_record_by_subject = {}
        for record in all_records:
            year = _normalize_academic_year(record.section.academic_year)
            sem = int(record.section.semester or 0)
            if not year or sem <= 0:
                continue
            if _term_sort_key(year, sem) >= current_sort_key:
                continue
            subject_id = int(record.section.subject_id or 0)
            if subject_id <= 0 or subject_id in latest_prev_record_by_subject:
                continue
            latest_prev_record_by_subject[subject_id] = record

        prev_weighted_total = Decimal("0")
        prev_total_credits = 0
        for record in latest_prev_record_by_subject.values():
            credits = int(record.section.subject.credits or 0)
            total_10 = _record_total_10(record)
            if total_10 is None:
                continue
            grade_4, _ = _grade_4_and_letter(total_10)
            prev_weighted_total += Decimal(str(grade_4 or 0)) * Decimal(str(credits))
            prev_total_credits += credits

        prev_cumulative_gpa = (
            round(float(prev_weighted_total / Decimal(str(prev_total_credits))), 2) if prev_total_credits > 0 else 0.0
        )
        cumulative_gpa_delta = round(float(cumulative_gpa) - float(prev_cumulative_gpa), 2)

    warning_info = warning_summary(
        cumulative_gpa=cumulative_gpa,
        thresholds=warning_thresholds,
        failed_courses=failed_courses,
        failed_credits=failed_credits,
    )
    warning_level = int(warning_info.get("warning_level") or 0)
    warning_title = str(warning_info.get("warning_title") or "Không có cảnh báo")
    warning_message = str(warning_info.get("warning_message") or "Bạn hiện không có cảnh báo học vụ.")

    knowledge_blocks = _build_knowledge_blocks(passed_subject_ids)

    remaining_credits = max(required_credits - earned_credits, 0)
    rank_label = _academic_rank_from_gpa(cumulative_gpa) if total_credits_all > 0 else "__"

    return {
        "profile": {
            "full_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
        },
        "filters": {
            "years": years,
            "semesters": semesters,
            "selected": {"academic_year": selected_year, "semester": selected_semester},
        },
        "summary": {
            "cumulative_gpa": cumulative_gpa,
            "cumulative_gpa_delta": cumulative_gpa_delta,
            "semester_gpa": semester_gpa,
            "semester_gpa_delta": semester_gpa_delta,
            "earned_credits": earned_credits,
            "required_credits": required_credits,
            "has_evaluable_data": total_credits_all > 0,
            "progress_percent": progress_percent,
            "rank_label": rank_label,
            "failed_courses": failed_courses,
            "failed_credits": failed_credits,
            "warning_level": warning_level,
            "warning_title": warning_title,
            "warning_message": warning_message,
            "registered_credits": registered_credits,
        },
        "credit_chart": chart_items,
        "knowledge_blocks": knowledge_blocks,
        "knowledge_summary": {
            "remaining_credits": remaining_credits,
        },
        "rows": rows,
        "term_summary": {
            "registered_credits": registered_credits,
            "earned_credits": earned_credits_term,
            "failed_courses": failed_courses_term,
            "failed_credits": failed_credits_term,
            "semester_gpa": semester_gpa,
        },
    }


def _build_academic_warning_payload(request):
    class _AcademicWarningRequestProxy:
        def __init__(self, original_request, query_dict):
            self.user = original_request.user
            self.GET = query_dict

    chart_payload = _build_academic_results_payload(request, prefer_non_future_default=True)

    global_query = request.GET.copy()
    global_query.pop("academic_year", None)
    global_query.pop("semester", None)
    global_request = _AcademicWarningRequestProxy(request, global_query)
    global_payload = _build_academic_results_payload(global_request, prefer_non_future_default=True)

    summary = dict(global_payload.get("summary") or {})
    term_summary = global_payload.get("term_summary") or {}
    has_evaluable_data = bool(summary.get("has_evaluable_data"))
    cumulative_gpa = float(summary.get("cumulative_gpa") or 0)
    failed_courses = int(summary.get("failed_courses") or 0)
    failed_credits = int(summary.get("failed_credits") or 0)

    normalized_warning = normalize_warning_summary(
        cumulative_gpa=cumulative_gpa,
        thresholds=_warning_thresholds_from_setting(),
        failed_courses=failed_courses,
        failed_credits=failed_credits,
        has_enough_data=has_evaluable_data,
    )
    level = int(normalized_warning.get("warning_level") or 0)
    summary["warning_level"] = level
    summary["warning_label"] = str(normalized_warning.get("warning_label") or "An toàn / Bình thường")
    summary["warning_title"] = str(normalized_warning.get("warning_title") or "An toàn / Bình thường")
    summary["warning_message"] = str(normalized_warning.get("warning_message") or "Bạn hiện không có cảnh báo học vụ.")
    summary["warning_reasons"] = list(normalized_warning.get("warning_reasons") or [])
    summary["warning_basis"] = dict(normalized_warning.get("warning_basis") or {})
    summary["has_enough_data"] = bool(normalized_warning.get("has_enough_data"))

    severity = "An toàn / Bình thường"
    severity_class = "text-emerald-600"
    if not summary["has_enough_data"]:
        severity = "Trung tính"
        severity_class = "text-slate-600"
    elif level >= 3:
        severity = "Nguy hiểm học vụ"
        severity_class = "text-red-600"
    elif level == 2:
        severity = "Nguy cơ học vụ"
        severity_class = "text-red-500"
    elif level == 1:
        severity = "Cần theo dõi"
        severity_class = "text-amber-500"

    reasons = []
    for reason_item in list(normalized_warning.get("warning_reasons") or []):
        reasons.append(
            {
                "title": str(reason_item.get("title") or "Nguyên nhân cảnh báo"),
                "description": str(reason_item.get("description") or ""),
                "severity": "Cần theo dõi" if level == 1 else ("Nguy cơ" if level == 2 else "Nguy hiểm"),
            }
        )

    # Danh sách môn cần chú ý:
    # Chỉ lấy từ ScoreRecord đã có điểm công bố/chính thức và đang không đạt.
    attention_subjects = []
    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    if admin_student:
        official_records_qs = (
            ScoreRecord.objects.filter(student=admin_student)
            .exclude(section__subject__subject_code__iexact="INF0283")
            .select_related("section", "section__subject")
        )
        official_records_qs = _exclude_auto_generated_score_records(official_records_qs)
        official_records_qs = _filter_score_records_by_confirmed_registration(official_records_qs)
        official_records = list(official_records_qs.order_by("-published_at", "-updated_at", "-id"))

        section_grading_type_map = _build_section_grading_type_map(
            [int(getattr(record, "section_id", 0) or 0) for record in official_records]
        )

        latest_official_by_subject = {}
        for record in official_records:
            subject = getattr(getattr(record, "section", None), "subject", None)
            subject_id = int(getattr(subject, "id", 0) or 0)
            if subject_id <= 0 or subject_id in latest_official_by_subject:
                continue

            grading_type = section_grading_type_map.get(int(getattr(record, "section_id", 0) or 0), "30_70")
            published_total = _score_total_by_grading_type(
                getattr(record, "published_process_score", None),
                getattr(record, "published_final_exam_score", None),
                grading_type,
            )
            # Chỉ nhận bản ghi đã có điểm công bố/xác nhận chính thức.
            is_official = (
                published_total is not None
                and (
                    getattr(record, "published_at", None) is not None
                    or getattr(record, "published_process_score", None) is not None
                    or getattr(record, "published_final_exam_score", None) is not None
                )
            )
            if not is_official:
                continue

            latest_official_by_subject[subject_id] = {
                "subject_code": str(getattr(subject, "subject_code", "") or "").strip(),
                "subject_name": str(getattr(subject, "subject_name", "") or "").strip(),
                "latest_score": f"{float(published_total):.1f}",
                "is_failed": float(published_total) < 4.0,
            }

        for item in latest_official_by_subject.values():
            if not item.get("is_failed"):
                continue
            attention_subjects.append(
                {
                    "subject_code": item.get("subject_code") or "--",
                    "subject_name": item.get("subject_name") or "--",
                    "latest_score": item.get("latest_score") or "--",
                    "status_label": "Không đạt",
                }
            )

        attention_subjects.sort(key=lambda item: str(item.get("subject_code") or ""))

    plan_min_credits = int(MIN_REGISTRATION_CREDITS or 10)
    plan_max_credits = 19
    if level >= 2:
        suggested_max_credits = 12
    elif level == 1:
        suggested_max_credits = 15
    else:
        suggested_max_credits = plan_max_credits

    step1_title = "Ưu tiên học lại các môn chưa đạt"
    step1_desc = (
        "Lập danh sách môn học lại theo mức độ ảnh hưởng tiên quyết và ưu tiên xử lý sớm."
        if failed_courses > 0
        else "Duy trì tiến độ học tập hiện tại và theo dõi các môn có điểm thấp để cải thiện."
    )
    step2_title = "Cân bằng tín chỉ học kỳ tới"
    step2_desc = "Phân bổ số tín chỉ phù hợp để vừa học mới vừa cải thiện các môn còn tồn đọng."
    step2_badge = "Ưu tiên chất lượng"

    step3_title = "Kế hoạch tín chỉ học kỳ tới"
    suggested_max_credits = max(plan_min_credits, min(int(suggested_max_credits or plan_max_credits), plan_max_credits))
    step3_desc = "Khuyến nghị đăng ký từ 10 đến tối đa 19 tín chỉ để đảm bảo chất lượng học tập."

    recovery_plan = {
        "step1": {
            "title": step1_title,
            "description": step1_desc,
            "show_advisor_button": level > 0,
        },
        "step2": {
            "title": step2_title,
            "description": step2_desc,
            "badge": step2_badge,
        },
        "step3": {
            "title": step3_title,
            "description": step3_desc,
            "suggested_max_credits": suggested_max_credits,
        },
    }

    return {
        "profile": chart_payload.get("profile") or {},
        "filters": chart_payload.get("filters") or {},
        "summary": summary,
        "term_summary": term_summary,
        "severity": {"label": severity, "class_name": severity_class},
        "reasons": reasons,
        "trend": chart_payload.get("credit_chart") or [],
        "recovery_plan": recovery_plan,
        "attention_subjects": attention_subjects[:12],
    }


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def academic_results_dashboard_api(request):
    payload = _build_academic_results_payload(request)
    warning_payload = _build_academic_warning_payload(request)
    payload["warning_summary"] = warning_payload.get("summary") or {}
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def academic_results_review_request_api(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse(
            {"error": "Dữ liệu gửi lên không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    if not admin_student:
        return JsonResponse(
            {"error": "Không tìm thấy thông tin sinh viên."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )

    try:
        score_record_id = int(payload.get("score_record_id", 0))
    except (TypeError, ValueError):
        score_record_id = 0
    reason = str(payload.get("reason", "") or "").strip()

    if score_record_id <= 0:
        return JsonResponse(
            {"error": "Thiếu bản ghi điểm cần phúc khảo."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )
    if not reason:
        return JsonResponse(
            {"error": "Vui lòng nhập lý do phúc khảo."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    record = (
        ScoreRecord.objects.select_related("student", "section", "section__subject")
        .filter(id=score_record_id, student=admin_student)
        .first()
    )
    if not record:
        return JsonResponse(
            {"error": "Không tìm thấy bản ghi điểm của bạn."},
            status=404,
            json_dumps_params={"ensure_ascii": False},
        )

    total_score = _score_total(record.process_score, record.final_exam_score)
    if total_score is None:
        return JsonResponse(
            {"error": "Môn học chưa có điểm tổng kết để gửi phúc khảo."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    review_deadline = record.updated_at + timedelta(days=7) if record.updated_at else None
    if review_deadline and timezone.now() > review_deadline:
        return JsonResponse(
            {"error": "Đã hết thời hạn gửi phúc khảo cho môn này."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    subject_id = int(getattr(record.section, "subject_id", 0) or 0)
    if subject_id <= 0:
        return JsonResponse(
            {"error": "Môn học không hợp lệ."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    pending_exists = GradeReviewRequest.objects.filter(
        student=admin_student,
        subject_id=subject_id,
        status=GradeReviewRequest.STATUS_PENDING,
    ).exists()
    if pending_exists:
        return JsonResponse(
            {"error": "Bạn đã có yêu cầu phúc khảo đang chờ xử lý cho môn này."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    GradeReviewRequest.objects.create(
        student=admin_student,
        subject_id=subject_id,
        score_record=record,
        reason=reason,
        status=GradeReviewRequest.STATUS_PENDING,
    )
    return JsonResponse(
        {"message": "Đã gửi yêu cầu phúc khảo thành công."},
        json_dumps_params={"ensure_ascii": False},
    )


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def academic_warning_dashboard_api(request):
    payload = _build_academic_warning_payload(request)
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


# =========================================================
@login_required(login_url="webs:signin")
def academic_results(request):
    payload = _build_academic_results_payload(request)
    warning_payload = _build_academic_warning_payload(request)
    warning_summary = warning_payload.get("summary") or {}
    return render(
        request,
        "student/academic-results/academic-results.html",
        {
            "student_name": payload["profile"]["full_name"],
            "student_code": payload["profile"]["student_code"],
            "academic_results_initial_payload": payload,
            "academic_results_warning_summary": warning_summary,
        },
    )


# =========================================================
@login_required(login_url="webs:signin")
def academic_warning(request):
    payload = _build_academic_warning_payload(request)
    return render(
        request,
        "student/academic-results/academic-warning.html",
        {
            "student_name": payload["profile"]["full_name"],
            "student_code": payload["profile"]["student_code"],
            "academic_warning_initial_payload": payload,
        },
    )


# =========================================================
def _resolve_student_program(profile):
    major_text = str(profile.get("major") or "").strip()
    class_name = str(profile.get("class_name") or "").strip()
    student_code = str(profile.get("student_code") or "").strip()
    academic_year = _normalize_academic_year(profile.get("academic_year", ""))
    cohort_hints = _extract_cohort_hints(student_code, class_name)

    def _pick_by_cohort(programs):
        for hint in cohort_hints:
            hint_text = str(hint or "").strip().lower()
            if not hint_text:
                continue
            matched = next(
                (
                    program
                    for program in programs
                    if str(getattr(program, "cohort", "") or "").strip().lower() == hint_text
                ),
                None,
            )
            if matched is not None:
                return matched
        return None

    # Ưu tiên CTĐT theo chuyên ngành của hồ sơ sinh viên.
    if major_text:
        major_key = _normalize_train_program_major_key(major_text)
        major_q = Q()
        if major_key:
            for alias in _train_program_major_aliases_for_key(major_key):
                alias_text = str(alias or "").strip()
                if alias_text:
                    major_q |= Q(major__iexact=alias_text)
        else:
            major_q = Q(major__iexact=major_text)

        major_qs = TrainingProgram.objects.filter(is_published=True)
        if major_q:
            major_qs = major_qs.filter(major_q)
        else:
            major_qs = major_qs.filter(major__iexact=major_text)
        if academic_year:
            major_qs = major_qs.filter(academic_year=academic_year)
        major_programs = list(major_qs.order_by("-updated_at", "-id"))
        if major_programs:
            matched_by_cohort = _pick_by_cohort(major_programs)
            return matched_by_cohort or major_programs[0]

    # Fallback tổng quát: nếu major hồ sơ lệch/chưa đồng bộ, lấy theo lớp/khoá + năm học.
    if cohort_hints:
        cohort_q = Q()
        for hint in cohort_hints:
            hint_text = str(hint or "").strip()
            if hint_text:
                cohort_q |= Q(cohort__iexact=hint_text)
        if cohort_q:
            cohort_qs = TrainingProgram.objects.filter(is_published=True).filter(cohort_q)
            if academic_year:
                cohort_qs = cohort_qs.filter(academic_year=academic_year)
            cohort_programs = list(cohort_qs.order_by("-updated_at", "-id"))
            if cohort_programs:
                return cohort_programs[0]

    return None


def _resolve_student_published_major(student):
    published_context = _resolve_student_published_major_context(student)
    return str(published_context.get("major") or "").strip()


def _resolve_student_published_major_context(student):
    if not student:
        return {}

    student_class_name = str(getattr(student, "class_name", "") or "").strip().upper()
    student_code = str(getattr(student, "student_code", "") or "").strip()
    active_period, active_year, active_semester = _resolve_active_major_selection_period(student_class_name)
    active_status = str(getattr(active_period, "status", "") or "").strip().lower() if active_period else ""

    # Nếu lớp hiện tại đã có đợt xét nhưng chưa công bố, tuyệt đối không suy diễn
    # từ bất kỳ đợt published toàn cục/lớp khác.
    if active_period and active_status != MajorSelectionPeriod.STATUS_PUBLISHED:
        return {}

    class_name_q = _build_class_name_q(
        class_name=student_class_name,
        student_code=student_code,
        field_name="period__class_name",
    )
    snapshot_qs = (
        MajorSelectionPublishedMajorSnapshot.objects.select_related("period")
        .filter(
            student=student,
            period__status=MajorSelectionPeriod.STATUS_PUBLISHED,
        )
        .exclude(published_major__exact="")
    )
    ordered_snapshot_qs = snapshot_qs.order_by(
        "-period__academic_year",
        "-period__semester",
        "-period__updated_at",
        "-updated_at",
        "-id",
    )

    latest_snapshot = None
    scoped_snapshot_qs = ordered_snapshot_qs
    if class_name_q:
        scoped_snapshot_qs = scoped_snapshot_qs.filter(class_name_q)
    if active_period:
        normalized_active_year = _normalize_academic_year(active_year or getattr(active_period, "academic_year", ""))
        try:
            normalized_active_semester = int(active_semester or getattr(active_period, "semester", 0) or 0)
        except (TypeError, ValueError):
            normalized_active_semester = 0
        if normalized_active_year:
            scoped_snapshot_qs = scoped_snapshot_qs.filter(period__academic_year=normalized_active_year)
        if normalized_active_semester > 0:
            scoped_snapshot_qs = scoped_snapshot_qs.filter(period__semester=normalized_active_semester)
    latest_snapshot = scoped_snapshot_qs.first()
    if not latest_snapshot and not active_period:
        # Legacy: period class_name có thể để trống; vẫn chấp nhận snapshot published của chính sinh viên.
        latest_snapshot = ordered_snapshot_qs.first()

    if latest_snapshot:
        period = getattr(latest_snapshot, "period", None)
        period_year = _normalize_academic_year(getattr(period, "academic_year", "")) if period else ""
        try:
            period_semester = int(getattr(period, "semester", 0) or 0) if period else 0
        except (TypeError, ValueError):
            period_semester = 0
        return {
            "major": str(getattr(latest_snapshot, "published_major", "") or "").strip(),
            "academic_year": period_year,
            "semester": period_semester,
            "published_at_dt": getattr(latest_snapshot, "updated_at", None),
        }

    # Fallback cho dữ liệu cũ chưa có snapshot: dùng khi period đã công bố
    # và sinh viên đã có ngành hiện tại trên hồ sơ.
    # Không bắt buộc phải có bản ghi duyệt nguyện vọng vì một số đợt công bố
    # có thể cập nhật ngành trực tiếp vào hồ sơ sinh viên.
    published_period_qs = MajorSelectionPeriod.objects.filter(status=MajorSelectionPeriod.STATUS_PUBLISHED)
    scoped_period_q = _build_class_name_q(
        class_name=student_class_name,
        student_code=student_code,
        field_name="class_name",
    )
    if scoped_period_q:
        published_period_qs = published_period_qs.filter(scoped_period_q)
    elif student_class_name:
        # Có class_name nhưng không build được scope query => không được fallback toàn cục.
        return {}

    if active_period:
        normalized_active_year = _normalize_academic_year(active_year or getattr(active_period, "academic_year", ""))
        try:
            normalized_active_semester = int(active_semester or getattr(active_period, "semester", 0) or 0)
        except (TypeError, ValueError):
            normalized_active_semester = 0
        if normalized_active_year:
            published_period_qs = published_period_qs.filter(academic_year=normalized_active_year)
        if normalized_active_semester > 0:
            published_period_qs = published_period_qs.filter(semester=normalized_active_semester)

    published_period = published_period_qs.order_by("-updated_at", "-id").first()
    if not published_period:
        return {}

    published_major = str(getattr(student, "major", "") or "").strip()
    if not published_major:
        return {}
    published_year = _normalize_academic_year(getattr(published_period, "academic_year", ""))
    try:
        published_semester = int(getattr(published_period, "semester", 0) or 0)
    except (TypeError, ValueError):
        published_semester = 0
    return {
        "major": published_major,
        "academic_year": published_year,
        "semester": published_semester,
        "published_at_dt": getattr(published_period, "updated_at", None),
    }


def _resolve_student_latest_published_snapshot_context(student):
    if not student:
        return {}
    student_class_name = str(getattr(student, "class_name", "") or "").strip().upper()
    student_code = str(getattr(student, "student_code", "") or "").strip()
    snapshot_qs = (
        MajorSelectionPublishedMajorSnapshot.objects.select_related("period")
        .filter(
            student=student,
            period__status=MajorSelectionPeriod.STATUS_PUBLISHED,
        )
    )
    ordered_qs = snapshot_qs.exclude(published_major__exact="").order_by(
        "-period__academic_year", "-period__semester", "-updated_at", "-id"
    )
    latest_snapshot = None
    class_name_q = _build_class_name_q(
        class_name=student_class_name,
        student_code=student_code,
        field_name="period__class_name",
    )
    if class_name_q:
        latest_snapshot = ordered_qs.filter(class_name_q).first()
    if not latest_snapshot:
        latest_snapshot = ordered_qs.first()
    if not latest_snapshot:
        return {}
    period = getattr(latest_snapshot, "period", None)
    period_year = _normalize_academic_year(getattr(period, "academic_year", "")) if period else ""
    try:
        period_semester = int(getattr(period, "semester", 0) or 0) if period else 0
    except (TypeError, ValueError):
        period_semester = 0
    return {
        "major": str(getattr(latest_snapshot, "published_major", "") or "").strip(),
        "academic_year": period_year,
        "semester": period_semester,
        "published_at_dt": getattr(latest_snapshot, "updated_at", None),
    }


def _exclude_auto_generated_sections(queryset):
    return queryset.exclude(class_code__startswith="CTDT")


def _exclude_auto_generated_score_records(queryset):
    return queryset.exclude(section__class_code__startswith="CTDT")


def _filter_score_records_by_confirmed_registration(queryset):
    registration_exists_qs = SubjectRegistrationItem.objects.filter(
        section_id=OuterRef("section_id"),
        registration__student_id=OuterRef("student_id"),
        status=SubjectRegistrationItem.STATUS_ACTIVE,
        registration__status=SubjectRegistration.STATUS_CONFIRMED,
        registration__academic_year=OuterRef("section__academic_year"),
        registration__semester=OuterRef("section__semester"),
    )
    return queryset.annotate(_has_confirmed_registration=Exists(registration_exists_qs)).filter(
        _has_confirmed_registration=True
    )


def _resolve_latest_open_term(major_text=""):
    sections_qs = OpenCourseSection.objects.select_related("subject").filter(status=OpenCourseSection.STATUS_OPEN)
    sections_qs = _exclude_auto_generated_sections(sections_qs)
    if major_text:
        sections_qs = sections_qs.filter(subject__major__iexact=major_text)
    latest_term = (
        sections_qs.exclude(academic_year="")
        .exclude(semester__lte=0)
        .order_by("-academic_year", "-semester")
        .values("academic_year", "semester")
        .first()
    )
    if latest_term:
        return str(latest_term["academic_year"]), int(latest_term["semester"])
    return "", 0


def _auto_current_academic_year(reference_date=None):
    today = reference_date or timezone.localdate()
    current_year = int(today.year)
    start_year = current_year if int(today.month) >= 8 else (current_year - 1)
    return f"{start_year}-{start_year + 1}"


def _resolve_effective_current_academic_year(setting=None):
    configured = _normalize_academic_year(getattr(setting, "current_academic_year", "") if setting else "")
    if configured:
        match = re.fullmatch(r"(\d{4})-(\d{4})", configured)
        if match and (int(match.group(2)) == int(match.group(1)) + 1):
            return configured
    return _auto_current_academic_year()


def _resolve_current_registration_term():
    setting = GeneralSetting.objects.order_by("-updated_at", "-id").first()
    latest_open_year, latest_open_semester = _resolve_latest_open_term()
    latest_open_year = _normalize_academic_year(latest_open_year)
    try:
        latest_open_semester = int(latest_open_semester or 0)
    except (TypeError, ValueError):
        latest_open_semester = 0
    if latest_open_year and latest_open_semester in {1, 2, 3}:
        return latest_open_year, latest_open_semester

    academic_year = _resolve_effective_current_academic_year(setting)
    try:
        semester = int(getattr(setting, "default_semester", 1) or 1)
    except (TypeError, ValueError):
        semester = 1

    if semester not in {1, 2, 3}:
        semester = 1
    return academic_year, semester


def _next_term(academic_year, semester):
    normalized_year = _normalize_academic_year(academic_year)
    try:
        semester_value = int(semester or 0)
    except (TypeError, ValueError):
        semester_value = 0
    if not normalized_year or semester_value <= 0:
        return "", 0

    match = re.match(r"^(\d{4})-(\d{4})$", normalized_year)
    if semester_value == 1:
        return normalized_year, 2
    if semester_value == 2 and match:
        next_start = int(match.group(1)) + 1
        return f"{next_start}-{next_start + 1}", 1
    if semester_value == 2:
        return normalized_year, 1
    return normalized_year, 1


def _is_term_scores_finalized_for_student(student, academic_year, semester):
    """
    Xem như đã chốt điểm học kỳ khi:
    - Có đăng ký chính thức (confirmed + active) trong học kỳ đó.
    - Tất cả lớp đã đăng ký đều có đủ điểm quá trình và điểm thi.
    """
    if not student:
        return False

    year_text = _normalize_academic_year(academic_year)
    try:
        semester_value = int(semester or 0)
    except (TypeError, ValueError):
        semester_value = 0
    if not year_text or semester_value <= 0:
        return False

    confirmed_items_qs = SubjectRegistrationItem.objects.filter(
        registration__student=student,
        registration__academic_year=year_text,
        registration__semester=semester_value,
        registration__status=SubjectRegistration.STATUS_CONFIRMED,
        status=SubjectRegistrationItem.STATUS_ACTIVE,
    )
    section_ids = list(confirmed_items_qs.values_list("section_id", flat=True).distinct())
    if not section_ids:
        return False

    records = list(
        ScoreRecord.objects.filter(
            student=student,
            section_id__in=section_ids,
        ).only(
            "section_id",
            "process_score",
            "final_exam_score",
            "published_process_score",
            "published_final_exam_score",
        )
    )
    section_grading_type_map = _build_section_grading_type_map(section_ids)
    scored_section_ids = set()
    for record in records:
        total_score = _score_total_for_record(record, section_grading_type_map)
        if total_score is not None:
            scored_section_ids.add(int(record.section_id or 0))
    return set(int(item) for item in section_ids if int(item or 0) > 0).issubset(scored_section_ids)


def _failed_subject_ids_for_term(student, academic_year, semester, subject_ids=None):
    if not student:
        return set()
    year_text = _normalize_academic_year(academic_year)
    try:
        semester_value = int(semester or 0)
    except (TypeError, ValueError):
        semester_value = 0
    if not year_text or semester_value <= 0:
        return set()

    records_qs = ScoreRecord.objects.select_related("section", "section__subject").filter(
        student=student,
        section__academic_year=year_text,
        section__semester=semester_value,
    )
    normalized_subject_ids = {
        int(subject_id)
        for subject_id in (subject_ids or [])
        if int(subject_id or 0) > 0
    }
    if normalized_subject_ids:
        records_qs = records_qs.filter(section__subject_id__in=normalized_subject_ids)

    failed_subject_ids = set()
    for record in records_qs:
        total_score = _score_total(record.process_score, record.final_exam_score)
        if total_score is None:
            continue
        if float(total_score) < 4:
            failed_subject_ids.add(int(record.section.subject_id))
    return failed_subject_ids


def _is_registration_opened_by_admin(program, academic_year, semester, profile=None):
    """
    Chỉ cho phép thao tác thêm giỏ khi có cấu hình mở đăng ký thật từ admin.
    """
    year_text = _normalize_academic_year(academic_year)
    try:
        semester_value = int(semester or 0)
    except (TypeError, ValueError):
        semester_value = 0
    if not year_text or semester_value <= 0:
        return False

    context = _resolve_registration_limit_context(
        program,
        year_text,
        semester_value,
        profile=profile,
    ) or {}
    matched_cohort = str(context.get("matched_cohort") or "").strip()
    limits_qs = OpenCourseRegistrationLimit.objects.filter(
        academic_year=year_text,
        semester=semester_value,
    )

    record = None
    if matched_cohort:
        record = limits_qs.filter(cohort__iexact=matched_cohort).order_by("-updated_at", "-id").first()
    if record is None and limits_qs.count() == 1:
        record = limits_qs.first()
    if record is None:
        return False

    status_value = str(record.registration_status or "").strip().lower()
    return status_value == OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN


def _registration_transaction_code():
    now = timezone.localtime()
    return f"REG-{now:%Y%m%d}-{now:%H%M%S%f}"[-40:]


def _registration_deadline_context():
    setting = GeneralSetting.objects.order_by("-updated_at", "-id").first()
    if not setting or not setting.registration_deadline:
        return {
            "deadline_dt": None,
            "is_closed": False,
            "text": "",
            "days": 0,
            "hours": 0,
            "minutes": 0,
        }

    deadline_end = datetime.combine(setting.registration_deadline, datetime.max.time())
    deadline_dt = timezone.make_aware(deadline_end, timezone.get_current_timezone())
    now = timezone.localtime()
    delta = deadline_dt - now
    total_minutes = max(int(delta.total_seconds() // 60), 0)

    return {
        "deadline_dt": deadline_dt,
        "is_closed": delta.total_seconds() < 0,
        "text": deadline_dt.strftime("%H:%M ngày %d/%m/%Y"),
        "days": total_minutes // (24 * 60),
        "hours": (total_minutes % (24 * 60)) // 60,
        "minutes": total_minutes % 60,
    }


def _pending_registration_for_term(student, academic_year, semester):
    if not student or not academic_year or semester <= 0:
        return None
    return (
        SubjectRegistration.objects.filter(
            student=student,
            academic_year=academic_year,
            semester=semester,
            status=SubjectRegistration.STATUS_PENDING,
        )
        .order_by("-id")
        .first()
    )


def _resolve_current_tuition_per_credit():
    setting = GeneralSetting.objects.order_by("-updated_at", "-id").first()
    try:
        tuition_per_credit = int(getattr(setting, "tuition_per_credit", 0) or 0)
    except (TypeError, ValueError):
        tuition_per_credit = 0
    return tuition_per_credit if tuition_per_credit > 0 else 650000


def _sync_pending_registration_tuition(pending_registration):
    if not pending_registration:
        return None
    current_tuition_per_credit = _resolve_current_tuition_per_credit()
    if int(pending_registration.tuition_per_credit or 0) != current_tuition_per_credit:
        pending_registration.tuition_per_credit = current_tuition_per_credit
        pending_registration.save(update_fields=["tuition_per_credit", "updated_at"])
    return pending_registration


def _resolve_registration_limit_context(program, academic_year, semester, profile=None):
    def _normalize_registration_status(value):
        status_value = str(value or "").strip().lower()
        if status_value not in {
            OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN,
            OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED,
        }:
            status_value = OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN
        return status_value

    cohort_candidates = []
    program_cohort = str(getattr(program, "cohort", "") or "").strip()
    if program_cohort:
        cohort_candidates.append(program_cohort.upper())

    profile_data = profile or {}
    profile_student_code = str(profile_data.get("student_code") or "").strip()
    profile_class_name = str(profile_data.get("class_name") or "").strip()
    if isinstance(program, TrainingProgram):
        # Không dùng thêm d? li?u t? program ? dây ngoài cohort d? tránh nh?m khóa.
        pass

    class_text_upper = profile_class_name.upper()
    class_regex_match = re.search(r"\b\d{2}TH\d{2}\b", class_text_upper)
    if class_regex_match:
        cohort_candidates.append(class_regex_match.group(0))
    if class_text_upper:
        cohort_candidates.append(class_text_upper)

    for hint in _extract_cohort_hints(profile_student_code, profile_class_name):
        if hint:
            cohort_candidates.append(str(hint).strip().upper())

    deduped_candidates = []
    seen = set()
    for raw in cohort_candidates:
        key = str(raw or "").strip().upper()
        if not key or key in seen:
            continue
        seen.add(key)
        deduped_candidates.append(key)

    if not str(academic_year or "").strip():
        return {
            "min_credits": MIN_REGISTRATION_CREDITS,
            "max_credits": DEFAULT_MAX_REGISTRATION_CREDITS,
            "matched_cohort": "",
            "scope_text": "Chưa xác định niên khóa áp dụng.",
            "registration_status": OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN,
            "registration_closed": False,
        }
    if int(semester or 0) <= 0:
        return {
            "min_credits": MIN_REGISTRATION_CREDITS,
            "max_credits": DEFAULT_MAX_REGISTRATION_CREDITS,
            "matched_cohort": "",
            "scope_text": f"{academic_year} • Chưa xác định học kỳ áp dụng.",
            "registration_status": OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN,
            "registration_closed": False,
        }

    limit_qs = OpenCourseRegistrationLimit.objects.filter(
        academic_year=str(academic_year).strip(),
        semester=int(semester),
    )
    for cohort in deduped_candidates:
        limit = (
            limit_qs.filter(cohort__iexact=cohort)
            .order_by("-updated_at", "-id")
            .first()
        )
        if limit:
            matched_cohort = str(limit.cohort or cohort).strip().upper()
            status_value = _normalize_registration_status(
                getattr(limit, "registration_status", OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN)
            )
            return {
                "min_credits": max(min(int(getattr(limit, "min_credits", MIN_REGISTRATION_CREDITS) or MIN_REGISTRATION_CREDITS), int(limit.max_credits or DEFAULT_MAX_REGISTRATION_CREDITS)), 0),
                "max_credits": max(int(limit.max_credits or DEFAULT_MAX_REGISTRATION_CREDITS), 1),
                "matched_cohort": matched_cohort,
                "scope_text": f"Áp dụng theo: {academic_year} • HK{int(semester)} • {matched_cohort}",
                "registration_status": status_value,
                "registration_closed": status_value == OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED,
            }
    if limit_qs.count() == 1:
        limit = limit_qs.first()
        # Chỉ dùng fallback "cấu hình duy nhất" khi cấu hình không khóa theo cohort.
        # Nếu bản ghi duy nhất thuộc cohort khác, không được áp cho sinh viên hiện tại.
        if limit and not str(getattr(limit, "cohort", "") or "").strip():
            matched_cohort = str(limit.cohort or "").strip().upper()
            scope_text = (
                f"Áp dụng theo cấu hình duy nhất: {academic_year} • HK{int(semester)} • {matched_cohort}"
                if matched_cohort
                else f"Áp dụng theo cấu hình duy nhất: {academic_year} • HK{int(semester)}"
            )
            return {
                "min_credits": max(min(int(getattr(limit, "min_credits", MIN_REGISTRATION_CREDITS) or MIN_REGISTRATION_CREDITS), int(limit.max_credits or DEFAULT_MAX_REGISTRATION_CREDITS)), 0),
                "max_credits": max(int(limit.max_credits or DEFAULT_MAX_REGISTRATION_CREDITS), 1),
                "matched_cohort": matched_cohort,
                "scope_text": scope_text,
                "registration_status": _normalize_registration_status(
                    getattr(limit, "registration_status", OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN)
                ),
                "registration_closed": _normalize_registration_status(
                    getattr(limit, "registration_status", OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN)
                )
                == OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED,
            }
    return {
        "min_credits": MIN_REGISTRATION_CREDITS,
        "max_credits": DEFAULT_MAX_REGISTRATION_CREDITS,
        "matched_cohort": "",
        "scope_text": f"Chưa có cấu hình giới hạn tín chỉ {str(academic_year).replace('-', '–')} HK{int(semester)}",
        "registration_status": OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN,
        "registration_closed": False,
    }


def _resolve_registration_max_credits(program, academic_year, semester, profile=None):
    raw_max_credits = int(
        (_resolve_registration_limit_context(
            program,
            academic_year,
            semester,
            profile=profile,
        ) or {}).get("max_credits")
        or DEFAULT_MAX_REGISTRATION_CREDITS
    )
    return max(min(raw_max_credits, ROADMAP_TARGET_MAX_CREDITS), 1)


def _resolve_registration_min_credits(program, academic_year, semester, profile=None):
    limit_ctx = _resolve_registration_limit_context(
        program,
        academic_year,
        semester,
        profile=profile,
    ) or {}
    raw_min = int(limit_ctx.get("min_credits") or MIN_REGISTRATION_CREDITS)
    raw_max = int(limit_ctx.get("max_credits") or DEFAULT_MAX_REGISTRATION_CREDITS)
    return max(min(raw_min, max(raw_max, 1)), 0)


def _resolve_subject_registration_term(profile, admin_student=None, program=None):
    profile_data = profile or {}
    class_name = str(profile_data.get("class_name") or "").strip()
    student_code = str(profile_data.get("student_code") or "").strip()

    cohort_candidates = []
    if class_name:
        cohort_candidates.append(class_name)
    cohort_candidates.extend(_extract_cohort_hints(student_code, class_name))

    normalized_cohorts = []
    seen_cohorts = set()
    for item in cohort_candidates:
        normalized = str(item or "").strip().upper()
        if not normalized:
            continue
        key = normalized.lower()
        if key in seen_cohorts:
            continue
        seen_cohorts.add(key)
        normalized_cohorts.append(normalized)

    cohorts_for_limits = list(normalized_cohorts)
    if normalized_cohorts:
        primary_cohort = normalized_cohorts[0]
        has_primary_limit = OpenCourseRegistrationLimit.objects.filter(cohort__iexact=primary_cohort).exists()
        if has_primary_limit:
            cohorts_for_limits = [primary_cohort]

    selected_program = program or _resolve_student_program(profile_data)
    section_terms_by_cohort = {}

    def _load_section_terms_for_cohort(cohort):
        cohort_key = str(cohort or "").strip().upper()
        if not cohort_key:
            return set()
        cached = section_terms_by_cohort.get(cohort_key)
        if cached is not None:
            return cached
        term_keys = set()
        rows = OpenCourseSection.objects.filter(cohort__iexact=cohort_key).values_list("academic_year", "semester")
        for year_value, semester_value in rows:
            year_text = _normalize_academic_year(year_value)
            try:
                semester_number = int(semester_value or 0)
            except (TypeError, ValueError):
                semester_number = 0
            if not year_text or semester_number <= 0:
                continue
            term_key = _term_sort_key(year_text, semester_number)
            if term_key:
                term_keys.add(term_key)
        section_terms_by_cohort[cohort_key] = term_keys
        return term_keys

    def _next_term_including_summer(academic_year, semester):
        normalized_year = _normalize_academic_year(academic_year)
        try:
            semester_value = int(semester or 0)
        except (TypeError, ValueError):
            semester_value = 0
        if not normalized_year or semester_value <= 0:
            return "", 0
        match = re.match(r"^(\d{4})-(\d{4})$", normalized_year)
        if semester_value == 1:
            return normalized_year, 2
        if semester_value == 2:
            return normalized_year, 3
        if semester_value == 3 and match:
            next_start = int(match.group(1)) + 1
            return f"{next_start}-{next_start + 1}", 1
        if semester_value == 3:
            return normalized_year, 1
        return normalized_year, 1

    # Guard: không chọn kỳ tương lai vượt quá kỳ hiện tại của hệ thống.
    current_year_for_guard, current_semester_for_guard = _resolve_current_registration_term()
    current_term_key_for_guard = _term_sort_key(
        _normalize_academic_year(current_year_for_guard),
        int(current_semester_for_guard or 0),
    )

    def _is_future_term(term_key):
        if not term_key or not current_term_key_for_guard:
            return False
        return term_key > current_term_key_for_guard

    def _expand_limit_years(record_year):
        normalized = _normalize_academic_year(record_year)
        if not normalized:
            return []
        if _is_strict_single_academic_year(normalized):
            return [normalized]
        expanded = _expand_program_academic_years(normalized)
        if expanded:
            return expanded
        if selected_program is not None:
            expanded_by_program = _expand_program_academic_years(getattr(selected_program, "academic_year", ""))
            if expanded_by_program:
                return expanded_by_program
        profile_year = _normalize_academic_year(profile_data.get("academic_year", ""))
        expanded_by_profile = _expand_program_academic_years(profile_year)
        if expanded_by_profile:
            return expanded_by_profile
        return []

    latest_progress_term_key = None
    if admin_student:
        score_records = (
            ScoreRecord.objects.filter(student=admin_student)
            .select_related("section")
            .order_by("-section__academic_year", "-section__semester", "-updated_at", "-id")
        )
        score_records = _exclude_auto_generated_score_records(score_records)
        score_records = _filter_score_records_by_confirmed_registration(score_records)
        for record in score_records:
            year_text = _normalize_academic_year(getattr(getattr(record, "section", None), "academic_year", ""))
            try:
                semester_value = int(getattr(getattr(record, "section", None), "semester", 0) or 0)
            except (TypeError, ValueError):
                semester_value = 0
            if not year_text or semester_value <= 0:
                continue
            term_key = _term_sort_key(year_text, semester_value)
            if term_key and (latest_progress_term_key is None or term_key > latest_progress_term_key):
                latest_progress_term_key = term_key

        registration_rows = SubjectRegistration.objects.filter(student=admin_student).values_list(
            "academic_year", "semester", "status"
        )
        for year_value, semester_value, status_value in registration_rows:
            status_key = str(status_value or "").strip().lower()
            if status_key not in {
                SubjectRegistration.STATUS_CONFIRMED,
                SubjectRegistration.STATUS_PENDING,
            }:
                continue
            year_text = _normalize_academic_year(year_value)
            try:
                semester_number = int(semester_value or 0)
            except (TypeError, ValueError):
                semester_number = 0
            if not year_text or semester_number <= 0:
                continue
            term_key = _term_sort_key(year_text, semester_number)
            if term_key and (latest_progress_term_key is None or term_key > latest_progress_term_key):
                latest_progress_term_key = term_key

    next_progress_term_key = None
    if latest_progress_term_key:
        next_year, next_semester = _next_term_including_summer(
            f"{int(latest_progress_term_key[0])}-{int(latest_progress_term_key[1])}",
            int(latest_progress_term_key[2] or 0),
        )
        if next_year and int(next_semester or 0) > 0:
            next_progress_term_key = _term_sort_key(next_year, next_semester)

    latest_closed_term_key_by_cohort = None
    for cohort in cohorts_for_limits:
        cohort_section_terms = _load_section_terms_for_cohort(cohort)
        closed_records = OpenCourseRegistrationLimit.objects.filter(cohort__iexact=cohort).exclude(
            registration_status=OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN
        )
        for record_year, record_semester in closed_records.values_list("academic_year", "semester"):
            try:
                semester_value = int(record_semester or 0)
            except (TypeError, ValueError):
                semester_value = 0
            if semester_value <= 0:
                continue
            for year_text in _expand_limit_years(record_year):
                term_key = _term_sort_key(year_text, semester_value)
                if cohort_section_terms and term_key not in cohort_section_terms:
                    continue
                if term_key and (
                    latest_closed_term_key_by_cohort is None or term_key > latest_closed_term_key_by_cohort
                ):
                    latest_closed_term_key_by_cohort = term_key
    available_program_terms = []
    latest_finalized_term_key = None
    if selected_program and admin_student:
        program_academic_year = _normalize_academic_year(getattr(selected_program, "academic_year", ""))
        course_contexts = []
        for item in TrainingProgramCourse.objects.filter(program=selected_program).select_related("subject"):
            subject = item.subject
            resolved_year = _resolve_program_course_academic_year(program_academic_year, subject.academic_year)
            normalized_subject_year = _normalize_academic_year(resolved_year)
            subject_semester = int(subject.semester or 0)
            if normalized_subject_year and subject_semester > 0:
                term_key = _term_sort_key(normalized_subject_year, subject_semester)
                if term_key and len(term_key) == 3:
                    course_contexts.append(term_key)
        available_program_terms = sorted(set(course_contexts))
        for term_key in available_program_terms:
            year_text = f"{int(term_key[0])}-{int(term_key[1])}"
            semester_value = int(term_key[2] or 0)
            if _is_term_scores_finalized_for_student(admin_student, year_text, semester_value):
                latest_finalized_term_key = term_key

    def _pick_expected_term_key():
        if not available_program_terms:
            return None
        baseline_term_key = latest_progress_term_key or latest_finalized_term_key
        if latest_closed_term_key_by_cohort and (
            baseline_term_key is None or latest_closed_term_key_by_cohort > baseline_term_key
        ):
            baseline_term_key = latest_closed_term_key_by_cohort
        if baseline_term_key:
            for term_key in available_program_terms:
                if term_key > baseline_term_key:
                    return term_key
            if baseline_term_key in available_program_terms:
                return baseline_term_key
            if available_program_terms and baseline_term_key > available_program_terms[-1]:
                return baseline_term_key
            return available_program_terms[-1]
        return available_program_terms[0]

    expected_term_key = _pick_expected_term_key()

    latest_closed_term_candidate = None

    # Ưu tiên học kỳ đã được admin mở đăng ký theo đúng cohort.
    # Không bắt buộc phải có OpenCourseSection đang mở mới được chọn kỳ.
    # Tránh chọn nhầm kỳ tương lai xa hơn kỳ hiện tại của hệ thống.
    for cohort in cohorts_for_limits:
        cohort_section_terms = _load_section_terms_for_cohort(cohort)
        limit_records = list(
            OpenCourseRegistrationLimit.objects.filter(cohort__iexact=cohort).order_by(
                "-academic_year",
                "-semester",
                "-updated_at",
                "-id",
            )
        )
        latest_closed_term_key = None
        for record in limit_records:
            try:
                semester_value = int(getattr(record, "semester", 0) or 0)
            except (TypeError, ValueError):
                semester_value = 0
            if semester_value <= 0:
                continue
            status_value = str(getattr(record, "registration_status", "") or "").strip().lower()
            if status_value != OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN:
                for year_text in _expand_limit_years(getattr(record, "academic_year", "")):
                    term_key = _term_sort_key(year_text, semester_value)
                    if cohort_section_terms and term_key not in cohort_section_terms:
                        continue
                    if term_key and (latest_closed_term_key is None or term_key > latest_closed_term_key):
                        latest_closed_term_key = term_key
        open_term_candidates = []
        for record in limit_records:
            try:
                semester_value = int(getattr(record, "semester", 0) or 0)
            except (TypeError, ValueError):
                semester_value = 0
            if semester_value <= 0:
                continue
            status_value = str(getattr(record, "registration_status", "") or "").strip().lower()
            if status_value == OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN:
                for year_text in _expand_limit_years(getattr(record, "academic_year", "")):
                    term_key = _term_sort_key(year_text, semester_value)
                    if latest_closed_term_key and term_key and term_key <= latest_closed_term_key:
                        continue
                    if _is_future_term(term_key):
                        continue
                    # Chỉ nhận kỳ OPEN khi cohort thực sự có dữ liệu lớp học phần ở kỳ đó.
                    # Tránh rơi vào kỳ mở cấu hình rộng (vd: 2023-2027 HK1) nhưng không có lớp.
                    if term_key and term_key not in _load_section_terms_for_cohort(cohort):
                        continue
                    if term_key:
                        open_term_candidates.append((term_key, year_text, semester_value))
        if open_term_candidates:
            open_term_candidates = sorted({(item[0], item[1], item[2]) for item in open_term_candidates}, key=lambda x: x[0])
            if expected_term_key:
                if next_progress_term_key:
                    progress_year_tuple = (int(next_progress_term_key[0]), int(next_progress_term_key[1]))
                    for term_key, year_text, semester_value in open_term_candidates:
                        candidate_year_tuple = (int(term_key[0]), int(term_key[1]))
                        if candidate_year_tuple == progress_year_tuple and term_key >= next_progress_term_key:
                            return year_text, semester_value
                    continue
                for term_key, year_text, semester_value in open_term_candidates:
                    if term_key >= expected_term_key:
                        return year_text, semester_value
                if next_progress_term_key:
                    continue
            for term_key, year_text, semester_value in open_term_candidates:
                if next_progress_term_key and term_key < next_progress_term_key:
                    continue
                if latest_finalized_term_key and term_key <= latest_finalized_term_key:
                    continue
                if admin_student and _is_term_scores_finalized_for_student(admin_student, year_text, semester_value):
                    continue
                return year_text, semester_value
            if not next_progress_term_key:
                _, year_text, semester_value = open_term_candidates[-1]
                return year_text, semester_value
        if latest_closed_term_key:
            if (
                latest_closed_term_candidate is None
                or latest_closed_term_key > latest_closed_term_candidate
            ):
                latest_closed_term_candidate = latest_closed_term_key

    # Fallback 2: ưu tiên kỳ có dữ liệu lớp mở theo đúng cohort khi registration limit chưa chọn được kỳ hợp lệ.
    if cohorts_for_limits:
        section_term_keys = set()
        for cohort in cohorts_for_limits:
            rows = OpenCourseSection.objects.filter(cohort__iexact=cohort).values_list("academic_year", "semester")
            for year_value, semester_value in rows:
                year_text = _normalize_academic_year(year_value)
                try:
                    semester_number = int(semester_value or 0)
                except (TypeError, ValueError):
                    semester_number = 0
                if not year_text or semester_number <= 0:
                    continue
                term_key = _term_sort_key(year_text, semester_number)
                if _is_future_term(term_key):
                    continue
                section_term_keys.add(term_key)
        if section_term_keys:
            ordered_section_terms = sorted(section_term_keys)
            if next_progress_term_key:
                for term_key in ordered_section_terms:
                    if term_key >= next_progress_term_key:
                        return f"{int(term_key[0])}-{int(term_key[1])}", int(term_key[2] or 0)
            elif expected_term_key:
                for term_key in ordered_section_terms:
                    if term_key >= expected_term_key:
                        return f"{int(term_key[0])}-{int(term_key[1])}", int(term_key[2] or 0)
            # Nếu không có kỳ nào đạt ngưỡng kỳ dự kiến/tiến độ, vẫn phải bám kỳ thực tế gần nhất của cohort.
            # Tránh rơi về kỳ global và hiển thị lệch học kỳ/năm học.
            last_term_key = ordered_section_terms[-1]
            return f"{int(last_term_key[0])}-{int(last_term_key[1])}", int(last_term_key[2] or 0)

    # Khi chưa có kỳ OPEN mới, vẫn giữ hiển thị kỳ đã chốt gần nhất
    # để sinh viên xem được danh sách lớp đã mở/chốt (chỉ khóa thao tác).
    if latest_closed_term_candidate:
        return (
            f"{int(latest_closed_term_candidate[0])}-{int(latest_closed_term_candidate[1])}",
            int(latest_closed_term_candidate[2] or 0),
        )

    # Fallback 3: theo tiến độ học thật của sinh viên (score/registration), không quay lại HK1 năm đầu.
    if next_progress_term_key:
        return (
            f"{int(next_progress_term_key[0])}-{int(next_progress_term_key[1])}",
            int(next_progress_term_key[2] or 0),
        )

    # Fallback theo tiến độ CTĐT của chính sinh viên khi chưa có registration limit open hợp lệ.
    if selected_program and admin_student:
        if expected_term_key:
            return f"{int(expected_term_key[0])}-{int(expected_term_key[1])}", int(expected_term_key[2] or 0)
        if available_program_terms:
            last_term = available_program_terms[-1]
            return f"{int(last_term[0])}-{int(last_term[1])}", int(last_term[2] or 0)

    latest_open_year, latest_open_semester = _resolve_latest_open_term()
    latest_open_year = _normalize_academic_year(latest_open_year)
    try:
        latest_open_semester = int(latest_open_semester or 0)
    except (TypeError, ValueError):
        latest_open_semester = 0
    if latest_open_year and latest_open_semester > 0:
        return latest_open_year, latest_open_semester

    return "", 0


def _is_common_major_label(major_value):
    major_key = _normalize_train_program_major_key(major_value)
    return major_key in {"", "môn học chung"}


def _is_specialization_subject(subject):
    if not subject:
        return False
    # Ưu tiên nhận diện theo major: nếu đã là "Môn học chung" thì luôn coi là môn chung.
    # Tránh trường hợp dữ liệu knowledge_block bị nhập lệch làm ẩn nhầm môn chung.
    if _is_common_major_label(getattr(subject, "major", "")):
        return False
    knowledge_block_key = str(getattr(subject, "knowledge_block", "") or "").strip().lower()
    if knowledge_block_key == Subject.KNOWLEDGE_BLOCK_CHUYEN_NGANH:
        return True
    return not _is_common_major_label(getattr(subject, "major", ""))


def _resolve_specialization_gate_context(request, admin_student=None):
    student = admin_student or _resolve_student_profile(request).get("admin_student")
    if not student:
        return {
            "eligible": False,
            "cumulative_gpa": 0.0,
            "earned_credits": 0,
            "min_gpa": float(SPECIALIZATION_MIN_GPA),
            "min_earned_credits": int(SPECIALIZATION_MIN_EARNED_CREDITS),
            "message": "Không tìm thấy hồ sơ sinh viên để xét điều kiện chuyên ngành.",
        }

    summary = (_build_academic_results_payload(request) or {}).get("summary") or {}
    cumulative_gpa = float(summary.get("cumulative_gpa") or getattr(student, "cumulative_gpa", 0) or 0)
    earned_credits = int(summary.get("earned_credits") or getattr(student, "earned_credits", 0) or 0)
    eligible = bool(
        cumulative_gpa >= float(SPECIALIZATION_MIN_GPA)
        and earned_credits >= int(SPECIALIZATION_MIN_EARNED_CREDITS)
    )
    message = (
        ""
        if eligible
        else (
            f"Chưa đủ điều kiện xét chuyên ngành: cần GPA tích lũy >= {SPECIALIZATION_MIN_GPA:.1f} "
            f"và >= {SPECIALIZATION_MIN_EARNED_CREDITS} tín chỉ tích lũy."
        )
    )
    return {
        "eligible": eligible,
        "cumulative_gpa": round(cumulative_gpa, 2),
        "earned_credits": max(earned_credits, 0),
        "min_gpa": float(SPECIALIZATION_MIN_GPA),
        "min_earned_credits": int(SPECIALIZATION_MIN_EARNED_CREDITS),
        "message": message,
    }


def _resolve_enrollment_history_term_options(profile, program=None):
    profile_academic_year = _normalize_academic_year((profile or {}).get("academic_year", ""))
    source_academic_year = profile_academic_year
    if not source_academic_year and program is not None:
        source_academic_year = _normalize_academic_year(getattr(program, "academic_year", ""))

    academic_years = _expand_program_academic_years(source_academic_year)
    if not academic_years:
        current_year, _current_semester = _resolve_current_registration_term()
        normalized_current_year = _normalize_academic_year(current_year)
        academic_years = [normalized_current_year] if normalized_current_year else []

    # Enrollment history follows the standard full-year structure HK1/HK2/HK3.
    semesters = [1, 2, 3]
    return academic_years, semesters


def _resolve_registration_credit_totals(student, academic_year, semester):
    if not student or not academic_year or int(semester or 0) <= 0:
        return {
            "confirmed_credits": 0,
            "pending_credits": 0,
            "total_credits": 0,
        }

    active_items = (
        SubjectRegistrationItem.objects.filter(
            registration__student=student,
            registration__academic_year=academic_year,
            registration__semester=semester,
            registration__status__in=[
                SubjectRegistration.STATUS_PENDING,
                SubjectRegistration.STATUS_CONFIRMED,
            ],
            status=SubjectRegistrationItem.STATUS_ACTIVE,
        )
        .select_related("registration", "section", "section__subject")
        .order_by("id")
    )

    confirmed_credits = 0
    pending_credits = 0
    for item in active_items:
        credits = int(item.section.subject.credits or 0) if item.section and item.section.subject else 0
        if str(item.registration.status or "").strip() == SubjectRegistration.STATUS_CONFIRMED:
            confirmed_credits += credits
        else:
            pending_credits += credits

    total_credits = confirmed_credits + pending_credits
    return {
        "confirmed_credits": confirmed_credits,
        "pending_credits": pending_credits,
        "total_credits": total_credits,
    }


def _check_registration_credit_limit(request, student, academic_year, semester, incoming_credits=0):
    incoming = max(int(incoming_credits or 0), 0)
    profile = _resolve_student_profile(request)
    program = _resolve_student_program(profile)
    max_credits = max(
        int(_resolve_registration_max_credits(program, academic_year, semester, profile=profile) or 0),
        1,
    )
    totals = _resolve_registration_credit_totals(student, academic_year, semester)
    current_total = int(totals.get("total_credits") or 0)
    projected_total = current_total + incoming
    if projected_total > max_credits:
        return f"Vượt giới hạn {max_credits} tín chỉ."
    return ""


def _get_or_create_pending_registration(student, academic_year, semester):
    pending = _pending_registration_for_term(student, academic_year, semester)
    if pending:
        return _sync_pending_registration_tuition(pending)
    return SubjectRegistration.objects.create(
        student=student,
        transaction_code=_registration_transaction_code(),
        academic_year=academic_year,
        semester=semester,
        status=SubjectRegistration.STATUS_PENDING,
        tuition_per_credit=_resolve_current_tuition_per_credit(),
    )


def _build_subject_registration_payload(request):
    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    if not admin_student:
        return {
            "profile": {
                "full_name": profile.get("full_name") or "Sinh viên",
                "student_code": profile.get("student_code") or "--",
            },
            "term": {"academic_year": "", "semester": 0},
            "recommended": [],
            "sections": [],
            "cart": {"id": 0, "items": []},
            "registered": {"items": [], "count": 0, "credits": 0, "tuition_amount": "0đ"},
            "summary": {
                "selected_count": 0,
                "selected_credits": 0,
                "tuition_amount": "0đ",
                "max_credits": DEFAULT_MAX_REGISTRATION_CREDITS,
                "registration_closed": False,
                "registration_closed_reason": "",
                "registration_status": OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN,
            },
            "deadline": {"days": 0, "hours": 0, "minutes": 0, "text": ""},
        }

    published_major_context = _resolve_student_published_major_context(admin_student)
    published_major = str(published_major_context.get("major") or "").strip()
    current_student_major = str(getattr(admin_student, "major", "") or "").strip() if admin_student else ""
    effective_major_for_filter = published_major or current_student_major
    profile_for_major = (
        {**profile, "major": published_major}
        if published_major
        else profile
    )
    program = _resolve_student_program(profile_for_major)
    published_major_key = _normalize_train_program_major_key(published_major_context.get("major", ""))
    specialization_gate = _resolve_specialization_gate_context(request, admin_student=admin_student)
    academic_year, semester = _resolve_subject_registration_term(
        profile=profile_for_major,
        admin_student=admin_student,
        program=program,
    )

    if academic_year and semester > 0:
        sections_qs = OpenCourseSection.objects.select_related("subject").filter(
            status__in=[
                OpenCourseSection.STATUS_OPEN,
                OpenCourseSection.STATUS_CLOSED,
            ],
            subject__is_active=True,
            academic_year=academic_year,
            semester=semester,
        )
        profile_class_name = str(profile.get("class_name") or "").strip()
        cohort_candidates = []
        if profile_class_name:
            cohort_candidates.append(profile_class_name)
        cohort_candidates.extend(_extract_cohort_hints(profile.get("student_code", ""), profile_class_name))

        normalized_cohort_hints = []
        seen_cohort_hints = set()
        for cohort_hint in cohort_candidates:
            normalized = str(cohort_hint or "").strip().upper()
            if not normalized:
                continue
            hint_key = normalized.lower()
            if hint_key in seen_cohort_hints:
                continue
            seen_cohort_hints.add(hint_key)
            normalized_cohort_hints.append(normalized)

        section_field_names = {str(field.name or "").strip().lower() for field in OpenCourseSection._meta.fields}
        cohort_field_name = ""
        for candidate_name in ("class_name", "cohort", "section_cohort"):
            if candidate_name in section_field_names:
                cohort_field_name = candidate_name
                break

        # Ưu tiên lọc trực tiếp theo trường lớp/khoá của OpenCourseSection nếu model có hỗ trợ.
        # Nếu dữ liệu cohort của section chưa được nhập đầy đủ (lọc cohort trả về rỗng),
        # fallback bắt buộc sang mapping CTĐT đúng cohort để tránh hiển thị sai lớp.
        should_fallback_program_filter = bool(normalized_cohort_hints)
        if cohort_field_name and normalized_cohort_hints:
            section_cohort_filter = Q()
            for hint in normalized_cohort_hints:
                section_cohort_filter |= Q(**{f"{cohort_field_name}__iexact": hint})
            matched_sections_qs = sections_qs.filter(section_cohort_filter)
            if matched_sections_qs.exists():
                sections_qs = matched_sections_qs
                should_fallback_program_filter = False

        # Fallback bắt buộc: khi không lọc được cohort trực tiếp trên section,
        # lọc theo CTĐT đã publish của đúng lớp/khoá.
        if should_fallback_program_filter:
            cohort_programs_qs = TrainingProgram.objects.filter(is_published=True)
            cohort_filter = Q()
            for hint in normalized_cohort_hints:
                cohort_filter |= Q(cohort__iexact=hint)
            cohort_programs_qs = cohort_programs_qs.filter(cohort_filter)
            cohort_programs = list(cohort_programs_qs)

            allowed_subject_ids = set()
            if cohort_programs:
                cohort_program_ids = [int(item.id) for item in cohort_programs if int(getattr(item, "id", 0) or 0) > 0]
                cohort_program_by_id = {int(item.id): item for item in cohort_programs if int(getattr(item, "id", 0) or 0) > 0}
                courses_qs = TrainingProgramCourse.objects.select_related("subject").filter(
                    program_id__in=cohort_program_ids
                )
                for course in courses_qs:
                    subject = getattr(course, "subject", None)
                    program_obj = cohort_program_by_id.get(int(course.program_id or 0))
                    if not subject or not program_obj:
                        continue
                    if int(getattr(subject, "semester", 0) or 0) != int(semester):
                        continue
                    resolved_subject_year = _resolve_program_course_academic_year(
                        getattr(program_obj, "academic_year", ""),
                        getattr(subject, "academic_year", ""),
                    )
                    if _normalize_academic_year(resolved_subject_year) != _normalize_academic_year(academic_year):
                        continue
                    allowed_subject_ids.add(int(subject.id))

            if allowed_subject_ids:
                sections_qs = sections_qs.filter(subject_id__in=allowed_subject_ids)
            else:
                # Rule bắt buộc theo nghiệp vụ: không xác định được cohort hợp lệ thì không hiển thị lớp mở.
                sections_qs = sections_qs.none()

        sections_qs = _exclude_auto_generated_sections(sections_qs)
    else:
        sections_qs = OpenCourseSection.objects.none()
    # Khi chưa map được CTĐT, vẫn giữ toàn bộ lớp mở theo kỳ để không làm rơi môn
    # đã được admin công bố (đặc biệt các môn học chung không gắn đúng major).

    program_course_meta = {}
    if program:
        for course in TrainingProgramCourse.objects.filter(program=program).values(
            "subject_id",
            "section_type",
            "display_order",
        ):
            program_course_meta[int(course.get("subject_id") or 0)] = {
                "section_type": str(course.get("section_type") or "").strip().lower(),
                "display_order": int(course.get("display_order") or 0),
            }
    registration_limit_context = _resolve_registration_limit_context(
        program,
        academic_year,
        semester,
        profile=profile_for_major,
    )
    max_registration_credits = _resolve_registration_max_credits(
        program,
        academic_year,
        semester,
        profile=profile_for_major,
    )

    open_sections = list(sections_qs.order_by("subject__subject_code", "class_code"))
    published_major_label = str(effective_major_for_filter or "").strip()
    published_major_code_set = set()
    effective_major_key = _normalize_train_program_major_key(effective_major_for_filter)
    if effective_major_key:
        published_major_aliases = _train_program_major_aliases_for_key(effective_major_key)
        published_major_filter = Q()
        for alias in published_major_aliases:
            alias_text = str(alias or "").strip()
            if alias_text:
                published_major_filter |= Q(major__iexact=alias_text)
        published_major_code_set = {
            str(code or "").strip().upper()
            for code in Subject.objects.filter(published_major_filter).values_list("subject_code", flat=True)
            if str(code or "").strip()
        }
    elif published_major_label:
        published_major_code_set = {
            str(code or "").strip().upper()
            for code in Subject.objects.filter(major__iexact=published_major_label).values_list("subject_code", flat=True)
            if str(code or "").strip()
        }

    filtered_open_sections = []
    for section in open_sections:
        subject = getattr(section, "subject", None)
        if not _is_specialization_subject(subject):
            filtered_open_sections.append(section)
            continue

        # Môn chuyên ngành chỉ hiện cho ngành hiệu lực của sinh viên
        # (ưu tiên ngành đã công bố, fallback ngành hiện tại trên hồ sơ).
        # Với môn dùng chung nhiều ngành (cùng subject_code), cho phép match theo mã môn
        # để không bị rơi môn khi OpenCourseSection được tạo từ major khác.
        subject_major_key = _normalize_train_program_major_key(getattr(subject, "major", ""))
        subject_code = str(getattr(subject, "subject_code", "") or "").strip().upper()
        if effective_major_key and (
            subject_major_key == effective_major_key
            or (subject_code and subject_code in published_major_code_set)
        ):
            filtered_open_sections.append(section)
    open_sections = filtered_open_sections
    open_section_ids = {int(section.id or 0) for section in open_sections if int(section.id or 0) > 0}
    passed_codes = set()
    failed_codes = set()
    attempted_codes = set()
    records_qs = (
        ScoreRecord.objects.filter(student=admin_student)
        .select_related("section", "section__subject")
        .order_by("-updated_at")
    )
    section_grading_type_map = _build_section_grading_type_map(
        [int(item.section_id or 0) for item in records_qs]
    )
    for record in records_qs:
        subject_code = str(record.section.subject.subject_code or "").strip().upper()
        if not subject_code:
            continue
        total_score = _score_total_for_record(record, section_grading_type_map)
        if total_score is None:
            continue
        attempted_codes.add(subject_code)
        if total_score >= 4:
            passed_codes.add(subject_code)
            failed_codes.discard(subject_code)
        elif subject_code not in passed_codes:
            failed_codes.add(subject_code)

    wishlist_opened_subject_codes = set()
    student_approved_wishlist_subject_codes = set()
    if academic_year and semester > 0:
        approved_wishlist_qs = SubjectRegistrationWishlist.objects.filter(
            academic_year=academic_year,
            semester=semester,
            status=SubjectRegistrationWishlist.STATUS_APPROVED,
        )
        if normalized_cohort_hints:
            approved_cohort_q = Q()
            for hint in normalized_cohort_hints:
                approved_cohort_q |= Q(student__class_name__iexact=hint)
            approved_wishlist_qs = approved_wishlist_qs.filter(approved_cohort_q)

        wishlist_opened_subject_codes = {
            str(code or "").strip().upper()
            for code in approved_wishlist_qs.values_list("subject__subject_code", flat=True)
            if str(code or "").strip()
        }
        student_approved_wishlist_subject_codes = {
            str(code or "").strip().upper()
            for code in approved_wishlist_qs.filter(student=admin_student).values_list("subject__subject_code", flat=True)
            if str(code or "").strip()
        }

    if wishlist_opened_subject_codes:
        filtered_by_wishlist_scope = []
        for section in open_sections:
            section_subject_code = str(getattr(getattr(section, "subject", None), "subject_code", "") or "").strip().upper()
            if section_subject_code in wishlist_opened_subject_codes:
                is_related_wishlist_student = section_subject_code in student_approved_wishlist_subject_codes
                is_retake_student = section_subject_code in failed_codes
                if not (is_related_wishlist_student or is_retake_student):
                    continue
            filtered_by_wishlist_scope.append(section)
        open_sections = filtered_by_wishlist_scope

    pending_registration = _sync_pending_registration_tuition(
        _pending_registration_for_term(admin_student, academic_year, semester)
    )
    pending_items = []
    selected_section_ids = set()
    selected_subject_codes = set()
    registered_items = []
    registered_section_ids = set()
    registered_subject_codes = set()
    registered_subject_ids = set()
    registered_item_by_section_id = {}
    wishlist_cart_items = []
    wishlist_registered_items = []

    if pending_registration:
        pending_items = list(
            SubjectRegistrationItem.objects.filter(
                registration=pending_registration,
                status=SubjectRegistrationItem.STATUS_ACTIVE,
            )
            .select_related("section", "section__subject")
            .order_by("created_at")
        )
        stale_pending_item_ids = [
            int(item.id)
            for item in pending_items
            if int(item.section_id or 0) > 0 and int(item.section_id or 0) not in open_section_ids
        ]
        if stale_pending_item_ids:
            SubjectRegistrationItem.objects.filter(
                id__in=stale_pending_item_ids,
                registration=pending_registration,
                status=SubjectRegistrationItem.STATUS_ACTIVE,
            ).update(
                status=SubjectRegistrationItem.STATUS_DROPPED,
                updated_at=timezone.now(),
            )
            pending_items = list(
                SubjectRegistrationItem.objects.filter(
                    registration=pending_registration,
                    status=SubjectRegistrationItem.STATUS_ACTIVE,
                )
                .select_related("section", "section__subject")
                .order_by("created_at")
            )
        selected_section_ids = {item.section_id for item in pending_items}
        selected_subject_codes = {
            str(item.section.subject.subject_code or "").strip().upper()
            for item in pending_items
            if item.section_id and item.section and item.section.subject
        }

    if academic_year and semester > 0:
        raw_registered_items = list(
            SubjectRegistrationItem.objects.filter(
                registration__student=admin_student,
                registration__academic_year=academic_year,
                registration__semester=semester,
                registration__status=SubjectRegistration.STATUS_CONFIRMED,
                status=SubjectRegistrationItem.STATUS_ACTIVE,
            )
            .select_related("registration", "section", "section__subject")
            .order_by("-updated_at", "-id")
        )
        dedup_registered_by_section = {}
        for item in raw_registered_items:
            section_id = int(item.section_id or 0)
            if section_id <= 0 or section_id in dedup_registered_by_section:
                continue
            dedup_registered_by_section[section_id] = item
        registered_items = list(dedup_registered_by_section.values())
        registered_section_ids = {int(item.section_id) for item in registered_items if int(item.section_id or 0) > 0}
        registered_subject_codes = {
            str(item.section.subject.subject_code or "").strip().upper()
            for item in registered_items
            if item.section and item.section.subject
        }
        registered_subject_ids = {
            int(item.section.subject_id or 0)
            for item in registered_items
            if item.section and item.section.subject and int(item.section.subject_id or 0) > 0
        }
        registered_item_by_section_id = {
            int(item.section_id): item
            for item in registered_items
            if int(item.section_id or 0) > 0
        }

    if academic_year and semester > 0:
        wishlist_all_items = list(
            SubjectRegistrationWishlist.objects.filter(
                student=admin_student,
                academic_year=academic_year,
                semester=semester,
            )
            .select_related("subject")
            .order_by("created_at", "id")
        )

        wishlist_cart_items = [
            item
            for item in wishlist_all_items
            if (
                str(item.status or "").strip() == SubjectRegistrationWishlist.STATUS_CART
                and int(item.subject_id or 0) not in registered_subject_ids
            )
        ]
        wishlist_registered_items = [
            item
            for item in wishlist_all_items
            if (
                str(item.status or "").strip() in {
                    SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
                    SubjectRegistrationWishlist.STATUS_APPROVED,
                    SubjectRegistrationWishlist.STATUS_REJECTED,
                }
                and (
                    str(item.status or "").strip() != SubjectRegistrationWishlist.STATUS_APPROVED
                    or int(item.subject_id or 0) not in registered_subject_ids
                )
            )
        ]

    approved_wishlist_subject_ids = set()
    if academic_year and semester > 0 and registered_subject_ids:
        approved_wishlist_subject_ids = set(
            SubjectRegistrationWishlist.objects.filter(
                student=admin_student,
                academic_year=academic_year,
                semester=semester,
                status=SubjectRegistrationWishlist.STATUS_APPROVED,
                subject_id__in=list(registered_subject_ids),
            ).values_list("subject_id", flat=True)
        )

    selected_subject_codes = selected_subject_codes | registered_subject_codes
    selected_credits = sum(int(item.section.subject.credits or 0) for item in pending_items)
    registered_credits = sum(int(item.section.subject.credits or 0) for item in registered_items)
    registered_tuition_amount = sum(
        int(item.section.subject.credits or 0) * int(item.registration.tuition_per_credit or 650000)
        for item in registered_items
    )

    deadline_ctx = _registration_deadline_context()
    is_deadline_closed = bool(deadline_ctx.get("is_closed"))
    is_limit_closed = bool(registration_limit_context.get("registration_closed"))
    is_registration_closed = bool(is_deadline_closed or is_limit_closed)
    if is_limit_closed:
        registration_closed_reason = "Đã chốt đăng ký bởi phòng đào tạo."
    elif is_deadline_closed:
        registration_closed_reason = "Đã quá hạn đăng ký môn học."
    else:
        registration_closed_reason = ""
    started_section_ids = set()
    if registered_section_ids:
        started_section_ids = set(
            ScoreRecord.objects.filter(section_id__in=registered_section_ids)
            .filter(Q(process_score__isnull=False) | Q(final_exam_score__isnull=False))
            .values_list("section_id", flat=True)
            .distinct()
        )

    rows = []
    for section in open_sections:
        subject = section.subject
        subject_code = str(subject.subject_code or "").strip().upper()
        is_specialization_subject = _is_specialization_subject(subject)
        prereq_codes = _parse_prerequisite_codes(subject.prerequisites)
        coreq_codes = _parse_prerequisite_codes(subject.corequisites)
        if _is_mil_subject_code(subject_code):
            missing_prereq_codes = []
            missing_prereq_not_started_codes = []
            missing_prereq_failed_codes = []
            missing_coreq_codes = []
        else:
            missing_prereq_not_started_codes = []
            missing_prereq_failed_codes = []
            for code in prereq_codes:
                normalized_code = str(code or "").strip().upper()
                if not normalized_code or normalized_code in passed_codes:
                    continue
                if normalized_code in failed_codes and normalized_code in attempted_codes:
                    missing_prereq_failed_codes.append(normalized_code)
                else:
                    missing_prereq_not_started_codes.append(normalized_code)
            missing_prereq_codes = missing_prereq_not_started_codes + missing_prereq_failed_codes
            missing_coreq_codes = [
                code
                for code in coreq_codes
                if code and code not in passed_codes and code not in selected_subject_codes
            ]
        prerequisite_recommendation_lines = []
        for code in missing_prereq_not_started_codes + missing_prereq_failed_codes:
            normalized_code = str(code or "").strip().upper()
            label_text = normalized_code
            if normalized_code in selected_subject_codes:
                prerequisite_recommendation_lines.append(f"Khuyến nghị học trước/học cùng {label_text}")
            else:
                prerequisite_recommendation_lines.append(f"Khuyến nghị môn học trước {label_text}")
        corequisite_recommendation_lines = []
        for code in missing_coreq_codes:
            label_text = str(code or "").strip().upper()
            corequisite_recommendation_lines.append(f"Nên học cùng {label_text}")
        capacity_left = max(int(section.capacity or 0) - int(section.enrolled_count or 0), 0)
        already_selected = section.id in selected_section_ids
        already_registered = (
            section.id in registered_section_ids
            or int(section.subject_id or 0) in registered_subject_ids
        )
        registered_item = registered_item_by_section_id.get(int(section.id or 0))
        can_cancel_registered = bool(
            registered_item and (not is_registration_closed) and int(section.id or 0) not in started_section_ids
        )
        if not registered_item:
            cancel_reason = ""
        elif is_registration_closed:
            cancel_reason = registration_closed_reason or "Đã quá hạn đăng ký môn học."
        elif int(section.id or 0) in started_section_ids:
            cancel_reason = "Lớp học phần đã bắt đầu hoặc đã có điểm."
        else:
            cancel_reason = ""
        can_add = (
            (not is_registration_closed)
            and str(section.status or "").strip().lower() == OpenCourseSection.STATUS_OPEN
            and capacity_left > 0
            and not already_selected
            and not already_registered
        )
        lock_reason = ""
        section_status_value = str(section.status or "").strip().lower()
        if section_status_value != OpenCourseSection.STATUS_OPEN:
            lock_reason = "Lớp học phần đã đóng, không thể thêm vào giỏ đăng ký."
        if is_specialization_subject and not bool(specialization_gate.get("eligible")):
            can_add = False
            lock_reason = str(specialization_gate.get("message") or "")

        rows.append(
            {
                "section_id": section.id,
                "subject_id": subject.id,
                "class_code": section.class_code,
                "subject_code": subject.subject_code,
                "subject_name": subject.subject_name,
                "credits": int(subject.credits or 0),
                "schedule_text": section.schedule_text or "--",
                "room": section.room or "",
                "section_status": str(section.status or "").strip().lower(),
                "section_status_label": (
                    "Mở"
                    if str(section.status or "").strip().lower() == OpenCourseSection.STATUS_OPEN
                    else "Đóng"
                ),
                "capacity_left": capacity_left,
                "capacity_total": int(section.capacity or 0),
                "corequisite_codes": coreq_codes,
                "missing_prerequisites": missing_prereq_codes,
                "missing_prerequisites_not_started": missing_prereq_not_started_codes,
                "missing_prerequisites_failed": missing_prereq_failed_codes,
                "missing_corequisites": missing_coreq_codes,
                "prerequisite_recommendation_lines": prerequisite_recommendation_lines,
                "corequisite_recommendation_lines": corequisite_recommendation_lines,
                "already_selected": already_selected,
                "already_registered": already_registered,
                "registered_item_id": int(registered_item.id) if registered_item else 0,
                "can_cancel_registered": can_cancel_registered,
                "cancel_reason": cancel_reason,
                "can_add": can_add,
                "is_specialization_subject": bool(is_specialization_subject),
                "specialization_locked": bool(
                    is_specialization_subject and not bool(specialization_gate.get("eligible"))
                ),
                "lock_reason": lock_reason,
            }
        )

    section_options_by_subject = defaultdict(int)
    for row in rows:
        section_options_by_subject[str(row.get("subject_code") or "").strip().upper()] += 1

    target_credits = min(max_registration_credits, 12)
    remaining_to_target = max(int(target_credits or 0) - int(selected_credits or 0), 0)

    candidate_rows = [item for item in rows if item["can_add"]]
    candidate_rows.sort(
        key=lambda item: (
            0
            if program_course_meta.get(int(item.get("subject_id") or 0), {}).get("section_type")
            == TrainingProgramCourse.SECTION_MANDATORY
            else 1
            if program_course_meta.get(int(item.get("subject_id") or 0), {}).get("section_type")
            == TrainingProgramCourse.SECTION_ELECTIVE
            else 2,
            abs(remaining_to_target - int(item.get("credits") or 0)),
            -int(section_options_by_subject.get(str(item.get("subject_code") or "").strip().upper(), 0)),
            int(program_course_meta.get(int(item.get("subject_id") or 0), {}).get("display_order") or 999999),
            str(item.get("subject_code") or ""),
            str(item.get("class_code") or ""),
        )
    )
    recommended = candidate_rows[:3]

    cart_items = []
    tuition_per_credit = int(pending_registration.tuition_per_credit) if pending_registration else _resolve_current_tuition_per_credit()
    for index, item in enumerate(pending_items, start=1):
        section = item.section
        credits = int(section.subject.credits or 0)
        cart_items.append(
            {
                "item_id": item.id,
                "index": index,
                "section_id": section.id,
                "subject_code": section.subject.subject_code,
                "subject_name": section.subject.subject_name,
                "schedule_text": section.schedule_text or "--",
                "credits": credits,
                "registration_mode": "section",
                "registration_mode_label": "Đăng ký chính thức",
            }
        )
    for wishlist in wishlist_cart_items:
        cart_items.append(
            {
                "item_id": f"wishlist:{int(wishlist.id)}",
                "index": len(cart_items) + 1,
                "section_id": 0,
                "subject_code": str(wishlist.subject.subject_code or "").strip(),
                "subject_name": str(wishlist.subject.subject_name or "").strip(),
                "schedule_text": "Nguyện vọng mở lớp",
                "credits": int(wishlist.subject.credits or 0),
                "registration_mode": "wishlist",
                "registration_mode_label": "Đăng ký nguyện vọng",
                "opening_status_label": "",
                "tuition_status_label": "",
            }
        )
    hidden_registered_subject_codes = {"NF0283", "INF0283"}
    registered_payload_items = []
    displayed_registered_credits = 0
    for item in registered_items:
        section = item.section
        subject_code_upper = str(section.subject.subject_code or "").strip().upper()
        if subject_code_upper in hidden_registered_subject_codes:
            continue
        can_cancel = (not is_registration_closed) and int(section.id or 0) not in started_section_ids
        if is_registration_closed:
            cancel_reason = registration_closed_reason or "Đã quá hạn đăng ký môn học."
        elif int(section.id or 0) in started_section_ids:
            cancel_reason = "Lớp học phần đã bắt đầu hoặc đã có điểm."
        else:
            cancel_reason = ""
        displayed_registered_credits += int(section.subject.credits or 0)
        registered_payload_items.append(
            {
                "registration_item_id": int(item.id),
                "registration_id": int(item.registration_id or 0),
                "index": len(registered_payload_items) + 1,
                "section_id": int(section.id or 0),
                "class_code": str(section.class_code or "").strip(),
                "subject_code": str(section.subject.subject_code or "").strip(),
                "subject_name": str(section.subject.subject_name or "").strip(),
                "schedule_text": str(section.schedule_text or "--").strip() or "--",
                "room": str(section.room or "").strip(),
                "credits": int(section.subject.credits or 0),
                "registration_mode": "section",
                "registration_mode_label": "Đăng ký chính thức",
                "can_cancel": bool(can_cancel),
                "cancel_reason": cancel_reason,
                "opening_notice": (
                    "Môn học đã được duyệt mở lớp."
                    if int(section.subject_id or 0) in approved_wishlist_subject_ids
                    else ""
                ),
            }
        )
    for wishlist in wishlist_registered_items:
        status_key = str(wishlist.status or "").strip()
        approval_label = {
            SubjectRegistrationWishlist.STATUS_PENDING_REVIEW: "Nguyện vọng",
            SubjectRegistrationWishlist.STATUS_APPROVED: "Đã mở lớp",
            SubjectRegistrationWishlist.STATUS_REJECTED: "Nguyện vọng",
        }.get(status_key, "Nguyện vọng")
        status_note = {
            SubjectRegistrationWishlist.STATUS_PENDING_REVIEW: "Nguyện vọng đã gửi.",
            SubjectRegistrationWishlist.STATUS_APPROVED: "Nguyện vọng đã được duyệt mở lớp.",
            SubjectRegistrationWishlist.STATUS_REJECTED: "Nguyện vọng đang được admin theo dõi và xem xét mở lớp.",
        }.get(status_key, "Nguyện vọng đã gửi.")
        can_cancel_wishlist = not is_registration_closed
        registered_payload_items.append(
            {
                "registration_item_id": f"wishlist:{int(wishlist.id)}",
                "registration_id": 0,
                "index": len(registered_payload_items) + 1,
                "section_id": 0,
                "class_code": "--",
                "subject_code": str(wishlist.subject.subject_code or "").strip(),
                "subject_name": str(wishlist.subject.subject_name or "").strip(),
                "schedule_text": "Chờ admin xét duyệt mở lớp",
                "room": "",
                "credits": int(wishlist.subject.credits or 0),
                "registration_mode": "wishlist",
                "registration_mode_label": "Đăng ký nguyện vọng",
                "approval_status": status_key,
                "approval_status_label": approval_label,
                "can_cancel": bool(can_cancel_wishlist),
                "cancel_reason": (
                    registration_closed_reason or "Đã quá hạn đăng ký môn học."
                )
                if is_registration_closed
                else status_note,
            }
        )
    converted_wishlist_count = len(approved_wishlist_subject_ids)
    converted_notice = ""
    tuition_amount = (selected_credits * tuition_per_credit) + int(registered_tuition_amount or 0)
    if converted_wishlist_count > 0:
        tuition_note = "* Nguyện vọng đã được phê duyệt"
    elif cart_items:
        tuition_note = ""
    else:
        tuition_note = "Học phí dự kiến chỉ áp dụng cho lớp đã mở chính thức."
    return {
        "profile": {
            "full_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
        },
        "term": {
            "academic_year": academic_year,
            "semester": semester,
        },
        "recommended": recommended,
        "sections": rows,
        "cart": {
            "id": pending_registration.id if pending_registration else 0,
            "items": cart_items,
        },
        "registered": {
            "items": registered_payload_items,
            "count": len(registered_payload_items),
            "credits": displayed_registered_credits,
            "tuition_amount": f"{registered_tuition_amount:,.0f}đ".replace(",", "."),
        },
        "summary": {
            "selected_count": len(cart_items),
            "selected_credits": selected_credits,
            # Ch? b?t bu?c t?i thi?u tín ch? ? l?n xác nh?n d?u tiên.
            # Nếu đã có môn đăng ký chính thức trong học kỳ hiện tại thì coi là bổ sung lần 2+.
            "enforce_min_registration_credits": bool(int(registered_credits or 0) <= 0),
            "min_registration_credits": int(
                _resolve_registration_min_credits(program, academic_year, semester, profile=profile_for_major)
            ),
            "tuition_amount": f"{tuition_amount:,.0f}đ".replace(",", "."),
            "tuition_note": tuition_note,
            "max_credits": max_registration_credits,
            "max_credits_scope_text": str(registration_limit_context.get("scope_text") or ""),
            "registration_closed": is_registration_closed,
            "registration_closed_reason": registration_closed_reason,
            "registration_status": (
                OpenCourseRegistrationLimit.REGISTRATION_STATUS_CLOSED
                if is_registration_closed
                else OpenCourseRegistrationLimit.REGISTRATION_STATUS_OPEN
            ),
            "converted_wishlist_count": int(converted_wishlist_count),
            "converted_notice": converted_notice,
            "wishlist_pending_review_count": sum(
                1
                for item in wishlist_registered_items
                if str(item.status or "").strip() == SubjectRegistrationWishlist.STATUS_PENDING_REVIEW
            ),
            "specialization_gate": specialization_gate,
        },
        "deadline": {
            "days": int(deadline_ctx.get("days", 0) or 0),
            "hours": int(deadline_ctx.get("hours", 0) or 0),
            "minutes": int(deadline_ctx.get("minutes", 0) or 0),
            "text": str(deadline_ctx.get("text") or ""),
        },
    }


def _build_enrollment_history_payload(request):
    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    program = _resolve_student_program(profile) if admin_student else None
    selected_registration_id_raw = str(request.GET.get("registration_id", "")).strip()
    selected_registration_id = int(selected_registration_id_raw) if selected_registration_id_raw.isdigit() else 0
    academic_year = _normalize_academic_year(request.GET.get("academic_year", ""))
    semester_raw = str(request.GET.get("semester", "")).strip()
    semester = int(semester_raw) if semester_raw.isdigit() else 0

    history_items = []
    detail_items = []
    selected_registration = None
    available_academic_years, available_semesters = _resolve_enrollment_history_term_options(profile, program=program)
    if academic_year and academic_year not in available_academic_years:
        academic_year = ""
    if semester > 0 and semester not in available_semesters:
        semester = 0

    if admin_student:
        wishlist_rows = list(
            SubjectRegistrationWishlist.objects.filter(
                student=admin_student,
                status__in=[
                    SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
                    SubjectRegistrationWishlist.STATUS_APPROVED,
                    SubjectRegistrationWishlist.STATUS_REJECTED,
                ],
            )
            .values("subject_id", "academic_year", "semester", "status", "confirmed_at")
            .order_by("-confirmed_at", "-id")
        )
        wishlist_statuses_by_term_subject = defaultdict(list)
        for wishlist in wishlist_rows:
            key = (
                _normalize_academic_year(wishlist.get("academic_year")),
                int(wishlist.get("semester") or 0),
                int(wishlist.get("subject_id") or 0),
            )
            wishlist_statuses_by_term_subject[key].append(
                {
                    "status": str(wishlist.get("status") or "").strip(),
                    "confirmed_at": wishlist.get("confirmed_at"),
                }
            )

        registrations_qs = SubjectRegistration.objects.filter(student=admin_student).prefetch_related(
            "items",
            "items__section",
            "items__section__subject",
        )
        registrations_all = list(registrations_qs.order_by("-created_at", "-id"))
        registration_contexts = []

        for reg in registrations_all:
            active_items = [item for item in reg.items.all() if item.status == SubjectRegistrationItem.STATUS_ACTIVE]
            stored_year = _normalize_academic_year(reg.academic_year)
            stored_semester = int(reg.semester or 0)
            has_stored_term = bool(stored_year) and stored_semester > 0

            derived_term_counts = defaultdict(int)
            for item in active_items:
                item_year = _normalize_academic_year(item.section.academic_year)
                item_semester = int(item.section.semester or 0)
                if item_year and item_semester > 0:
                    derived_term_counts[(item_year, item_semester)] += 1

            derived_year = ""
            derived_semester = 0
            if derived_term_counts:
                derived_pairs = sorted(
                    derived_term_counts.items(),
                    key=lambda row: (row[1], _term_sort_key(row[0][0], row[0][1])),
                    reverse=True,
                )
                derived_year, derived_semester = derived_pairs[0][0]

            effective_year = stored_year
            effective_semester = stored_semester if stored_semester > 0 else 0
            if not has_stored_term:
                if not effective_year:
                    effective_year = derived_year
                if effective_semester <= 0:
                    effective_semester = int(derived_semester or 0)

            registration_contexts.append(
                {
                    "registration": reg,
                    "active_items": active_items,
                    "academic_year": effective_year,
                    "semester": effective_semester,
                }
            )

        filtered_contexts = [
            ctx
            for ctx in registration_contexts
            if (
                (not academic_year or str(ctx.get("academic_year") or "").strip() == academic_year)
                and (semester <= 0 or int(ctx.get("semester") or 0) == semester)
            )
        ]
        for ctx in filtered_contexts:
            reg = ctx["registration"]
            active_items = ctx["active_items"]
            row_academic_year = str(ctx.get("academic_year") or "").strip()
            row_semester = int(ctx.get("semester") or 0)
            total_subjects = len(active_items)
            total_credits = sum(int(item.section.subject.credits or 0) for item in active_items)
            total_fee = total_credits * int(reg.tuition_per_credit or 650000)
            if row_academic_year and row_semester > 0:
                term_label = f"Học kỳ {row_semester} - {row_academic_year}"
            elif row_academic_year:
                term_label = f"Năm học {row_academic_year}"
            elif row_semester > 0:
                term_label = f"Học kỳ {row_semester}"
            else:
                term_label = "--"
            subject_ids = {
                int(item.section.subject_id or 0)
                for item in active_items
                if item.section and item.section.subject and int(item.section.subject_id or 0) > 0
            }
            approved_snapshots = []
            for subject_id in subject_ids:
                approved_snapshots.extend(
                    [
                        snap
                        for snap in wishlist_statuses_by_term_subject.get(
                            (row_academic_year, row_semester, subject_id),
                            [],
                        )
                        if str(snap.get("status") or "").strip() == SubjectRegistrationWishlist.STATUS_APPROVED
                    ]
                )
            approved_at = None
            if approved_snapshots:
                approved_times = [snap.get("confirmed_at") for snap in approved_snapshots if snap.get("confirmed_at")]
                approved_at = max(approved_times) if approved_times else None
            if approved_snapshots and reg.status == SubjectRegistration.STATUS_CONFIRMED:
                workflow_text = "Nguyện vọng -> Đã mở lớp -> Đã đăng ký chính thức"
            elif reg.status == SubjectRegistration.STATUS_CONFIRMED:
                workflow_text = "Đăng ký chính thức"
            elif reg.status == SubjectRegistration.STATUS_PENDING:
                workflow_text = "Chờ xử lý"
            else:
                workflow_text = reg.get_status_display()
            status_label = "Đã đăng ký chính thức" if reg.status == SubjectRegistration.STATUS_CONFIRMED else reg.get_status_display()
            history_items.append(
                {
                    "id": reg.id,
                    "transaction_code": reg.transaction_code,
                    "created_at_text": timezone.localtime(reg.created_at).strftime("%d/%m/%Y %H:%M"),
                    "academic_year": row_academic_year,
                    "semester": row_semester,
                    "term_label": term_label,
                    "total_subjects": total_subjects,
                    "total_credits": total_credits,
                    "tuition_amount_text": f"{total_fee:,.0f}d".replace(",", "."),
                    "status": reg.status,
                    "status_label": status_label,
                    "workflow_text": workflow_text,
                    "approved_at_text": timezone.localtime(approved_at).strftime("%d/%m/%Y %H:%M") if approved_at else "",
                }
            )

        registrations = [ctx["registration"] for ctx in filtered_contexts]
        if selected_registration_id > 0:
            selected_registration = next((item for item in registrations if item.id == selected_registration_id), None)
        if not selected_registration and registrations:
            selected_registration = registrations[0]

        if selected_registration:
            selected_context = next(
                (ctx for ctx in filtered_contexts if int(ctx["registration"].id) == int(selected_registration.id)),
                None,
            )
            selected_year = str((selected_context or {}).get("academic_year") or "").strip()
            selected_semester = int((selected_context or {}).get("semester") or 0)
            active_items = [
                item
                for item in selected_registration.items.all()
                if item.status == SubjectRegistrationItem.STATUS_ACTIVE
            ]
            for index, item in enumerate(active_items, start=1):
                credits = int(item.section.subject.credits or 0)
                fee = credits * int(selected_registration.tuition_per_credit or 650000)
                subject_id = int(item.section.subject_id or 0)
                approved_subject_snapshots = [
                    snap
                    for snap in wishlist_statuses_by_term_subject.get(
                        (selected_year, selected_semester, subject_id),
                        [],
                    )
                    if str(snap.get("status") or "").strip() == SubjectRegistrationWishlist.STATUS_APPROVED
                ]
                if approved_subject_snapshots:
                    approved_times = [snap.get("confirmed_at") for snap in approved_subject_snapshots if snap.get("confirmed_at")]
                    approved_at = max(approved_times) if approved_times else None
                    transition_text = "Nguyện vọng -> Đã mở lớp -> Đã đăng ký chính thức"
                    approved_at_text = timezone.localtime(approved_at).strftime("%d/%m/%Y %H:%M") if approved_at else ""
                else:
                    transition_text = "Đăng ký chính thức"
                    approved_at_text = ""
                detail_items.append(
                    {
                        "index": index,
                        "subject_code": item.section.subject.subject_code,
                        "subject_name": item.section.subject.subject_name,
                        "class_code": item.section.class_code,
                        "credits": credits,
                        "fee_text": f"{fee:,.0f}d".replace(",", "."),
                        "transition_text": transition_text,
                        "approved_at_text": approved_at_text,
                    }
                )
    return {
        "profile": {
            "full_name": profile.get("full_name") or "Sinh viên",
            "student_code": profile.get("student_code") or "--",
        },
        "filters": {
            "academic_year": academic_year,
            "semester": semester,
            "academic_years": available_academic_years,
            "semesters": available_semesters,
        },
        "history": history_items,
        "selected_registration": {
            "id": selected_registration.id if selected_registration else 0,
            "transaction_code": selected_registration.transaction_code if selected_registration else "",
        },
        "details": detail_items,
    }


def _resolve_registration_action_context(request, section_id=0, item_id=0, create_pending=True):
    payload = _build_subject_registration_payload(request)
    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    if not admin_student:
        return None, None, payload, "Không tìm thấy hồ sơ sinh viên."

    academic_year = str(payload["term"].get("academic_year") or "")
    semester = int(payload["term"].get("semester") or 0)
    if not academic_year or semester <= 0:
        return admin_student, None, payload, "Hiện chưa xác định học kỳ đăng ký phù hợp cho sinh viên."
    if bool((payload.get("summary") or {}).get("registration_closed")):
        closed_reason = str((payload.get("summary") or {}).get("registration_closed_reason") or "").strip()
        return admin_student, None, payload, closed_reason or "Đã chốt đăng ký môn học."

    if create_pending:
        pending_registration = _get_or_create_pending_registration(admin_student, academic_year, semester)
    else:
        pending_registration = _sync_pending_registration_tuition(
            _pending_registration_for_term(admin_student, academic_year, semester)
        )

    if section_id > 0:
        section_info = next((item for item in payload.get("sections", []) if int(item["section_id"]) == section_id), None)
        if not section_info:
            return admin_student, pending_registration, payload, "Lớp học không khả dụng."
    if item_id > 0:
        item_exists = SubjectRegistrationItem.objects.filter(
            id=item_id,
            registration=pending_registration,
            status=SubjectRegistrationItem.STATUS_ACTIVE,
        ).exists()
        if not item_exists:
            return admin_student, pending_registration, payload, "Môn học không tồn tại trong giỏ đăng ký."

    return admin_student, pending_registration, payload, ""


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def subject_registration_dashboard_api(request):
    payload = _build_subject_registration_payload(request)
    response = JsonResponse(payload, json_dumps_params={"ensure_ascii": False})
    response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response["Pragma"] = "no-cache"
    response["Expires"] = "0"
    return response


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def subject_registration_add_api(request):
    section_id_raw = str(request.POST.get("section_id", "")).strip()
    subject_id_raw = str(request.POST.get("subject_id", "")).strip()
    section_id = int(section_id_raw) if section_id_raw.isdigit() else 0
    subject_id = int(subject_id_raw) if subject_id_raw.isdigit() else 0
    if section_id <= 0 and subject_id <= 0:
        return JsonResponse(
            {"error": "Thiếu thông tin môn học hoặc lớp học."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if subject_id > 0 and section_id <= 0:
        student, _, payload, error = _resolve_registration_action_context(request, create_pending=False)
        if error:
            return JsonResponse({"error": error}, status=400, json_dumps_params={"ensure_ascii": False})

        roadmap_payload = _build_study_roadmap_payload(request, independent_term_by_roadmap=True)
        roadmap_term = roadmap_payload.get("term") or {}
        academic_year = str(roadmap_term.get("academic_year") or (payload.get("term") or {}).get("academic_year") or "")
        semester = int(roadmap_term.get("semester") or (payload.get("term") or {}).get("semester") or 0)
        roadmap_course = next(
            (
                item
                for item in (roadmap_payload.get("recommended_courses") or [])
                if int(item.get("subject_id") or 0) == subject_id
            ),
            None,
        )
        if not roadmap_course or not bool(roadmap_course.get("can_add_to_cart")):
            return JsonResponse(
                {"error": "Không thể thêm môn nguyện vọng này vào giỏ."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        subject = Subject.objects.filter(id=subject_id, is_active=True).first()
        if not subject:
            return JsonResponse({"error": "Không tìm thấy môn học."}, status=404, json_dumps_params={"ensure_ascii": False})
        specialization_gate = _resolve_specialization_gate_context(request, admin_student=student)
        if _is_specialization_subject(subject) and not bool(specialization_gate.get("eligible")):
            return JsonResponse(
                {"error": str(specialization_gate.get("message") or "Chưa đủ điều kiện xét chuyên ngành.")},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        already_registered_same_subject = SubjectRegistrationItem.objects.filter(
            registration__student=student,
            registration__academic_year=academic_year,
            registration__semester=semester,
            registration__status__in=[
                SubjectRegistration.STATUS_PENDING,
                SubjectRegistration.STATUS_CONFIRMED,
            ],
            status=SubjectRegistrationItem.STATUS_ACTIVE,
            section__subject_id=subject_id,
        ).exists()
        if already_registered_same_subject:
            return JsonResponse(_build_subject_registration_payload(request), json_dumps_params={"ensure_ascii": False})

        credit_limit_error = _check_registration_credit_limit(
            request,
            student,
            academic_year,
            semester,
            incoming_credits=int(subject.credits or 0),
        )
        if credit_limit_error:
            return JsonResponse({"error": credit_limit_error}, status=400, json_dumps_params={"ensure_ascii": False})

        SubjectRegistrationWishlist.objects.get_or_create(
            student=student,
            subject=subject,
            academic_year=academic_year,
            semester=semester,
            defaults={"status": SubjectRegistrationWishlist.STATUS_CART},
        )
        return JsonResponse(_build_subject_registration_payload(request), json_dumps_params={"ensure_ascii": False})

    student, pending_registration, payload, error = _resolve_registration_action_context(request, section_id=section_id)
    if error and str(error).strip() == "Lớp học không khả dụng." and section_id > 0:
        requested_section = OpenCourseSection.objects.select_related("subject").filter(id=section_id).first()
        if requested_section and requested_section.subject:
            requested_subject_code = str(requested_section.subject.subject_code or "").strip().upper()
            replacement_section_id = 0
            for item in payload.get("sections", []):
                item_subject_code = str(item.get("subject_code") or "").strip().upper()
                if item_subject_code != requested_subject_code:
                    continue
                if bool(item.get("can_add")):
                    replacement_section_id = int(item.get("section_id") or 0)
                    break
                if replacement_section_id <= 0:
                    replacement_section_id = int(item.get("section_id") or 0)
            if replacement_section_id > 0 and replacement_section_id != section_id:
                section_id = replacement_section_id
                student, pending_registration, payload, error = _resolve_registration_action_context(
                    request,
                    section_id=section_id,
                )
    if error:
        return JsonResponse({"error": error}, status=400, json_dumps_params={"ensure_ascii": False})

    section_info = next((item for item in payload.get("sections", []) if int(item["section_id"]) == section_id), None)
    if not section_info or not section_info.get("can_add"):
        return JsonResponse({"error": "Không thể thêm môn học này vào giỏ."}, status=400, json_dumps_params={"ensure_ascii": False})

    section = OpenCourseSection.objects.filter(id=section_id).first()
    if not section:
        return JsonResponse({"error": "Không tìm thấy lớp học."}, status=404, json_dumps_params={"ensure_ascii": False})
    specialization_gate = _resolve_specialization_gate_context(request, admin_student=student)
    if _is_specialization_subject(getattr(section, "subject", None)) and not bool(specialization_gate.get("eligible")):
        return JsonResponse(
            {"error": str(specialization_gate.get("message") or "Chưa đủ điều kiện xét chuyên ngành.")},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    academic_year = str((payload.get("term") or {}).get("academic_year") or "")
    semester = int((payload.get("term") or {}).get("semester") or 0)
    already_registered_same_subject = SubjectRegistrationItem.objects.filter(
        registration__student=student,
        registration__academic_year=academic_year,
        registration__semester=semester,
        registration__status__in=[
            SubjectRegistration.STATUS_PENDING,
            SubjectRegistration.STATUS_CONFIRMED,
        ],
        status=SubjectRegistrationItem.STATUS_ACTIVE,
        section__subject_id=section.subject_id,
    ).exists()
    if already_registered_same_subject:
        return JsonResponse(_build_subject_registration_payload(request), json_dumps_params={"ensure_ascii": False})

    credit_limit_error = _check_registration_credit_limit(
        request,
        student,
        academic_year,
        semester,
        incoming_credits=int(section.subject.credits or 0),
    )
    if credit_limit_error:
        return JsonResponse({"error": credit_limit_error}, status=400, json_dumps_params={"ensure_ascii": False})

    if academic_year and semester > 0:
        SubjectRegistrationWishlist.objects.filter(
            student=student,
            subject_id=section.subject_id,
            academic_year=academic_year,
            semester=semester,
        ).delete()

    SubjectRegistrationItem.objects.get_or_create(
        registration=pending_registration,
        section=section,
        defaults={"status": SubjectRegistrationItem.STATUS_ACTIVE},
    )
    return JsonResponse(_build_subject_registration_payload(request), json_dumps_params={"ensure_ascii": False})


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def subject_registration_remove_api(request):
    item_id_raw = str(request.POST.get("item_id", "")).strip()
    if item_id_raw.startswith("wishlist:"):
        wishlist_id_raw = item_id_raw.split(":", 1)[1].strip()
        wishlist_id = int(wishlist_id_raw) if wishlist_id_raw.isdigit() else 0
        if wishlist_id <= 0:
            return JsonResponse({"error": "Thiếu thông tin môn cần xóa."}, status=400, json_dumps_params={"ensure_ascii": False})

        student, _, payload, error = _resolve_registration_action_context(request, create_pending=False)
        if error:
            return JsonResponse({"error": error}, status=400, json_dumps_params={"ensure_ascii": False})

        academic_year = str((payload.get("term") or {}).get("academic_year") or "")
        semester = int((payload.get("term") or {}).get("semester") or 0)
        SubjectRegistrationWishlist.objects.filter(
            id=wishlist_id,
            student=student,
            academic_year=academic_year,
            semester=semester,
            status=SubjectRegistrationWishlist.STATUS_CART,
        ).delete()
        return JsonResponse(_build_subject_registration_payload(request), json_dumps_params={"ensure_ascii": False})

    item_id = int(item_id_raw) if item_id_raw.isdigit() else 0
    if item_id <= 0:
        return JsonResponse({"error": "Thiếu thông tin môn cần xóa."}, status=400, json_dumps_params={"ensure_ascii": False})

    _, pending_registration, _, error = _resolve_registration_action_context(request, item_id=item_id)
    if error:
        return JsonResponse({"error": error}, status=400, json_dumps_params={"ensure_ascii": False})

    SubjectRegistrationItem.objects.filter(
        id=item_id,
        registration=pending_registration,
        status=SubjectRegistrationItem.STATUS_ACTIVE,
    ).delete()
    return JsonResponse(_build_subject_registration_payload(request), json_dumps_params={"ensure_ascii": False})


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def subject_registration_cancel_api(request):
    item_id_raw = str(request.POST.get("item_id", "")).strip()
    profile = _resolve_student_profile(request)
    student = profile.get("admin_student")
    if not student:
        return JsonResponse({"error": "Không tìm thấy hồ sơ sinh viên."}, status=400, json_dumps_params={"ensure_ascii": False})

    program = _resolve_student_program(profile)
    current_academic_year, current_semester = _resolve_subject_registration_term(
        profile=profile,
        admin_student=student,
        program=program,
    )
    if not current_academic_year or int(current_semester or 0) <= 0:
        return JsonResponse(
            {"error": "Hiện chưa xác định học kỳ đăng ký phù hợp cho sinh viên."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    registration_limit_context = _resolve_registration_limit_context(
        program,
        current_academic_year,
        current_semester,
        profile=profile,
    )
    deadline_ctx = _registration_deadline_context()
    is_registration_closed = bool(deadline_ctx.get("is_closed") or registration_limit_context.get("registration_closed"))
    if is_registration_closed:
        close_reason = (
            "Đã chốt đăng ký bởi phòng đào tạo."
            if bool(registration_limit_context.get("registration_closed"))
            else "Đã quá hạn đăng ký môn học."
        )
        return JsonResponse({"error": close_reason}, status=400, json_dumps_params={"ensure_ascii": False})

    if item_id_raw.startswith("wishlist:"):
        wishlist_id_raw = item_id_raw.split(":", 1)[1].strip()
        wishlist_id = int(wishlist_id_raw) if wishlist_id_raw.isdigit() else 0
        if wishlist_id <= 0:
            return JsonResponse({"error": "Thiếu thông tin môn cần hủy."}, status=400, json_dumps_params={"ensure_ascii": False})

        SubjectRegistrationWishlist.objects.filter(
            id=wishlist_id,
            student=student,
            academic_year=current_academic_year,
            semester=current_semester,
            status__in=[
                SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
                SubjectRegistrationWishlist.STATUS_APPROVED,
                SubjectRegistrationWishlist.STATUS_REJECTED,
            ],
        ).delete()
        return JsonResponse(_build_subject_registration_payload(request), json_dumps_params={"ensure_ascii": False})

    item_id = int(item_id_raw) if item_id_raw.isdigit() else 0
    if item_id <= 0:
        return JsonResponse({"error": "Thiếu thông tin môn cần hủy."}, status=400, json_dumps_params={"ensure_ascii": False})

    with transaction.atomic():
        registration_item = (
            SubjectRegistrationItem.objects.select_for_update()
            .select_related("registration", "section", "section__subject")
            .filter(
                id=item_id,
                status=SubjectRegistrationItem.STATUS_ACTIVE,
                registration__student=student,
                registration__status=SubjectRegistration.STATUS_CONFIRMED,
            )
            .first()
        )
        if not registration_item:
            return JsonResponse(
                {"error": "Không tìm thấy môn đã đăng ký để hủy."},
                status=404,
                json_dumps_params={"ensure_ascii": False},
            )

        registration = registration_item.registration
        registration_year = _normalize_academic_year(registration.academic_year)
        if (
            registration_year != _normalize_academic_year(current_academic_year)
            or int(registration.semester or 0) != int(current_semester)
        ):
            return JsonResponse(
                {"error": "Chỉ được hủy môn trong học kỳ đăng ký hiện tại."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        has_started = ScoreRecord.objects.filter(section_id=registration_item.section_id).filter(
            Q(process_score__isnull=False) | Q(final_exam_score__isnull=False)
        ).exists()
        if has_started:
            return JsonResponse(
                {"error": "Lớp học phần đã bắt đầu hoặc đã có điểm, không thể hủy."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

        section = OpenCourseSection.objects.select_for_update().filter(id=registration_item.section_id).first()
        registration_item.status = SubjectRegistrationItem.STATUS_DROPPED
        registration_item.save(update_fields=["status", "updated_at"])

        if section:
            section.enrolled_count = max(int(section.enrolled_count or 0) - 1, 0)
            section.save(update_fields=["enrolled_count", "updated_at"])

        ScoreRecord.objects.filter(
            student=student,
            section_id=registration_item.section_id,
        ).delete()

        has_active_items = SubjectRegistrationItem.objects.filter(
            registration=registration,
            status=SubjectRegistrationItem.STATUS_ACTIVE,
        ).exists()
        if not has_active_items and registration.status != SubjectRegistration.STATUS_CANCELLED:
            registration.status = SubjectRegistration.STATUS_CANCELLED
            registration.save(update_fields=["status", "updated_at"])

    return JsonResponse(_build_subject_registration_payload(request), json_dumps_params={"ensure_ascii": False})


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def subject_registration_confirm_api(request):
    student, pending_registration, payload, error = _resolve_registration_action_context(
        request,
        create_pending=False,
    )
    if error:
        return JsonResponse({"error": error}, status=400, json_dumps_params={"ensure_ascii": False})

    term = payload.get("term") or {}
    academic_year = str(term.get("academic_year") or "")
    semester = int(term.get("semester") or 0)

    active_items = []
    if pending_registration:
        active_items = list(
            SubjectRegistrationItem.objects.filter(
                registration=pending_registration,
                status=SubjectRegistrationItem.STATUS_ACTIVE,
            ).select_related("section", "section__subject")
        )
    wishlist_cart_items = []
    if academic_year and semester > 0:
        wishlist_cart_items = list(
            SubjectRegistrationWishlist.objects.filter(
                student=student,
                academic_year=academic_year,
                semester=semester,
                status=SubjectRegistrationWishlist.STATUS_CART,
            ).select_related("subject")
        )
    specialization_gate = _resolve_specialization_gate_context(request, admin_student=student)
    if (
        wishlist_cart_items
        and not bool(specialization_gate.get("eligible"))
        and any(_is_specialization_subject(getattr(item, "subject", None)) for item in wishlist_cart_items)
    ):
        return JsonResponse(
            {"error": str(specialization_gate.get("message") or "Chưa đủ điều kiện xét chuyên ngành.")},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if not active_items and not wishlist_cart_items:
        return JsonResponse({"error": "Giỏ đăng ký đang trống."}, status=400, json_dumps_params={"ensure_ascii": False})

    confirmed_credits = int(
        (_resolve_registration_credit_totals(student, academic_year, semester) or {}).get("confirmed_credits") or 0
    )
    is_supplement_registration = confirmed_credits > 0
    pending_credits = sum(int(item.section.subject.credits or 0) for item in active_items)
    profile = _resolve_student_profile(request)
    program = _resolve_student_program(profile)
    min_credits = _resolve_registration_min_credits(program, academic_year, semester, profile=profile)
    if (not is_supplement_registration) and pending_credits < min_credits:
        return JsonResponse(
            {"error": f"Số tín chỉ đăng ký tối thiểu là {min_credits}."},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    if active_items:
        section_map = {int(item["section_id"]): item for item in payload.get("sections", [])}
        invalid_item = next(
            (
                item
                for item in active_items
                if int(item.section_id) not in section_map
                or (
                    int(section_map[int(item.section_id)].get("capacity_left", 0)) <= 0
                    and not bool(section_map[int(item.section_id)].get("already_selected"))
                )
            ),
            None,
        )
        if invalid_item:
            invalid_section = section_map.get(int(invalid_item.section_id)) or {}
            error = f"Môn {invalid_item.section.subject.subject_name} không còn đủ điều kiện để đăng ký."
            return JsonResponse(
                {"error": error},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )
        max_credits = max(
            int(_resolve_registration_max_credits(program, academic_year, semester, profile=profile) or 0),
            1,
        )
        total_credits = confirmed_credits + pending_credits
        if total_credits > max_credits:
            return JsonResponse(
                {"error": f"Vượt giới hạn {max_credits} tín chỉ."},
                status=400,
                json_dumps_params={"ensure_ascii": False},
            )

    with transaction.atomic():
        for item in active_items:
            record, created = ScoreRecord.objects.get_or_create(
                student=student,
                section=item.section,
                defaults={"process_score": None, "final_exam_score": None},
            )
            if created:
                item.section.enrolled_count = int(item.section.enrolled_count or 0) + 1
                item.section.save(update_fields=["enrolled_count", "updated_at"])
            elif record.process_score is not None or record.final_exam_score is not None:
                return JsonResponse(
                    {"error": f"Môn {item.section.subject.subject_name} đã có điểm, không thể đăng ký lại."},
                    status=400,
                    json_dumps_params={"ensure_ascii": False},
                )

        if pending_registration and active_items:
            pending_registration.status = SubjectRegistration.STATUS_CONFIRMED
            pending_registration.confirmed_at = timezone.now()
            pending_registration.save(update_fields=["status", "confirmed_at", "updated_at"])

        if wishlist_cart_items:
            now = timezone.now()
            SubjectRegistrationWishlist.objects.filter(
                id__in=[int(item.id) for item in wishlist_cart_items],
                status=SubjectRegistrationWishlist.STATUS_CART,
            ).update(
                status=SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
                confirmed_at=now,
                updated_at=now,
            )

    return JsonResponse(_build_subject_registration_payload(request), json_dumps_params={"ensure_ascii": False})


@require_http_methods(["GET"])
@login_required(login_url="webs:signin")
def enrollment_history_dashboard_api(request):
    payload = _build_enrollment_history_payload(request)
    return JsonResponse(payload, json_dumps_params={"ensure_ascii": False})


@login_required(login_url="webs:signin")
def subject_registration(request):
    payload = _build_subject_registration_payload(request)
    term = payload.get("term") or {}
    semester_value = int(term.get("semester") or 0)
    academic_year_value = str(term.get("academic_year") or "").strip()
    # Chỉ chuẩn hóa chuỗi hiển thị năm học cho UI, không can thiệp dữ liệu nghiệp vụ gốc.
    academic_year_display = academic_year_value
    academic_year_match = re.search(r"(20\d{2})\s*[-–—]\s*(20\d{2})", academic_year_value)
    if academic_year_match:
        start_year = int(academic_year_match.group(1))
        end_year = int(academic_year_match.group(2))
        if end_year == start_year + 1:
            academic_year_display = f"{start_year}-{end_year}"
    return render(
        request,
        "student/subject-registration/subject-registration.html",
        {
            "student_name": payload["profile"]["full_name"],
            "student_code": payload["profile"]["student_code"],
            "subject_registration_semester_label": (
                f"Học kỳ {semester_value}" if semester_value > 0 else "Chưa có học kỳ mở"
            ),
            "subject_registration_academic_year_label": (
                f"Năm học: {academic_year_display}" if academic_year_display else "Năm học: --"
            ),
        },
    )


def _resolve_active_major_selection_period(class_name=""):
    current_academic_year, current_semester = _resolve_current_registration_term()
    normalized_class_name = str(class_name or "").strip().upper()
    if not normalized_class_name:
        return None, current_academic_year, int(current_semester or 0)

    class_name_q = _build_class_name_q(class_name=normalized_class_name, student_code="", field_name="class_name")
    period_qs = MajorSelectionPeriod.objects.filter(class_name_q) if class_name_q else MajorSelectionPeriod.objects.none()
    if not period_qs.exists():
        return None, current_academic_year, int(current_semester or 0)

    normalized_current_year = _normalize_academic_year(current_academic_year)
    current_term_key = _term_sort_key(normalized_current_year, int(current_semester or 0))

    period_candidates = list(period_qs.order_by("-updated_at", "-id"))
    open_candidates = [
        item
        for item in period_candidates
        if str(getattr(item, "status", "") or "").strip().lower() == MajorSelectionPeriod.STATUS_OPEN
    ]

    def _period_distance(item):
        item_year = _normalize_academic_year(getattr(item, "academic_year", ""))
        item_semester = int(getattr(item, "semester", 0) or 0)
        item_key = _term_sort_key(item_year, item_semester)
        if not current_term_key:
            return 0
        item_score = int(item_key[0]) * 10 + int(item_key[2])
        current_score = int(current_term_key[0]) * 10 + int(current_term_key[2])
        return abs(item_score - current_score)

    if open_candidates:
        period = sorted(open_candidates, key=lambda item: (_period_distance(item), -int(getattr(item, "id", 0) or 0)))[0]
    else:
        period = sorted(period_candidates, key=lambda item: (_period_distance(item), -int(getattr(item, "id", 0) or 0)))[0]

    if period:
        current_academic_year = str(period.academic_year or "").strip()
        current_semester = int(period.semester or 0)
    return period, current_academic_year, int(current_semester or 0)


def _is_major_orientation_submission_open(period):
    if not period:
        return False, "period_missing"

    period_status = str(getattr(period, "status", "") or "").strip().lower()
    if period_status != MajorSelectionPeriod.STATUS_OPEN:
        return False, "period_not_open"

    open_dt = getattr(period, "registration_open_at", None)
    close_dt = getattr(period, "registration_close_at", None)
    if not open_dt or not close_dt:
        return False, "period_time_missing"

    now_local = timezone.localtime()
    open_local = timezone.localtime(open_dt) if timezone.is_aware(open_dt) else open_dt
    close_local = timezone.localtime(close_dt) if timezone.is_aware(close_dt) else close_dt

    if now_local < open_local:
        return False, "period_not_started"
    if now_local > close_local:
        return False, "period_closed"
    return True, ""


def _major_orientation_submit_error_message(error_key):
    error_map = {
        "period_missing": "Chưa có cấu hình đợt xét chuyên ngành.",
        "period_not_open": "Đợt xét hiện không ở trạng thái mở đăng ký.",
        "period_time_missing": "Đợt xét chưa cấu hình đủ thời gian mở/đóng đăng ký.",
        "period_not_started": "Đợt xét chưa đến thời gian mở đăng ký.",
        "period_closed": "Đợt xét đã hết thời gian chỉnh sửa nguyện vọng.",
        "student_missing": "Không tìm thấy hồ sơ sinh viên để đăng ký nguyện vọng.",
        "not_eligible": "Bạn chưa đủ điều kiện để đăng ký nguyện vọng chuyên ngành.",
        "preference_1_required": "Nguyện vọng 1 là bắt buộc.",
        "preference_2_required": "Nguyện vọng 2 là bắt buộc theo cấu hình hiện tại.",
        "preference_duplicate": "Nguyện vọng 1 và nguyện vọng 2 không được trùng nhau.",
        "invalid_preference": "Nguyện vọng chứa chuyên ngành không hợp lệ.",
    }
    return str(error_map.get(str(error_key or "").strip(), "Không thể lưu đăng ký nguyện vọng.")).strip()


@require_http_methods(["POST"])
@login_required(login_url="webs:signin")
def major_orientation_submit(request):
    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    if not admin_student:
        return redirect(f"{reverse('student:major-orientation')}?pref_error=student_missing")

    active_period, current_academic_year, current_semester = _resolve_active_major_selection_period(
        getattr(admin_student, "class_name", "") if admin_student else profile.get("class_name", "")
    )
    is_open, error_key = _is_major_orientation_submission_open(active_period)
    if not is_open:
        return redirect(f"{reverse('student:major-orientation')}?pref_error={error_key}")

    major_names = list(MAJOR_AI_LABELS)
    if not active_period:
        return redirect(f"{reverse('student:major-orientation')}?pref_error=period_missing")
    min_required_credits = int(getattr(active_period, "min_credits", 0) or 0)
    min_required_gpa = float(getattr(active_period, "min_gpa", 0) or 0)
    max_preferences_allowed = int(getattr(active_period, "max_preferences", 3) or 3)
    if max_preferences_allowed <= 0:
        max_preferences_allowed = 3

    summary = (_build_academic_results_payload(request) or {}).get("summary") or {}
    earned_credits = int(summary.get("earned_credits") or getattr(admin_student, "earned_credits", 0) or 0)
    foundation_metrics = _collect_foundation_gpa_metrics(admin_student)
    # display: dùng cho UI + điều kiện học vụ.
    foundation_gpa_display = foundation_metrics.get("foundation_gpa_display_4")
    foundation_data_ready = bool(foundation_metrics.get("data_ready"))
    gpa_passed = bool(
        foundation_data_ready
        and foundation_gpa_display is not None
        and float(foundation_gpa_display) >= float(min_required_gpa)
    )
    program = _resolve_student_program(profile)
    foundation_phase_progress = _compute_foundation_phase_progress(
        admin_student,
        profile=profile,
        program=program,
        min_elective_credits=int(getattr(program, "min_elective_credits", 0) or 0),
    )
    foundation_phase_passed = bool(foundation_phase_progress.get("passed"))
    is_eligible = bool(earned_credits >= min_required_credits and gpa_passed and foundation_phase_passed)
    if not is_eligible:
        return redirect(f"{reverse('student:major-orientation')}?pref_error=not_eligible")

    preference_1 = str(request.POST.get("preference1", "") or "").strip()
    preference_2 = str(request.POST.get("preference2", "") or "").strip()
    preference_3 = str(request.POST.get("preference3", "") or "").strip()

    required_preferences = 2 if int(max_preferences_allowed) >= 2 else 1
    if not preference_1:
        return redirect(f"{reverse('student:major-orientation')}?pref_error=preference_1_required")
    if required_preferences >= 2 and not preference_2:
        return redirect(f"{reverse('student:major-orientation')}?pref_error=preference_2_required")
    if preference_1 and preference_2 and preference_1 == preference_2:
        return redirect(f"{reverse('student:major-orientation')}?pref_error=preference_duplicate")

    selected_values = [value for value in [preference_1, preference_2, preference_3] if value]
    if any(value not in major_names for value in selected_values):
        return redirect(f"{reverse('student:major-orientation')}?pref_error=invalid_preference")

    if int(max_preferences_allowed) < 2:
        preference_2 = ""
    if int(max_preferences_allowed) < 3:
        preference_3 = ""

    MajorOrientationPreference.objects.update_or_create(
        student=admin_student,
        period=active_period,
        defaults={
            "academic_year": str(current_academic_year or ""),
            "semester": int(current_semester or 0),
            "preference_1": preference_1,
            "preference_2": preference_2,
            "preference_3": preference_3,
            # Sinh viên chỉnh/sửa nguyện vọng thì hồ sơ quay về trạng thái chờ admin duyệt.
            "review_status": MajorOrientationPreference.REVIEW_STATUS_PENDING,
        },
    )
    return redirect(f"{reverse('student:major-orientation')}?pref_saved=1")


@login_required(login_url="webs:signin")
def major_orientation(request):
    profile = _resolve_student_profile(request)
    admin_student = profile.get("admin_student")
    active_period, current_academic_year, current_semester = _resolve_active_major_selection_period(
        getattr(admin_student, "class_name", "") if admin_student else profile.get("class_name", "")
    )

    major_names = list(MAJOR_AI_LABELS)
    viewer_class_name = str(getattr(admin_student, "class_name", "") or "").strip()
    major_key_map = {}
    for name in major_names:
        normalized = unicodedata.normalize("NFKD", str(name or "").strip().lower())
        normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
        normalized = re.sub(r"[^a-z0-9]+", "", normalized)
        major_key_map[normalized] = name

    def _normalize_major_key(value):
        normalized = unicodedata.normalize("NFKD", str(value or "").strip().lower())
        normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
        return re.sub(r"[^a-z0-9]+", "", normalized)

    def _resolve_major_label(raw_major):
        major_key = _normalize_major_key(raw_major)
        if not major_key:
            return ""
        if major_key in major_key_map:
            return str(major_key_map.get(major_key) or "")
        for mapped_key, label in major_key_map.items():
            if major_key in mapped_key or mapped_key in major_key:
                return str(label or "")
        return ""

    period_status = str(getattr(active_period, "status", "") or "").strip().lower()
    ai_debug_enabled = str(request.GET.get("ai_debug", "") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
        "debug",
    }

    has_period_config = bool(active_period is not None)
    min_required_credits = int(getattr(active_period, "min_credits", 0) or 0) if active_period else 0
    min_required_gpa = float(getattr(active_period, "min_gpa", 0) or 0) if active_period else 0.0
    max_preferences_allowed = int(getattr(active_period, "max_preferences", 3) or 3)
    if max_preferences_allowed <= 0:
        max_preferences_allowed = 3

    summary = (_build_academic_results_payload(request) or {}).get("summary") or {}
    earned_credits = int(summary.get("earned_credits") or getattr(admin_student, "earned_credits", 0) or 0)

    # Chuẩn hóa tổng tín chỉ cho major-orientation theo đúng CTĐT lớp/khóa hiện tại,
    # tránh lệch do dữ liệu legacy từ summary hoặc hồ sơ sinh viên.
    required_credits = 0
    profile_major = str(profile.get("major") or "").strip()
    profile_class_name = str(profile.get("class_name") or "").strip()
    profile_class_upper = profile_class_name.upper()
    profile_academic_year = _normalize_academic_year(profile.get("academic_year", ""))
    if profile_major:
        resolved_program = _resolve_student_program(profile)
        if resolved_program and profile_academic_year:
            program_year = _normalize_academic_year(getattr(resolved_program, "academic_year", ""))
            if program_year and program_year != profile_academic_year:
                resolved_program = None

        if resolved_program is None:
            fallback_programs_qs = TrainingProgram.objects.filter(is_published=True, major__iexact=profile_major)
            if profile_academic_year:
                fallback_programs_qs = fallback_programs_qs.filter(academic_year=profile_academic_year)
            fallback_programs = list(fallback_programs_qs.order_by("-updated_at", "-id"))
            if fallback_programs:
                cohort_hints = []
                if profile_class_name:
                    cohort_hints.append(profile_class_name)
                cohort_hints.extend(_extract_cohort_hints(profile.get("student_code", ""), profile_class_name))
                for hint in cohort_hints:
                    hint_text = str(hint or "").strip().lower()
                    if not hint_text:
                        continue
                    matched = next(
                        (
                            item
                            for item in fallback_programs
                            if str(getattr(item, "cohort", "") or "").strip().lower() == hint_text
                        ),
                        None,
                    )
                    if matched is not None:
                        resolved_program = matched
                        break
                if resolved_program is None:
                    resolved_program = fallback_programs[0]

        if resolved_program is not None:
            program_courses_qs = TrainingProgramCourse.objects.filter(program=resolved_program)
            has_program_courses = program_courses_qs.exists()
            resolved_program_cohort = str(getattr(resolved_program, "cohort", "") or "").strip().upper()
            try:
                program_required_credits = int(getattr(resolved_program, "required_credits", 0) or 0)
            except (TypeError, ValueError):
                program_required_credits = 0

            should_ignore_program_required = (
                bool(profile_class_upper)
                and bool(resolved_program_cohort)
                and resolved_program_cohort != profile_class_upper
                and not has_program_courses
            )

            if not should_ignore_program_required and program_required_credits > 0:
                required_credits = program_required_credits
            elif has_program_courses:
                unique_subject_credits = {}
                for row in program_courses_qs.values("subject_id", "subject__credits"):
                    subject_id = int(row.get("subject_id") or 0)
                    if subject_id <= 0 or subject_id in unique_subject_credits:
                        continue
                    unique_subject_credits[subject_id] = int(row.get("subject__credits") or 0)
                required_credits = int(sum(unique_subject_credits.values()) or 0)

    if required_credits <= 0 and profile_class_name:
        class_program_q = _build_class_name_q(
            class_name=profile_class_name,
            student_code=profile.get("student_code", ""),
            field_name="cohort",
        )
        class_programs_qs = TrainingProgram.objects.filter(is_published=True)
        if class_program_q:
            class_programs_qs = class_programs_qs.filter(class_program_q)
        if profile_academic_year:
            class_programs_qs = class_programs_qs.filter(academic_year=profile_academic_year)
        class_program = class_programs_qs.order_by("-updated_at", "-id").first()
        if class_program is not None:
            try:
                class_required_credits = int(getattr(class_program, "required_credits", 0) or 0)
            except (TypeError, ValueError):
                class_required_credits = 0
            if class_required_credits > 0:
                required_credits = class_required_credits

    if required_credits <= 0:
        required_credits = int(summary.get("required_credits") or getattr(admin_student, "required_credits", 0) or 0)
    if required_credits <= 0:
        required_credits = 163
    foundation_metrics = _collect_foundation_gpa_metrics(admin_student)
    foundation_scored_subject_count = int(foundation_metrics.get("valid_foundation_subject_count") or 0)
    foundation_scored_credits = int(foundation_metrics.get("foundation_scored_credits") or 0)
    foundation_passed_credits = int(foundation_metrics.get("foundation_passed_credits") or 0)
    # display: dùng cho UI + điều kiện học vụ.
    foundation_gpa_display = foundation_metrics.get("foundation_gpa_display_4")
    # raw: dùng cho AI scoring để giữ độ phân giải.
    foundation_gpa_raw = foundation_metrics.get("foundation_gpa_raw_4")
    foundation_data_ready = bool(foundation_metrics.get("data_ready"))

    program = _resolve_student_program(profile)
    foundation_phase_progress = _compute_foundation_phase_progress(
        admin_student,
        profile=profile,
        program=program,
        min_elective_credits=int(getattr(program, "min_elective_credits", 0) or 0),
    )
    foundation_passed = bool(foundation_phase_progress.get("passed"))
    if (not has_period_config) or (not foundation_data_ready) or foundation_gpa_display is None:
        foundation_gpa_status = "no_data"
    elif float(foundation_gpa_display) >= float(min_required_gpa):
        foundation_gpa_status = "ok_pass"
    else:
        foundation_gpa_status = "ok_fail"
    foundation_gpa_passed = foundation_gpa_status == "ok_pass"

    eligibility_checks = {
        "min_credits": {
            "label": f"Tín chỉ tích lũy tối thiểu {min_required_credits}" if has_period_config else "Tín chỉ tích lũy tối thiểu --",
            "passed": bool(has_period_config and earned_credits >= min_required_credits),
            "value": earned_credits,
        },
        "min_gpa": {
            "label": f"GPA tối thiểu {min_required_gpa:.2f}" if has_period_config else "GPA tối thiểu --",
            "passed": bool(has_period_config and foundation_gpa_passed),
            "value": (f"{foundation_gpa_display:.2f}" if foundation_gpa_display is not None else "--"),
            "status": foundation_gpa_status,
        },
        "foundation_phase": {
            "label": "Hoàn thành giai đoạn cơ sở ngành",
            "passed": foundation_passed,
            "value": int(foundation_phase_progress.get("completed_credits") or 0),
            "total_required_credits": int(foundation_phase_progress.get("total_required_credits") or 0),
            "progress_percent": min(
                round(
                    (
                        int(foundation_phase_progress.get("completed_credits") or 0)
                        * 100
                        / int(foundation_phase_progress.get("total_required_credits") or 0)
                    ),
                    1,
                ),
                100,
            )
            if int(foundation_phase_progress.get("total_required_credits") or 0) > 0
            else 0,
        },
    }
    is_eligible = bool(has_period_config and all(item.get("passed") for item in eligibility_checks.values()))

    eligibility_cache_by_student_id = {}

    def _is_student_eligible_for_period(student_obj):
        student_id = int(getattr(student_obj, "id", 0) or 0)
        if student_id <= 0:
            return False
        if student_id in eligibility_cache_by_student_id:
            return bool(eligibility_cache_by_student_id[student_id])

        scored_qs = (
            ScoreRecord.objects.filter(student=student_obj)
            .exclude(section__subject__subject_code__iexact="INF0283")
            .select_related("section", "section__subject")
            .order_by("-updated_at", "-id")
        )
        scored_qs = _exclude_auto_generated_score_records(scored_qs)
        scored_qs = _filter_score_records_by_confirmed_registration(scored_qs)
        latest_by_subject = {}
        for record in scored_qs:
            subject_id = int(getattr(record, "section", None).subject_id or 0)
            if subject_id > 0 and subject_id not in latest_by_subject:
                latest_by_subject[subject_id] = record

        earned_credits_value = 0
        for record in latest_by_subject.values():
            final_10 = _score_total(record.process_score, record.final_exam_score)
            if final_10 is None or float(final_10) < 4:
                continue
            earned_credits_value += int(getattr(record.section.subject, "credits", 0) or 0)

        foundation_metrics_student = _collect_foundation_gpa_metrics(student_obj)
        foundation_gpa_display_student = foundation_metrics_student.get("foundation_gpa_display_4")
        foundation_data_ready_student = bool(foundation_metrics_student.get("data_ready"))
        gpa_passed_student = bool(
            has_period_config
            and min_required_gpa > 0
            and foundation_data_ready_student
            and foundation_gpa_display_student is not None
            and float(foundation_gpa_display_student) >= float(min_required_gpa)
        )
        student_profile = _build_profile_from_admin_student(student_obj)
        student_program = _resolve_student_program(student_profile)
        foundation_phase_progress_student = _compute_foundation_phase_progress(
            student_obj,
            profile=student_profile,
            program=student_program,
            min_elective_credits=int(getattr(student_program, "min_elective_credits", 0) or 0),
        )
        foundation_phase_passed_student = bool(foundation_phase_progress_student.get("passed"))
        eligible_value = bool(
            has_period_config
            and earned_credits_value >= min_required_credits
            and gpa_passed_student
            and foundation_phase_passed_student
        )
        eligibility_cache_by_student_id[student_id] = eligible_value
        return eligible_value

    quota_by_major = {name: 0 for name in major_names}
    if active_period and is_eligible:
        for quota_row in MajorSelectionQuota.objects.filter(period=active_period).only("major_name", "quota"):
            label = _resolve_major_label(quota_row.major_name)
            if label:
                quota_by_major[label] = int(quota_row.quota or 0)

    registered_counter = Counter()
    student_preferences_counter = Counter()
    has_preference_data = False
    if active_period and is_eligible:
        preference_qs = MajorOrientationPreference.objects.filter(period=active_period).select_related("student").only(
            "student_id",
            "student__id",
            "student__class_name",
            "preference_1",
            "preference_2",
            "preference_3",
        )
        if viewer_class_name:
            preference_qs = preference_qs.filter(student__class_name__iexact=viewer_class_name)
        for pref in preference_qs:
            pref_student = getattr(pref, "student", None)
            if pref_student is None or not _is_student_eligible_for_period(pref_student):
                continue
            nv1_label = _resolve_major_label(getattr(pref, "preference_1", ""))
            if nv1_label:
                # Chỉ tiêu cạnh tranh ưu tiên theo NV1 của đợt xét chuyên ngành hiện hành.
                registered_counter[nv1_label] += 1
                has_preference_data = True
            if admin_student and int(getattr(pref, "student_id", 0) or 0) == int(admin_student.id):
                for raw_major in [
                    getattr(pref, "preference_1", ""),
                    getattr(pref, "preference_2", ""),
                    getattr(pref, "preference_3", ""),
                ]:
                    major_label = _resolve_major_label(raw_major)
                    if major_label:
                        student_preferences_counter[major_label] += 1

    if is_eligible and (not has_preference_data) and current_academic_year and int(current_semester or 0) > 0:
        # Fallback legacy: hệ cũ chưa có dữ liệu đăng ký chuyên ngành thì đọc tạm từ wishlist theo kỳ hiện tại.
        wishlist_qs = SubjectRegistrationWishlist.objects.select_related("subject").filter(
            academic_year=current_academic_year,
            semester=int(current_semester),
            status__in=[
                SubjectRegistrationWishlist.STATUS_PENDING_REVIEW,
                SubjectRegistrationWishlist.STATUS_APPROVED,
                SubjectRegistrationWishlist.STATUS_REJECTED,
            ],
        )
        if viewer_class_name:
            wishlist_qs = wishlist_qs.filter(student__class_name__iexact=viewer_class_name)
        for wishlist in wishlist_qs:
            wishlist_student = getattr(wishlist, "student", None)
            if wishlist_student is None or not _is_student_eligible_for_period(wishlist_student):
                continue
            major_label = _resolve_major_label(getattr(wishlist.subject, "major", ""))
            if not major_label:
                continue
            registered_counter[major_label] += 1
            if admin_student and int(getattr(wishlist, "student_id", 0) or 0) == int(admin_student.id):
                student_preferences_counter[major_label] += 1

    major_capacities = []
    for major_label in major_names:
        quota_value = int(quota_by_major.get(major_label) or 0)
        registered_value = int(registered_counter.get(major_label) or 0)
        ratio = (registered_value / quota_value) if quota_value > 0 else 0
        if quota_value <= 0:
            competition_label = "Chưa cấu hình"
            badge_class = "bg-slate-100 text-slate-700 dark:bg-slate-700/50 dark:text-slate-200"
        elif ratio >= 1:
            competition_label = "Cao"
            badge_class = "bg-rose-100 text-rose-700 dark:bg-rose-900/30 dark:text-rose-300"
        elif ratio >= 0.8:
            competition_label = "Trung bình"
            badge_class = "bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-300"
        else:
            competition_label = "Thấp"
            badge_class = "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/30 dark:text-emerald-300"
        major_capacities.append(
            {
                "major": major_label,
                "quota": quota_value,
                "registered": registered_value,
                "competition_percent": round(ratio * 100, 1) if quota_value > 0 else 0,
                "competition_ratio": round(ratio, 2) if quota_value > 0 else 0,
                "competition_ratio_display": f"{ratio:.2f}".replace(".", ",") if quota_value > 0 else "--",
                "competition_label": competition_label,
                "competition_badge_class": badge_class,
            }
        )
    ai_payload = build_major_ai_recommendations(
        student=admin_student,
        score_total_func=_score_total,
        foundation_data_ready=foundation_data_ready,
        debug_mode=ai_debug_enabled,
    )
    ai_recommendation_cards = list(ai_payload.get("cards") or [])
    ai_status_text = str(ai_payload.get("status_text") or NO_DATA_LABEL)
    ai_debug_info = dict(ai_payload.get("debug") or {}) if ai_debug_enabled else {}
    if ai_debug_enabled:
        ai_debug_info["foundation_pipeline"] = {
            "catalog_count": int(foundation_metrics.get("foundation_subject_catalog_count") or 0),
            "score_records": int(foundation_metrics.get("total_score_records") or 0),
            "unique_subject_records": int(foundation_metrics.get("unique_foundation_subject_records") or 0),
            "valid_subjects": int(foundation_metrics.get("valid_foundation_subject_count") or 0),
            "scored_credits": int(foundation_metrics.get("foundation_scored_credits") or 0),
            "passed_credits": int(foundation_metrics.get("foundation_passed_credits") or 0),
            "avg_score10": (
                round(float(foundation_metrics.get("foundation_avg_score10") or 0), 4)
                if foundation_metrics.get("foundation_avg_score10") is not None
                else None
            ),
            "foundation_gpa_display_4": (
                round(float(foundation_metrics.get("foundation_gpa_display_4") or 0), 4)
                if foundation_metrics.get("foundation_gpa_display_4") is not None
                else None
            ),
            "foundation_gpa_raw_4": (
                round(float(foundation_metrics.get("foundation_gpa_raw_4") or 0), 4)
                if foundation_metrics.get("foundation_gpa_raw_4") is not None
                else None
            ),
            "data_ready": bool(foundation_metrics.get("data_ready")),
            "data_state": str(foundation_metrics.get("data_state") or "no_data"),
            "excluded_reason_counts": dict(foundation_metrics.get("excluded_reason_counts") or {}),
            "excluded_subjects": list(foundation_metrics.get("excluded_subjects") or []),
            "edge_case_flags": {
                "case_a_no_valid_foundation_subject": int(foundation_scored_subject_count) == 0,
                "case_b_insufficient_foundation_data": not bool(foundation_metrics.get("data_ready")),
                "case_c_has_retake_replaced": int((foundation_metrics.get("excluded_reason_counts") or {}).get("old_attempt") or 0) > 0,
            },
        }

    saved_preference = None
    if admin_student and active_period:
        saved_preference = (
            MajorOrientationPreference.objects.filter(
                student=admin_student,
                period=active_period,
            )
            .order_by("-updated_at", "-id")
            .first()
        )
    if saved_preference:
        registered_preferences = [
            str(getattr(saved_preference, "preference_1", "") or "").strip(),
            str(getattr(saved_preference, "preference_2", "") or "").strip(),
            str(getattr(saved_preference, "preference_3", "") or "").strip(),
        ]
    else:
        registered_preferences = [name for name, _count in student_preferences_counter.most_common(max_preferences_allowed)]
        while len(registered_preferences) < 3:
            registered_preferences.append("")

    deadline_text = "--"
    timer_title_text = "TRẠNG THÁI ĐĂNG KÝ"
    remaining_time_text = "Chưa mở đăng ký"
    countdown_active = False
    close_at_iso = ""
    open_dt = getattr(active_period, "registration_open_at", None) if active_period else None
    close_dt = getattr(active_period, "registration_close_at", None) if active_period else None
    period_status = str(getattr(active_period, "status", "") or "").strip().lower()
    now_local = timezone.localtime()
    open_local = timezone.localtime(open_dt) if (open_dt and timezone.is_aware(open_dt)) else open_dt
    close_local = timezone.localtime(close_dt) if (close_dt and timezone.is_aware(close_dt)) else close_dt

    if not has_period_config:
        current_status_label = "Chưa có cấu hình đợt xét chuyên ngành"
    elif period_status == MajorSelectionPeriod.STATUS_PUBLISHED:
        current_status_label = "Đã có kết quả"
    elif period_status == MajorSelectionPeriod.STATUS_REVIEWING:
        current_status_label = "Đang xét"
    elif period_status == MajorSelectionPeriod.STATUS_CLOSED:
        current_status_label = "Đã đóng đăng ký"
    elif period_status == MajorSelectionPeriod.STATUS_OPEN:
        if open_local and now_local < open_local:
            current_status_label = "Chưa mở đăng ký"
        elif close_local and now_local > close_local:
            current_status_label = "Đã đóng đăng ký"
        else:
            current_status_label = "Đang mở đăng ký"
    else:
        current_status_label = "Chưa mở đăng ký"

    if close_dt:
        deadline_text = close_local.strftime("%H:%M ngày %d/%m/%Y")
        close_at_iso = close_local.isoformat()

        if period_status == MajorSelectionPeriod.STATUS_PUBLISHED:
            timer_title_text = "TRẠNG THÁI ĐĂNG KÝ"
            remaining_time_text = "Đã có kết quả"
        elif period_status == MajorSelectionPeriod.STATUS_REVIEWING:
            timer_title_text = "TRẠNG THÁI ĐĂNG KÝ"
            remaining_time_text = "Đang xét"
        elif period_status == MajorSelectionPeriod.STATUS_OPEN and open_local and now_local < open_local:
            timer_title_text = "TRẠNG THÁI ĐĂNG KÝ"
            remaining_time_text = "Chưa mở đăng ký"
        elif period_status == MajorSelectionPeriod.STATUS_OPEN and now_local <= close_local:
            timer_title_text = "THỜI GIAN CÒN LẠI"
            delta_seconds = int((close_local - now_local).total_seconds())
            total_minutes = max(delta_seconds, 0) // 60
            days = total_minutes // (24 * 60)
            hours = (total_minutes % (24 * 60)) // 60
            minutes = total_minutes % 60
            remaining_time_text = f"{days} Ngày : {hours:02d} Giờ : {minutes:02d} Phút"
            countdown_active = True
        elif period_status == MajorSelectionPeriod.STATUS_OPEN and now_local > close_local:
            timer_title_text = "TRẠNG THÁI ĐĂNG KÝ"
            remaining_time_text = "Đã kết thúc"
        else:
            timer_title_text = "TRẠNG THÁI ĐĂNG KÝ"
            if period_status == MajorSelectionPeriod.STATUS_CLOSED:
                remaining_time_text = "Đã kết thúc"
            elif period_status == MajorSelectionPeriod.STATUS_DRAFT:
                remaining_time_text = "Chưa mở đăng ký"
            else:
                remaining_time_text = "Chưa mở đăng ký"
    else:
        fallback_deadline = _registration_deadline_context()
        if fallback_deadline.get("deadline_dt"):
            deadline_text = str(fallback_deadline.get("text") or "--")
            remaining_time_text = (
                f"{int(fallback_deadline.get('days') or 0)} Ngày : "
                f"{int(fallback_deadline.get('hours') or 0):02d} Giờ : "
                f"{int(fallback_deadline.get('minutes') or 0):02d} Phút"
            )

    student_major_label = _resolve_major_label(getattr(admin_student, "major", "") if admin_student else "")
    orientation_major = str(student_major_label or "").strip()
    published_major_context = _resolve_student_published_major_context(admin_student)
    final_major_result = str(published_major_context.get("major") or "").strip()
    has_published_major_result = bool(final_major_result)
    apply_post_result_normalization = bool(has_published_major_result)
    can_edit_preferences, _can_edit_error = _is_major_orientation_submission_open(active_period)
    can_edit_preferences = bool((not has_published_major_result) and can_edit_preferences and is_eligible)

    if has_published_major_result:
        current_status_label = "Đã có kết quả phân ngành"
    elif not is_eligible:
        current_status_label = "Chưa đủ điều kiện"
    elif period_status == MajorSelectionPeriod.STATUS_PUBLISHED:
        current_status_label = "Chưa có kết quả xét chính thức"

    if not is_eligible:
        deadline_text = "--"
        timer_title_text = "TRẠNG THÁI ĐĂNG KÝ"
        remaining_time_text = (
            "Chưa có cấu hình đợt xét chuyên ngành"
            if not has_period_config
            else "Chưa đủ điều kiện"
        )
        countdown_active = False
        close_at_iso = ""
    published_at_text = ""
    published_at_dt = None
    if has_published_major_result:
        published_at_dt = published_major_context.get("published_at_dt")
    if not published_at_dt and admin_student:
        snapshot_context_for_time = _resolve_student_latest_published_snapshot_context(admin_student)
        published_at_dt = snapshot_context_for_time.get("published_at_dt")
    if not published_at_dt and has_published_major_result and active_period and getattr(active_period, "updated_at", None):
        published_at_dt = active_period.updated_at
    if published_at_dt:
        published_local = timezone.localtime(published_at_dt)
        published_at_text = published_local.strftime("%d/%m/%Y %H:%M")
    has_submitted_preferences = bool(
        saved_preference
        and any(
            str(value or "").strip()
            for value in [
                getattr(saved_preference, "preference_1", ""),
                getattr(saved_preference, "preference_2", ""),
                getattr(saved_preference, "preference_3", ""),
            ]
        )
    )

    orientation_eligibility_card = {
        "earned_credits": earned_credits,
        "required_credits": min_required_credits if has_period_config else 0,
        "credits_progress_percent": min(round((earned_credits * 100 / min_required_credits), 1), 100)
        if has_period_config and min_required_credits > 0
        else 0,
        "credits_passed": bool(has_period_config and earned_credits >= min_required_credits),
        # UI card hiển thị GPA học vụ theo bậc thang.
        "current_gpa": (round(foundation_gpa_display, 2) if foundation_gpa_display is not None else "--"),
        "min_gpa": round(float(min_required_gpa), 2) if has_period_config else 0.0,
        # Chuẩn hóa hiển thị GPA cơ sở ngành theo dấu chấm, 2 chữ số thập phân (không phụ thuộc locale).
        "current_gpa_display": (f"{float(foundation_gpa_display):.2f}" if foundation_gpa_display is not None else "--"),
        "min_gpa_display": (f"{float(min_required_gpa):.2f}" if has_period_config else "--"),
        "current_gpa_raw_display": (f"{float(foundation_gpa_raw):.3f}" if foundation_gpa_raw is not None else "--"),
        "gpa_progress_percent": min(
            # Progress của điều kiện GPA bám cùng giá trị học vụ (display) để nhất quán pass/fail.
            round((float(foundation_gpa_display) * 100 / float(min_required_gpa)), 1),
            100,
        )
        if (has_period_config and foundation_data_ready and foundation_gpa_display is not None and float(min_required_gpa) > 0)
        else 0,
        "gpa_passed": foundation_gpa_passed,
        "gpa_status": foundation_gpa_status,
        "gpa_has_data": foundation_data_ready,
        "note": (
            "Chưa có cấu hình đợt xét chuyên ngành. Vui lòng liên hệ nhà trường để được cập nhật."
            if not has_period_config
            else
            "Lưu ý: Bạn đã hoàn thành 100% các điều kiện tiên quyết. "
            "Hệ thống đã mở cổng đăng ký ưu tiên cho bạn."
            if is_eligible
            else "Lưu ý: Bạn chưa đáp ứng đầy đủ điều kiện tiên quyết. "
            "Hệ thống sẽ mở cổng đăng ký ngay khi bạn đạt đủ ngưỡng yêu cầu."
        ),
        "config_note": "Điều kiện xét do nhà trường cấu hình.",
    }
    major_capacities_display = major_capacities
    if apply_post_result_normalization:
        # Sau khi có kết quả xét chính thức: giữ số liệu thực tế vế trước nhưng đưa ngưỡng yêu cầu về mặc định.
        orientation_eligibility_card["required_credits"] = 0
        orientation_eligibility_card["min_gpa_display"] = "--"
        # Sau khi công bố kết quả: bảng chỉ tiêu/đăng ký chỉ hiển thị trạng thái mặc định.
        major_capacities_display = [
            {**row, "quota": 0, "registered": 0}
            for row in (major_capacities or [])
        ]

    context = {
        "student_name": profile.get("full_name") or "Sinh viên",
        "student_code": profile.get("student_code") or "--",
        "orientation_status": {
            "current": current_status_label,
            "steps": [
                "Chưa mở đăng ký",
                "Đang mở đăng ký",
                "Đã đóng đăng ký",
                "Đang xét",
                "Đã có kết quả",
            ],
        },
        "ai_data_status": ai_status_text,
        "ai_recommendation_cards": ai_recommendation_cards,
        "ai_debug_info": ai_debug_info,
        "ai_debug_enabled": ai_debug_enabled,
        "major_capacities": major_capacities_display,
        "eligibility_checks": eligibility_checks,
        "is_eligible": is_eligible,
        "orientation_eligibility_card": orientation_eligibility_card,
        "apply_post_result_normalization": apply_post_result_normalization,
        "major_options": major_names,
        "registered_preferences": registered_preferences,
        "major_preference_saved": str(request.GET.get("pref_saved", "")).strip() == "1",
        "major_preference_error": _major_orientation_submit_error_message(
            str(request.GET.get("pref_error", "")).strip()
        )
        if str(request.GET.get("pref_error", "")).strip()
        else "",
        "registration_form_info": {
            "deadline_text": deadline_text,
            "timer_title_text": timer_title_text,
            "remaining_time_text": remaining_time_text,
            "countdown_active": countdown_active,
            "close_at_iso": close_at_iso,
            "description_text": (
                "Đã có kết quả phân ngành chính thức. Phiếu nguyện vọng chuyển sang chế độ chỉ xem."
                if has_published_major_result
                else "Bạn chưa đủ điều kiện đăng ký nguyện vọng chuyên ngành ở thời điểm hiện tại."
                if not is_eligible
                else f"Vui lòng chọn nguyện vọng cẩn thận. Bạn có thể thay đổi nguyện vọng cho đến trước {deadline_text}."
            ),
            "can_edit_preferences": bool(can_edit_preferences),
        },
        "major_selection_status": {
            "has_period": bool(active_period),
            "status_key": period_status,
            "is_open_registration": period_status == MajorSelectionPeriod.STATUS_OPEN,
            "is_closed_or_reviewing": period_status in {MajorSelectionPeriod.STATUS_CLOSED, MajorSelectionPeriod.STATUS_REVIEWING},
            "has_submitted_preferences": has_submitted_preferences,
            "has_published_major_result": has_published_major_result,
        },
        "orientation_major": orientation_major,
        "selection_result": {
            "is_published": bool(has_published_major_result),
            "major": final_major_result,
            "published_at": published_at_text,
            "note": (
                "Kết quả xét chuyên ngành đã được công bố."
                if has_published_major_result
                else "Kết quả xét chuyên ngành sẽ được công bố trước khi bắt đầu năm 3."
            ),
        },
    }
    return render(
        request,
        "student/major-orientation/major-orientation.html",
        context,
    )


@login_required(login_url="webs:signin")
def enrollment_history(request):
    payload = _build_enrollment_history_payload(request)
    return render(
        request,
        "student/subject-registration/enrollment-history.html",
        {
            "student_name": payload["profile"]["full_name"],
            "student_code": payload["profile"]["student_code"],
        },
    )


# =========================================================
for _student_view_name in [
    "home",
    "home_dashboard_api",
    "info",
    "change_pass",
    "edit_p_infor",
    "train_program",
    "train_program_dashboard_api",
    "course_status",
    "course_status_dashboard_api",
    "credits",
    "credits_dashboard_api",
    "term_filter",
    "term_filter_dashboard_api",
    "study_roadmap",
    "study_roadmap_dashboard_api",
    "prerequisites",
    "prerequisites_dashboard_api",
    "study_schedule",
    "study_schedule_dashboard_api",
    "semester_schedule",
    "semester_schedule_dashboard_api",
    "exam_schedule",
    "academic_results",
    "academic_results_dashboard_api",
    "academic_warning",
    "academic_warning_dashboard_api",
    "subject_registration",
    "subject_registration_dashboard_api",
    "subject_registration_add_api",
    "subject_registration_remove_api",
    "subject_registration_cancel_api",
    "subject_registration_confirm_api",
    "major_orientation",
    "enrollment_history",
    "enrollment_history_dashboard_api",
]:
    globals()[_student_view_name] = student_only_view(globals()[_student_view_name])








