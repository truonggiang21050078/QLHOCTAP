from django.urls import path
from . import views

app_name = "student"

urlpatterns = [
    path("", views.home, name="home"),
    path("api/home/dashboard/", views.home_dashboard_api, name="home-dashboard-api"),
    # =========================================================
    path("info/", views.info, name="info"),
   
    path("change-pass/", views.change_pass, name="change-pass"),

    path("edit-p-infor/", views.edit_p_infor, name="edit-p-infor"),
    # =========================================================
    # train_program
    # =========================================================
    path("train-program/", views.train_program, name="train-program"),
    path(
        "train-program/api/dashboard/",
        views.train_program_dashboard_api,
        name="train-program-dashboard-api",
    ),
    # course-status
    path("course-status/", views.course_status, name="course-status"),
    path("course-status/api/dashboard/", views.course_status_dashboard_api, name="course-status-dashboard-api"),
    path("course-status/completed/", views.course_status, {"status": "completed"}, name="completed"),
    path("course-status/studying/", views.course_status, {"status": "studying"}, name="studying"),
    path("course-status/not-started/", views.course_status, {"status": "not_started"}, name="not-started"),
    path("course-status/debt/", views.course_status, {"status": "debt"}, name="debt"),
    # course_status
    path("credits/", views.credits, name="credits"),
    path("credits/api/dashboard/", views.credits_dashboard_api, name="credits-dashboard-api"),
    path("credits/tc1/", views.credits, {"credits": "tc1"}, name="tc1"),
    path("credits/tc2/", views.credits, {"credits": "tc2"}, name="tc2"),
    path("credits/tc3/", views.credits, {"credits": "tc3"}, name="tc3"),
    path("credits/tc4/", views.credits, {"credits": "tc4"}, name="tc4"),
    path("term-filter/", views.term_filter, name="term-filter"),
    path("term-filter/api/dashboard/", views.term_filter_dashboard_api, name="term-filter-dashboard-api"),
    # =========================================================
    path("study-roadmap/", views.study_roadmap, name="study-roadmap"),
    path(
        "study-roadmap/api/dashboard/",
        views.study_roadmap_dashboard_api,
        name="study-roadmap-dashboard-api",
    ),
    # =========================================================
    path("prerequisites/", views.prerequisites, name="prerequisites"),
    path(
        "prerequisites/api/dashboard/",
        views.prerequisites_dashboard_api,
        name="prerequisites-dashboard-api",
    ),
    # =========================================================
    path("study-schedule/", views.study_schedule, name="study-schedule"),
    path("exam-schedule/", views.exam_schedule, name="exam-schedule"),
    path(
        "study-schedule/api/dashboard/",
        views.study_schedule_dashboard_api,
        name="study-schedule-dashboard-api",
    ),
    # =========================================================
    path("academic-results/", views.academic_results, name="academic-results"),
    path(
        "academic-results/api/dashboard/",
        views.academic_results_dashboard_api,
        name="academic-results-dashboard-api",
    ),
    path(
        "academic-results/api/review-request/",
        views.academic_results_review_request_api,
        name="academic-results-review-request-api",
    ),
    # =========================================================
    path("academic-warning/", views.academic_warning, name="academic-warning"),
    path(
        "academic-warning/api/dashboard/",
        views.academic_warning_dashboard_api,
        name="academic-warning-dashboard-api",
    ),
    # =========================================================
    path("subject-registration/", views.subject_registration, name="subject-registration"),
    path("major-orientation/", views.major_orientation, name="major-orientation"),
    path(
        "major-orientation/submit/",
        views.major_orientation_submit,
        name="major-orientation-submit",
    ),
    path(
        "subject-registration/api/dashboard/",
        views.subject_registration_dashboard_api,
        name="subject-registration-dashboard-api",
    ),
    path(
        "subject-registration/api/cart/add/",
        views.subject_registration_add_api,
        name="subject-registration-add-api",
    ),
    path(
        "subject-registration/api/cart/remove/",
        views.subject_registration_remove_api,
        name="subject-registration-remove-api",
    ),
    path(
        "subject-registration/api/registered/cancel/",
        views.subject_registration_cancel_api,
        name="subject-registration-cancel-api",
    ),
    path(
        "subject-registration/api/cart/confirm/",
        views.subject_registration_confirm_api,
        name="subject-registration-confirm-api",
    ),
    # =========================================================
    path("enrollment-history/", views.enrollment_history, name="enrollment-history"),
    path(
        "enrollment-history/api/dashboard/",
        views.enrollment_history_dashboard_api,
        name="enrollment-history-dashboard-api",
    ),
    # =========================================================
    path("semester-schedule/", views.semester_schedule, name="semester-schedule"),
    path(
        "semester-schedule/api/dashboard/",
        views.semester_schedule_dashboard_api,
        name="semester-schedule-dashboard-api",
    ),
]

