# -*- coding: utf-8 -*-
import sys

from django.core.management.base import BaseCommand
from django.db import transaction

from adminpanel.models import OpenCourseSection, ScoreRecord, TrainingProgramCourse
from student.models import SubjectRegistration, SubjectRegistrationItem


class Command(BaseCommand):
    help = "Dọn an toàn các lớp tự sinh CTDT... và dữ liệu bám theo chúng."

    def _ensure_utf8_output(self):
        for stream in (sys.stdout, sys.stderr):
            reconfigure = getattr(stream, "reconfigure", None)
            if callable(reconfigure):
                try:
                    reconfigure(encoding="utf-8", errors="replace")
                except OSError:
                    pass

    def _build_sections_queryset(self, academic_year="", semester=0, cohort="", major="", program_id=0):
        sections_qs = OpenCourseSection.objects.filter(class_code__startswith="CTDT")
        if academic_year:
            sections_qs = sections_qs.filter(academic_year=academic_year)
        if semester > 0:
            sections_qs = sections_qs.filter(semester=semester)

        if program_id > 0:
            subject_ids = TrainingProgramCourse.objects.filter(
                program__is_published=True,
                program_id=program_id,
            ).values_list("subject_id", flat=True)
            return sections_qs.filter(subject_id__in=subject_ids)

        if cohort:
            subject_ids = TrainingProgramCourse.objects.filter(
                program__is_published=True,
                program__cohort__iexact=cohort,
            )
            if major:
                subject_ids = subject_ids.filter(program__major__iexact=major)
            return sections_qs.filter(subject_id__in=subject_ids.values_list("subject_id", flat=True))

        if major:
            sections_qs = sections_qs.filter(subject__major__iexact=major)

        return sections_qs

    def add_arguments(self, parser):
        parser.add_argument(
            "--academic-year",
            dest="academic_year",
            default="",
            help="Lọc theo niên khóa, ví dụ 2025-2026.",
        )
        parser.add_argument(
            "--semester",
            dest="semester",
            type=int,
            default=0,
            help="Lọc theo học kỳ, ví dụ 1 hoặc 2.",
        )
        parser.add_argument(
            "--cohort",
            dest="cohort",
            default="",
            help="Lọc theo lớp/khóa, ví dụ 28TH01.",
        )
        parser.add_argument(
            "--major",
            dest="major",
            default="",
            help="Lọc theo chuyên ngành.",
        )
        parser.add_argument(
            "--program-id",
            dest="program_id",
            type=int,
            default=0,
            help="Lọc theo ID CTĐT đã publish.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            dest="dry_run",
            help="Chỉ kiểm tra số lượng sẽ dọn, chưa xóa dữ liệu.",
        )

    def handle(self, *args, **options):
        self._ensure_utf8_output()
        academic_year = str(options.get("academic_year") or "").strip()
        semester = int(options.get("semester") or 0)
        cohort = str(options.get("cohort") or "").strip().upper()
        major = str(options.get("major") or "").strip()
        program_id = int(options.get("program_id") or 0)
        dry_run = bool(options.get("dry_run"))

        sections_qs = self._build_sections_queryset(
            academic_year=academic_year,
            semester=semester,
            cohort=cohort,
            major=major,
            program_id=program_id,
        )
        section_ids = list(sections_qs.values_list("id", flat=True))

        registration_items_qs = SubjectRegistrationItem.objects.filter(section_id__in=section_ids)
        score_records_qs = ScoreRecord.objects.filter(section_id__in=section_ids)
        registrations_to_recheck = list(
            registration_items_qs.values_list("registration_id", flat=True).distinct()
        )

        summary = {
            "lop_tu_sinh_khop": len(section_ids),
            "dang_ky_mon_khop": registration_items_qs.count(),
            "bang_diem_khop": score_records_qs.count(),
            "phieu_dang_ky_can_kiem_tra_lai": len(registrations_to_recheck),
        }

        self.stdout.write("Phạm vi dọn lớp tự sinh CTDT...")
        self.stdout.write(f"- niên khóa: {academic_year or 'Tất cả'}")
        self.stdout.write(f"- học kỳ: {semester if semester > 0 else 'Tất cả'}")
        self.stdout.write(f"- lớp/khóa: {cohort or 'Tất cả'}")
        self.stdout.write(f"- chuyên ngành: {major or 'Tất cả'}")
        self.stdout.write(f"- CTĐT ID: {program_id if program_id > 0 else 'Tất cả'}")
        self.stdout.write("Tóm tắt dữ liệu khớp:")
        for key, value in summary.items():
            self.stdout.write(f"- {key}: {value}")

        if dry_run:
            self.stdout.write(self.style.WARNING("Đang ở chế độ kiểm tra trước. Chưa có dữ liệu nào bị xóa."))
            return

        if not section_ids:
            self.stdout.write(self.style.SUCCESS("Không còn lớp tự sinh CTDT... phù hợp để dọn."))
            return

        with transaction.atomic():
            deleted_registration_items, _ = registration_items_qs.delete()
            deleted_score_records, _ = score_records_qs.delete()
            deleted_sections, _ = OpenCourseSection.objects.filter(id__in=section_ids).delete()

            empty_registration_ids = list(
                SubjectRegistration.objects.filter(
                    id__in=registrations_to_recheck,
                    items__isnull=True,
                ).values_list("id", flat=True)
            )
            deleted_registrations = 0
            if empty_registration_ids:
                deleted_registrations, _ = SubjectRegistration.objects.filter(id__in=empty_registration_ids).delete()

        self.stdout.write(self.style.SUCCESS("Đã dọn xong dữ liệu tự sinh CTDT..."))
        self.stdout.write(f"- lop_tu_sinh_da_xoa: {int(deleted_sections or 0)}")
        self.stdout.write(f"- dang_ky_mon_da_xoa: {int(deleted_registration_items or 0)}")
        self.stdout.write(f"- bang_diem_da_xoa: {int(deleted_score_records or 0)}")
        self.stdout.write(f"- phieu_dang_ky_rong_da_xoa: {int(deleted_registrations or 0)}")
