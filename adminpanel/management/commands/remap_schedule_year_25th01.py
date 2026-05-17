# -*- coding: utf-8 -*-
import json
import shutil
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from adminpanel.models import OpenCourseSection, OpenCourseSession, ScheduleSessionHistory, ScoreRecord
from student.models import SubjectRegistration, SubjectRegistrationItem


COHORT = "25TH01"
YEAR_MAPPING = {
    "2025-2026": "2022-2023",
    "2026-2027": "2023-2024",
    "2027-2028": "2024-2025",
    "2028-2029": "2025-2026",
}


class Command(BaseCommand):
    help = (
        "Remap academic_year cho dữ liệu lịch học scope 25TH01. "
        "Mặc định dry-run, chỉ update khi dùng --apply. "
        "Không update SchedulePublication."
    )

    def _ensure_utf8_output(self):
        for stream in (sys.stdout, sys.stderr):
            reconfigure = getattr(stream, "reconfigure", None)
            if callable(reconfigure):
                try:
                    reconfigure(encoding="utf-8", errors="replace")
                except OSError:
                    pass

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Chỉ thống kê, không ghi DB.")
        parser.add_argument("--apply", action="store_true", help="Áp dụng cập nhật thật vào DB.")
        parser.add_argument("--backup-dir", default="backups", help="Thư mục backup DB.")

    def handle(self, *args, **options):
        self._ensure_utf8_output()
        dry_run = bool(options.get("dry_run"))
        do_apply = bool(options.get("apply"))
        backup_dir = str(options.get("backup_dir") or "backups").strip()

        if dry_run and do_apply:
            raise CommandError("Chỉ chọn một chế độ: --dry-run hoặc --apply.")
        if not dry_run and not do_apply:
            dry_run = True

        plan = self._build_plan()
        self._print_report(plan, dry_run=True)

        if dry_run:
            self.stdout.write(self.style.WARNING("Kết thúc dry-run. Chưa có thay đổi dữ liệu."))
            return

        backup_path = self._backup_database(backup_dir=backup_dir)
        self.stdout.write(self.style.SUCCESS(f"Đã backup DB: {backup_path}"))

        with transaction.atomic():
            self._apply_plan(plan)

        self.stdout.write(self.style.SUCCESS("Apply thành công trong transaction."))
        verify = self._verify_post_apply()
        self._print_verify(verify)

    def _build_plan(self):
        section_qs = OpenCourseSection.objects.filter(
            cohort__iexact=COHORT,
            academic_year__in=list(YEAR_MAPPING.keys()),
        )
        section_rows = list(section_qs.values("id", "academic_year", "semester"))
        section_ids = [int(item["id"]) for item in section_rows]

        session_qs = OpenCourseSession.objects.filter(section_id__in=section_ids, is_active=True)
        history_qs = ScheduleSessionHistory.objects.filter(
            section_cohort__iexact=COHORT,
            section_academic_year__in=list(YEAR_MAPPING.keys()),
        )
        registration_qs = SubjectRegistration.objects.filter(
            student__class_name__iexact=COHORT,
            academic_year__in=list(YEAR_MAPPING.keys()),
        )
        registration_item_qs = SubjectRegistrationItem.objects.filter(
            section_id__in=section_ids,
            registration__student__class_name__iexact=COHORT,
        )
        score_qs = ScoreRecord.objects.filter(section_id__in=section_ids)

        section_counter = Counter(
            (row["academic_year"], YEAR_MAPPING.get(row["academic_year"], ""), int(row["semester"] or 0))
            for row in section_rows
        )
        history_counter = Counter(
            (row["section_academic_year"], YEAR_MAPPING.get(row["section_academic_year"], ""), int(row["section_semester"] or 0))
            for row in history_qs.values("section_academic_year", "section_semester")
        )
        registration_counter = Counter(
            (row["academic_year"], YEAR_MAPPING.get(row["academic_year"], ""), int(row["semester"] or 0))
            for row in registration_qs.values("academic_year", "semester")
        )

        return {
            "scope": {"cohort": COHORT, "mapping": YEAR_MAPPING},
            "section_ids": section_ids,
            "rows": {
                "OpenCourseSection": {
                    "count": len(section_ids),
                    "details": [
                        {"old_year": k[0], "new_year": k[1], "semester": k[2], "rows": v}
                        for k, v in sorted(section_counter.items())
                    ],
                },
                "OpenCourseSession(via_section)": {"count": session_qs.count()},
                "ScheduleSessionHistory": {
                    "count": history_qs.count(),
                    "details": [
                        {"old_year": k[0], "new_year": k[1], "semester": k[2], "rows": v}
                        for k, v in sorted(history_counter.items())
                    ],
                },
                "SubjectRegistration(class=25TH01)": {
                    "count": registration_qs.count(),
                    "details": [
                        {"old_year": k[0], "new_year": k[1], "semester": k[2], "rows": v}
                        for k, v in sorted(registration_counter.items())
                    ],
                },
                "SubjectRegistrationItem(via_section+student_class)": {"count": registration_item_qs.count()},
                "ScoreRecord(via_section)": {"count": score_qs.count()},
                "SchedulePublication": {
                    "count": 0,
                    "note": "Bỏ qua theo yêu cầu (global term, có conflict unique).",
                },
            },
            "querysets": {
                "sections": section_qs,
                "history": history_qs,
                "registrations": registration_qs,
                "registration_items": registration_item_qs,
                "score_records": score_qs,
            },
        }

    def _apply_plan(self, plan):
        section_qs = plan["querysets"]["sections"]
        history_qs = plan["querysets"]["history"]
        registration_qs = plan["querysets"]["registrations"]

        updated_section = 0
        updated_history = 0
        updated_registration = 0

        for old_year, new_year in YEAR_MAPPING.items():
            if not new_year:
                continue
            updated_section += section_qs.filter(academic_year=old_year).update(academic_year=new_year)
            updated_history += history_qs.filter(section_academic_year=old_year).update(section_academic_year=new_year)
            updated_registration += registration_qs.filter(academic_year=old_year).update(academic_year=new_year)

        self.stdout.write(
            json.dumps(
                {
                    "apply_updated_rows": {
                        "OpenCourseSection": int(updated_section),
                        "ScheduleSessionHistory": int(updated_history),
                        "SubjectRegistration": int(updated_registration),
                        "SchedulePublication": 0,
                    }
                },
                ensure_ascii=False,
                indent=2,
            )
        )

    def _verify_post_apply(self):
        target_years = sorted(set(YEAR_MAPPING.values()))
        old_years = list(YEAR_MAPPING.keys())

        sections_target = OpenCourseSection.objects.filter(cohort__iexact=COHORT, academic_year__in=target_years).count()
        sections_old_remaining = OpenCourseSection.objects.filter(cohort__iexact=COHORT, academic_year__in=old_years).count()

        section_ids_target = list(
            OpenCourseSection.objects.filter(cohort__iexact=COHORT, academic_year__in=target_years).values_list("id", flat=True)
        )
        sessions_target = OpenCourseSession.objects.filter(section_id__in=section_ids_target, is_active=True).count()

        score_count = ScoreRecord.objects.filter(section_id__in=section_ids_target).count()
        reg_item_count = SubjectRegistrationItem.objects.filter(
            section_id__in=section_ids_target,
            registration__student__class_name__iexact=COHORT,
        ).count()

        return {
            "cohort": COHORT,
            "target_years": target_years,
            "sections_target_years": int(sections_target),
            "sessions_target_years": int(sessions_target),
            "old_year_rows_remaining_for_25TH01": int(sections_old_remaining),
            "score_record_count_via_target_sections": int(score_count),
            "subject_registration_item_count_via_target_sections": int(reg_item_count),
            "schedule_publication_updated": False,
        }

    def _backup_database(self, backup_dir="backups"):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_root = Path(backup_dir)
        if not backup_root.is_absolute():
            backup_root = Path(settings.BASE_DIR) / backup_root
        backup_root.mkdir(parents=True, exist_ok=True)

        db_name = settings.DATABASES.get("default", {}).get("NAME", "")
        if db_name:
            src = Path(db_name)
            if not src.is_absolute():
                src = Path(settings.BASE_DIR) / src
            if src.exists() and src.is_file():
                dst = backup_root / f"before_remap_schedule_year_{COHORT}_{timestamp}.sqlite3"
                shutil.copy2(src, dst)
                return str(dst)

        # Fallback cho DB không phải sqlite file hoặc không thể copy file:
        # backup JSON theo scope bảng liên quan 25TH01 để tránh phụ thuộc schema legacy bảng khác.
        dst_json = backup_root / f"before_remap_schedule_year_{COHORT}_{timestamp}.json"
        payload = self._build_scope_backup_payload()
        with dst_json.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, default=str)
        return str(dst_json)

    def _build_scope_backup_payload(self):
        section_qs = OpenCourseSection.objects.filter(
            cohort__iexact=COHORT,
            academic_year__in=list(YEAR_MAPPING.keys()),
        )
        section_ids = list(section_qs.values_list("id", flat=True))

        history_qs = ScheduleSessionHistory.objects.filter(
            section_cohort__iexact=COHORT,
            section_academic_year__in=list(YEAR_MAPPING.keys()),
        )
        registration_qs = SubjectRegistration.objects.filter(
            student__class_name__iexact=COHORT,
            academic_year__in=list(YEAR_MAPPING.keys()),
        )
        registration_ids = list(registration_qs.values_list("id", flat=True))

        return {
            "meta": {
                "scope_cohort": COHORT,
                "mapping": YEAR_MAPPING,
                "generated_at": datetime.now().isoformat(),
                "note": "Backup scope trước remap academic_year cho 25TH01.",
            },
            "open_course_section": list(section_qs.values()),
            "open_course_session": list(OpenCourseSession.objects.filter(section_id__in=section_ids).values()),
            "schedule_session_history": list(history_qs.values()),
            "subject_registration": list(registration_qs.values()),
            "subject_registration_item": list(
                SubjectRegistrationItem.objects.filter(registration_id__in=registration_ids).values()
            ),
            "score_record": list(ScoreRecord.objects.filter(section_id__in=section_ids).values()),
        }

    def _print_report(self, plan, dry_run=True):
        payload = {
            "mode": "dry-run" if dry_run else "apply",
            "scope": plan["scope"],
            "rows": plan["rows"],
        }
        self.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2))

    def _print_verify(self, verify_payload):
        self.stdout.write(json.dumps({"verify": verify_payload}, ensure_ascii=False, indent=2))
