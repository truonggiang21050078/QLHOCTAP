from django.urls import path
from . import views

app_name = "adminpanel"

urlpatterns = [
    path("", views.home_admin, name="home-admin"),
    # =========================================================
    path("info/", views.info, name="info"),
   
    path("change-pass/", views.change_pass, name="change-pass"),
 
    path("edit-p-infor/", views.edit_p_infor, name="edit-p-infor"),
    # =========================================================
    path("training-management/", views.training_management, name="training-management"),
    path(
        "training-management/api/programs/",
        views.training_programs_api,
        name="training-programs-api",
    ),
    path(
        "training-management/api/programs/<int:program_id>/courses/",
        views.training_program_courses_api,
        name="training-program-courses-api",
    ),
    path(
        "training-management/api/programs/<int:program_id>/elective-groups/",
        views.training_program_elective_groups_api,
        name="training-program-elective-groups-api",
    ),
    path(
        "training-management/api/programs/<int:program_id>/mandatory-groups/",
        views.training_program_mandatory_groups_api,
        name="training-program-mandatory-groups-api",
    ),
    path(
        "training-management/api/programs/<int:program_id>/",
        views.training_program_detail_api,
        name="training-program-detail-api",
    ),
    path(
        "training-management/api/program-courses/<int:program_course_id>/",
        views.training_program_course_detail_api,
        name="training-program-course-detail-api",
    ),
    path(
        "training-management/api/elective-groups/<int:group_id>/",
        views.training_program_elective_group_detail_api,
        name="training-program-elective-group-detail-api",
    ),
    path(
        "training-management/api/mandatory-groups/<int:group_id>/",
        views.training_program_mandatory_group_detail_api,
        name="training-program-mandatory-group-detail-api",
    ),
    path(
        "training-management/api/programs/<int:program_id>/publish/",
        views.training_program_publish_api,
        name="training-program-publish-api",
    ),

    path("update-history/", views.update_history, name="update-history"),
    # =========================================================
    path("subject-management/", views.subject_management, name="subject-management"),
    path("subject-management/api/subjects/", views.subjects_api, name="subjects-api"),
    path(
        "subject-management/api/subjects/import-excel/",
        views.subjects_import_excel_api,
        name="subjects-import-excel-api",
    ),
    path(
        "subject-management/api/subjects/<int:subject_id>/",
        views.subject_detail_api,
        name="subject-detail-api",
    ),
    # =========================================================
    path("student-management/", views.student_management, name="student-management"),
    path("student-management/api/students/", views.students_api, name="students-api"),
    path(
        "student-management/api/students/import-excel/",
        views.students_import_excel_api,
        name="students-import-excel-api",
    ),
    path(
        "student-management/api/students/<int:student_id>/",
        views.student_detail_api,
        name="student-detail-api",
    ),
    # =========================================================
    path("general/", views.general, name="general"),
    path("general/api/settings/", views.general_settings_api, name="general-settings-api"),
    path("session/keepalive/", views.session_keepalive_api, name="session-keepalive-api"),
    # =========================================================
    path("schedule-management/", views.schedule_management, name="schedule-management"),
    path(
        "exam-schedule-management/",
        views.exam_schedule_management,
        name="exam-schedule-management",
    ),
    path(
        "exam-schedule-management/api/dashboard/",
        views.exam_schedule_dashboard_api,
        name="exam-schedule-dashboard-api",
    ),
    path(
        "exam-schedule-management/api/save/",
        views.exam_schedule_save_api,
        name="exam-schedule-save-api",
    ),
    path(
        "exam-schedule-management/api/publish/",
        views.exam_schedule_publish_api,
        name="exam-schedule-publish-api",
    ),
    path(
        "exam-schedule-management/api/delete/",
        views.exam_schedule_delete_api,
        name="exam-schedule-delete-api",
    ),
    path(
        "schedule-management/update-history/",
        views.schedule_update_history,
        name="schedule-update-history",
    ),
    path(
        "schedule-management/api/dashboard/",
        views.schedule_dashboard_api,
        name="schedule-dashboard-api",
    ),
    path(
        "schedule-management/api/sessions/save/",
        views.schedule_session_save_api,
        name="schedule-session-save-api",
    ),
    path(
        "schedule-management/api/history/",
        views.schedule_session_history_api,
        name="schedule-session-history-api",
    ),
    path(
        "schedule-management/api/publication/",
        views.schedule_publication_api,
        name="schedule-publication-api",
    ),
    # =========================================================
    path("alert-management/", views.alert_management, name="alert-management"),
    path(
        "alert-management/api/dashboard/",
        views.alert_dashboard_api,
        name="alert-dashboard-api",
    ),
    # =========================================================
    path("score-management/", views.score_management, name="score-management"),
    path(
        "score-management/update-history/",
        views.score_update_history,
        name="score-update-history",
    ),
    path(
        "score-management/api/dashboard/",
        views.score_dashboard_api,
        name="score-dashboard-api",
    ),
    path(
        "score-management/api/records/bulk-save/",
        views.score_records_bulk_save_api,
        name="score-records-bulk-save-api",
    ),
    path(
        "score-management/api/import/template/",
        views.score_import_template_api,
        name="score-import-template-api",
    ),
    path(
        "score-management/api/import/preview/",
        views.score_import_excel_preview_api,
        name="score-import-excel-preview-api",
    ),
    path(
        "score-management/api/import/apply/",
        views.score_import_excel_apply_api,
        name="score-import-excel-apply-api",
    ),
    path(
        "score-management/grade-review/",
        views.score_grade_review_management,
        name="score-grade-review-management",
    ),
    path(
        "score-management/api/grade-review/dashboard/",
        views.score_grade_review_dashboard_api,
        name="score-grade-review-dashboard-api",
    ),
    path(
        "score-management/api/grade-review/action/",
        views.score_grade_review_action_api,
        name="score-grade-review-action-api",
    ),
    # =========================================================
    path("open-course-management/", views.open_course_management, name="open-course-management"),
    path(
        "major-selection-management/",
        views.major_selection_management,
        name="major-selection-management",
    ),
    path(
        "open-course-management/api/dashboard/",
        views.open_course_dashboard_api,
        name="open-course-dashboard-api",
    ),
    path(
        "open-course-management/api/academic-years/",
        views.open_course_academic_years_api,
        name="open-course-academic-years-api",
    ),
    path(
        "open-course-management/api/registration-limit/",
        views.open_course_registration_limit_api,
        name="open-course-registration-limit-api",
    ),
    path(
        "open-course-management/api/cleanup-auto-sections/",
        views.open_course_cleanup_auto_sections_api,
        name="open-course-cleanup-auto-sections-api",
    ),
    path(
        "open-course-management/api/sections/",
        views.open_course_sections_api,
        name="open-course-sections-api",
    ),
    path(
        "open-course-management/api/wishlist-review/",
        views.open_course_wishlist_review_api,
        name="open-course-wishlist-review-api",
    ),
    path(
        "open-course-management/api/sections/<int:section_id>/",
        views.open_course_section_detail_api,
        name="open-course-section-detail-api",
    ),
    
]
