from django.conf import settings
from django.db import models


class Subject(models.Model):
    KNOWLEDGE_BLOCK_DAI_CUONG = "dai_cuong"
    KNOWLEDGE_BLOCK_CO_SO_NGANH = "co_so_nganh"
    KNOWLEDGE_BLOCK_CHUYEN_NGANH = "chuyen_nganh"

    KNOWLEDGE_BLOCK_CHOICES = [
        (KNOWLEDGE_BLOCK_DAI_CUONG, "Đại cương"),
        (KNOWLEDGE_BLOCK_CO_SO_NGANH, "Cơ sở ngành"),
        (KNOWLEDGE_BLOCK_CHUYEN_NGANH, "Chuyên ngành"),
    ]
    COURSE_TYPE_BB = "BB"
    COURSE_TYPE_TC = "TC"
    COURSE_TYPE_CHOICES = [
        (COURSE_TYPE_BB, "Bắt buộc"),
        (COURSE_TYPE_TC, "Tự chọn"),
    ]

    subject_code = models.CharField(max_length=20)
    subject_name = models.CharField(max_length=255)
    credits = models.PositiveSmallIntegerField(default=3)
    total_periods = models.PositiveSmallIntegerField(default=0)
    course_type = models.CharField(
        max_length=2,
        choices=COURSE_TYPE_CHOICES,
        default=COURSE_TYPE_BB,
    )
    academic_year = models.CharField(max_length=20, blank=True, default="")
    semester = models.PositiveSmallIntegerField(default=1)
    prerequisites = models.CharField(max_length=255, blank=True, default="")
    corequisites = models.CharField(max_length=255, blank=True, default="")
    knowledge_block = models.CharField(
        max_length=20,
        choices=KNOWLEDGE_BLOCK_CHOICES,
        default=KNOWLEDGE_BLOCK_DAI_CUONG,
    )
    is_active = models.BooleanField(default=True)
    major = models.CharField(max_length=150, blank=True, default="")
    description = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["subject_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["subject_code", "major"],
                name="unique_subject_code_major",
            )
        ]

    def __str__(self):
        return f"{self.subject_code} - {self.subject_name}"


class Student(models.Model):
    ACCOUNT_STATUS_ACTIVE = "active"
    ACCOUNT_STATUS_LOCKED = "locked"
    ACCOUNT_STATUS_PENDING = "pending"
    ACCOUNT_STATUS_CHOICES = [
        (ACCOUNT_STATUS_ACTIVE, "Đang hoạt động"),
        (ACCOUNT_STATUS_LOCKED, "Đã khóa"),
        (ACCOUNT_STATUS_PENDING, "Chờ kích hoạt"),
    ]

    student_code = models.CharField(max_length=20, unique=True)
    full_name = models.CharField(max_length=255)
    gmail = models.EmailField(max_length=254, blank=True, default="")
    date_of_birth = models.DateField(blank=True, null=True)
    class_name = models.CharField(max_length=50, blank=True, default="")
    academic_year = models.CharField(max_length=20, blank=True, default="")
    major = models.CharField(max_length=150, blank=True, default="")
    account_status = models.CharField(
        max_length=20,
        choices=ACCOUNT_STATUS_CHOICES,
        default=ACCOUNT_STATUS_ACTIVE,
    )
    cumulative_gpa = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    earned_credits = models.PositiveSmallIntegerField(default=0)
    required_credits = models.PositiveSmallIntegerField(default=140)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["student_code"]

    def __str__(self):
        return f"{self.student_code} - {self.full_name}"


class TrainingProgram(models.Model):
    major = models.CharField(max_length=150)
    cohort = models.CharField(max_length=20)
    academic_year = models.CharField(max_length=20, default="")
    required_credits = models.PositiveSmallIntegerField(default=168)
    mandatory_credits = models.PositiveSmallIntegerField(default=105)
    elective_credits = models.PositiveSmallIntegerField(default=30)
    planned_semesters = models.PositiveSmallIntegerField(default=8)
    min_elective_credits = models.PositiveSmallIntegerField(default=12)
    is_published = models.BooleanField(default=False)
    is_restored = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["major", "cohort", "-academic_year"]
        constraints = [
            models.UniqueConstraint(
                fields=["major", "cohort", "academic_year"],
                name="unique_training_program_major_cohort_academic_year",
            )
        ]

    def __str__(self):
        return f"{self.major} - {self.cohort} - {self.academic_year}"


class TrainingProgramElectiveGroup(models.Model):
    program = models.ForeignKey(
        TrainingProgram,
        on_delete=models.CASCADE,
        related_name="elective_groups",
    )
    group_code = models.CharField(max_length=40)
    required_credits = models.PositiveSmallIntegerField(default=0)
    display_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "group_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["program", "group_code"],
                name="unique_training_program_elective_group_code",
            )
        ]

    def __str__(self):
        return f"{self.program} - {self.group_code}"


class TrainingProgramMandatoryGroup(models.Model):
    program = models.ForeignKey(
        TrainingProgram,
        on_delete=models.CASCADE,
        related_name="mandatory_groups",
    )
    group_code = models.CharField(max_length=40)
    required_credits = models.PositiveSmallIntegerField(default=0)
    display_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "group_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["program", "group_code"],
                name="unique_training_program_mandatory_group_code",
            )
        ]

    def __str__(self):
        return f"{self.program} - {self.group_code}"


class TrainingProgramCourse(models.Model):
    SECTION_MANDATORY = "mandatory"
    SECTION_ELECTIVE = "elective"
    SECTION_CHOICES = [
        (SECTION_MANDATORY, "Bắt buộc"),
        (SECTION_ELECTIVE, "Tự chọn"),
    ]

    program = models.ForeignKey(
        TrainingProgram,
        on_delete=models.CASCADE,
        related_name="courses",
    )
    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        related_name="training_program_courses",
    )
    section_type = models.CharField(
        max_length=20,
        choices=SECTION_CHOICES,
        default=SECTION_MANDATORY,
    )
    display_order = models.PositiveIntegerField(default=0)
    elective_group = models.ForeignKey(
        TrainingProgramElectiveGroup,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="courses",
    )
    elective_group_name = models.CharField(max_length=120, blank=True, default="")
    mandatory_group = models.ForeignKey(
        TrainingProgramMandatoryGroup,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="courses",
    )
    mandatory_group_name = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["section_type", "display_order", "subject__subject_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["program", "subject"],
                name="unique_training_program_subject",
            )
        ]

    def __str__(self):
        return f"{self.program} - {self.subject.subject_code}"


class TrainingProgramHistory(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_PUBLISHED = "published"
    STATUS_RESTORED = "restored"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Bản nháp"),
        (STATUS_PUBLISHED, "Đã công bố"),
        (STATUS_RESTORED, "Đã khôi phục"),
    ]

    program = models.ForeignKey(
        TrainingProgram,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="history_entries",
    )
    program_original_id = models.PositiveIntegerField(default=0)
    program_major = models.CharField(max_length=150, blank=True, default="")
    program_cohort = models.CharField(max_length=20, blank=True, default="")
    program_academic_year = models.CharField(max_length=20, blank=True, default="")
    actor_name = models.CharField(max_length=150, blank=True, default="")
    actor_initial = models.CharField(max_length=2, blank=True, default="A")
    action_key = models.CharField(max_length=40, blank=True, default="updated")
    content = models.TextField(blank=True, default="")
    status_key = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    status_label = models.CharField(max_length=50, blank=True, default="Bản nháp")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.program_major} - {self.program_cohort} - {self.program_academic_year}"


class AcademicYearCatalog(models.Model):
    academic_year = models.CharField(max_length=20, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-academic_year"]

    def __str__(self):
        return self.academic_year


class GeneralSetting(models.Model):
    current_academic_year = models.CharField(max_length=20, default="")
    default_semester = models.PositiveSmallIntegerField(default=1)
    semester1_start_date = models.DateField(blank=True, null=True)
    registration_deadline = models.DateField(blank=True, null=True)
    tuition_per_credit = models.PositiveIntegerField(default=650000)
    warning_level_3_gpa = models.DecimalField(max_digits=3, decimal_places=1, default=1.0)
    warning_level_2_gpa = models.DecimalField(max_digits=3, decimal_places=1, default=1.5)
    warning_level_1_gpa = models.DecimalField(max_digits=3, decimal_places=1, default=2.0)
    maintenance_mode = models.BooleanField(default=False)
    session_timeout_minutes = models.PositiveIntegerField(default=60)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"Cấu hình hệ thống ({self.current_academic_year or 'chưa thiết lập'})"


class OpenCourseSection(models.Model):
    STATUS_OPEN = "open"
    STATUS_CLOSED = "closed"
    STATUS_CHOICES = [
        (STATUS_OPEN, "Mở"),
        (STATUS_CLOSED, "Đóng"),
    ]

    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        related_name="open_course_sections",
    )
    academic_year = models.CharField(max_length=20, default="")
    semester = models.PositiveSmallIntegerField(default=1)
    cohort = models.CharField(max_length=20, blank=True, default="")
    class_code = models.CharField(max_length=40, unique=True)
    instructor_name = models.CharField(max_length=120, blank=True, default="")
    capacity = models.PositiveSmallIntegerField(default=40)
    enrolled_count = models.PositiveSmallIntegerField(default=0)
    room = models.CharField(max_length=120, blank=True, default="")
    schedule_text = models.CharField(max_length=120, blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "class_code"]

    def __str__(self):
        return self.class_code


class OpenCourseSession(models.Model):
    section = models.ForeignKey(
        OpenCourseSection,
        on_delete=models.CASCADE,
        related_name="sessions",
    )
    day_of_week = models.PositiveSmallIntegerField(default=1)
    period_start = models.PositiveSmallIntegerField(default=1)
    period_end = models.PositiveSmallIntegerField(default=1)
    start_time = models.TimeField(blank=True, null=True)
    end_time = models.TimeField(blank=True, null=True)
    room = models.CharField(max_length=120, blank=True, default="")
    instructor_name = models.CharField(max_length=120, blank=True, default="")
    start_date = models.DateField(blank=True, null=True)
    end_date = models.DateField(blank=True, null=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["section__class_code", "day_of_week", "period_start", "id"]

    def __str__(self):
        return f"{self.section.class_code} - D{self.day_of_week} - T{self.period_start}-{self.period_end}"



class SchedulePublication(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_PUBLISHED = "published"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Nháp"),
        (STATUS_PUBLISHED, "Đã công bố"),
    ]

    academic_year = models.CharField(max_length=20, default="")
    semester = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    published_at = models.DateTimeField(blank=True, null=True)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="published_schedules",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-academic_year", "-semester", "-updated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["academic_year", "semester"],
                name="unique_schedule_publication_term",
            )
        ]

    def __str__(self):
        return f"{self.academic_year} - HK{self.semester}: {self.status}"


class ScheduleSessionHistory(models.Model):
    ACTION_CREATED = "created"
    ACTION_UPDATED = "updated"
    ACTION_DELETED = "deleted"
    ACTION_MOVED = "moved"
    ACTION_PUBLICATION_UPDATED = "publication_updated"
    ACTION_CHOICES = [
        (ACTION_CREATED, "Tạo mới"),
        (ACTION_UPDATED, "Cập nhật"),
        (ACTION_DELETED, "Xóa"),
        (ACTION_MOVED, "Chuyển lớp"),
        (ACTION_PUBLICATION_UPDATED, "Cập nhật công bố"),
    ]

    section = models.ForeignKey(
        OpenCourseSection,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="session_history_entries",
    )
    session = models.ForeignKey(
        OpenCourseSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="history_entries",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="schedule_session_history_entries",
    )
    actor_name = models.CharField(max_length=150, blank=True, default="")
    actor_initial = models.CharField(max_length=2, blank=True, default="A")
    action_key = models.CharField(max_length=20, choices=ACTION_CHOICES, default=ACTION_UPDATED)
    action_label = models.CharField(max_length=50, blank=True, default="Cập nhật")
    section_class_code = models.CharField(max_length=40, blank=True, default="")
    subject_code = models.CharField(max_length=20, blank=True, default="")
    subject_name = models.CharField(max_length=255, blank=True, default="")
    section_cohort = models.CharField(max_length=50, blank=True, default="")
    section_major = models.CharField(max_length=150, blank=True, default="")
    section_academic_year = models.CharField(max_length=20, blank=True, default="")
    section_semester = models.PositiveSmallIntegerField(default=0)
    changes = models.JSONField(default=list, blank=True)
    note = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        section_code = self.section_class_code or (self.section.class_code if self.section else "")
        return f"{section_code or '--'} - {self.action_label}"


class ExamSchedule(models.Model):
    EXAM_TYPE_ESSAY = "essay"
    EXAM_TYPE_MULTIPLE_CHOICE = "multiple_choice"
    EXAM_TYPE_CHOICES = [
        (EXAM_TYPE_ESSAY, "Tự luận"),
        (EXAM_TYPE_MULTIPLE_CHOICE, "Trắc nghiệm"),
    ]

    class_name = models.CharField(max_length=50, default="")
    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        related_name="exam_schedules",
    )
    academic_year = models.CharField(max_length=20, default="")
    semester = models.PositiveSmallIntegerField(default=1)
    exam_date = models.DateField()
    exam_shift = models.CharField(max_length=50, default="")
    exam_room = models.CharField(max_length=120, default="")
    exam_type = models.CharField(
        max_length=20,
        choices=EXAM_TYPE_CHOICES,
        default=EXAM_TYPE_ESSAY,
    )
    is_published = models.BooleanField(default=False)
    published_at = models.DateTimeField(blank=True, null=True)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="published_exam_schedules",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["exam_date", "exam_shift", "class_name", "subject__subject_code", "-updated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["class_name", "subject", "academic_year", "semester", "exam_date", "exam_shift"],
                name="unique_exam_schedule_class_subject_term_shift",
            )
        ]

    def __str__(self):
        return f"{self.class_name} - {self.subject.subject_code} - {self.exam_date} - {self.exam_shift}"


class OpenCourseRegistrationLimit(models.Model):
    REGISTRATION_STATUS_OPEN = "open"
    REGISTRATION_STATUS_CLOSED = "closed"
    REGISTRATION_STATUS_CHOICES = [
        (REGISTRATION_STATUS_OPEN, "OPEN"),
        (REGISTRATION_STATUS_CLOSED, "CLOSED"),
    ]

    academic_year = models.CharField(max_length=20, default="")
    semester = models.PositiveSmallIntegerField(default=1)
    cohort = models.CharField(max_length=20, default="")
    min_credits = models.PositiveSmallIntegerField(default=0)
    max_credits = models.PositiveSmallIntegerField(default=25)
    registration_status = models.CharField(
        max_length=10,
        choices=REGISTRATION_STATUS_CHOICES,
        default=REGISTRATION_STATUS_OPEN,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-academic_year", "-semester", "cohort"]
        constraints = [
            models.UniqueConstraint(
                fields=["academic_year", "semester", "cohort"],
                name="unique_open_course_registration_limit_term_cohort",
            )
        ]

    def __str__(self):
        return (
            f"{self.academic_year} - HK{self.semester} - {self.cohort}: "
            f"{self.min_credits}-{self.max_credits} ({self.registration_status})"
        )


class ScoreRecord(models.Model):
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="score_records",
    )
    section = models.ForeignKey(
        OpenCourseSection,
        on_delete=models.CASCADE,
        related_name="score_records",
    )
    process_score = models.DecimalField(max_digits=4, decimal_places=2, blank=True, null=True)
    final_exam_score = models.DecimalField(max_digits=4, decimal_places=2, blank=True, null=True)
    published_process_score = models.DecimalField(max_digits=4, decimal_places=2, blank=True, null=True)
    published_final_exam_score = models.DecimalField(max_digits=4, decimal_places=2, blank=True, null=True)
    published_at = models.DateTimeField(blank=True, null=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["student__student_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "section"],
                name="unique_score_record_student_section",
            )
        ]

    def __str__(self):
        return f"{self.student.student_code} - {self.section.class_code}"


class GradeReviewRequest(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Chờ xử lý"),
        (STATUS_APPROVED, "Đã duyệt"),
        (STATUS_REJECTED, "Từ chối"),
    ]

    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="grade_review_requests",
    )
    subject = models.ForeignKey(
        Subject,
        on_delete=models.CASCADE,
        related_name="grade_review_requests",
    )
    score_record = models.ForeignKey(
        ScoreRecord,
        on_delete=models.CASCADE,
        related_name="grade_review_requests",
    )
    reason = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["student", "subject"],
                condition=models.Q(status="pending"),
                name="unique_pending_grade_review_per_student_subject",
            )
        ]

    def __str__(self):
        return f"{self.student.student_code} - {self.subject.subject_code} ({self.status})"


class MajorSelectionPeriod(models.Model):
    STATUS_DRAFT = "draft"
    STATUS_OPEN = "open"
    STATUS_CLOSED = "closed"
    STATUS_REVIEWING = "reviewing"
    STATUS_PUBLISHED = "published"
    STATUS_CHOICES = [
        (STATUS_DRAFT, "Nháp"),
        (STATUS_OPEN, "Đang mở đăng ký"),
        (STATUS_CLOSED, "Đã đóng đăng ký"),
        (STATUS_REVIEWING, "Đang xét"),
        (STATUS_PUBLISHED, "Đã công bố"),
    ]

    academic_year = models.CharField(max_length=20, default="")
    semester = models.PositiveSmallIntegerField(default=1)
    class_name = models.CharField(max_length=20, default="")
    registration_open_at = models.DateTimeField(blank=True, null=True)
    registration_close_at = models.DateTimeField(blank=True, null=True)
    min_gpa = models.DecimalField(max_digits=4, decimal_places=2, default=2.00)
    min_credits = models.PositiveSmallIntegerField(default=70)
    max_preferences = models.PositiveSmallIntegerField(default=3)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-academic_year", "-semester", "-updated_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["academic_year", "semester", "class_name"],
                name="unique_major_selection_period_term",
            )
        ]

    def __str__(self):
        return f"{self.academic_year} - HK{self.semester} - {self.class_name} ({self.status})"


class MajorSelectionQuota(models.Model):
    period = models.ForeignKey(
        MajorSelectionPeriod,
        on_delete=models.CASCADE,
        related_name="quotas",
    )
    major_name = models.CharField(max_length=150)
    quota = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["major_name"]
        constraints = [
            models.UniqueConstraint(
                fields=["period", "major_name"],
                name="unique_major_selection_quota_period_major",
            )
        ]

    def __str__(self):
        return f"{self.period.academic_year}-HK{self.period.semester} | {self.major_name}: {self.quota}"


class MajorSelectionPublishedMajorSnapshot(models.Model):
    period = models.ForeignKey(
        MajorSelectionPeriod,
        on_delete=models.CASCADE,
        related_name="published_major_snapshots",
    )
    student = models.ForeignKey(
        Student,
        on_delete=models.CASCADE,
        related_name="major_selection_published_snapshots",
    )
    previous_major = models.CharField(max_length=150, blank=True, default="")
    published_major = models.CharField(max_length=150, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["period_id", "student_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["period", "student"],
                name="unique_major_selection_published_snapshot_period_student",
            )
        ]

    def __str__(self):
        return f"{self.period.academic_year}-HK{self.period.semester} | {self.student.student_code}"


