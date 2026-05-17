# -*- coding: utf-8 -*-
import sys
from collections import defaultdict

from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import models
from django.db.utils import OperationalError, ProgrammingError

from adminpanel.models import OpenCourseSection, ScoreRecord, Subject, TrainingProgramCourse
from student.models import SubjectRegistrationItem


DEFAULT_MERGE_PLAN = {
    "INF1203": {"keep": 759, "merge": [766, 774, 781, 788, 795]},
    "INF1063": {"keep": 753, "merge": [762]},
    "INF1073": {"keep": 754, "merge": [763]},
    "INF1143": {"keep": 755, "merge": [764]},
    "INF1473": {"keep": 757, "merge": [765]},
    "INF0653": {"keep": 767, "merge": [789]},
    "INF1303": {"keep": 772, "merge": [792]},
}


class Command(BaseCommand):
    help = (
        "Dry-run kiểm tra phương án gom Subject trùng mã môn về 1 Subject chính. "
        "Lệnh này KHÔNG cập nhật DB và KHÔNG xóa dữ liệu."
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
        parser.add_argument(
            "--subject-codes",
            nargs="*",
            default=[],
            help=(
                "Danh sách subject_code cần kiểm tra. "
                "Nếu bỏ trống sẽ dùng mapping mặc định trong lệnh."
            ),
        )

    @staticmethod
    def _subject_snapshot(subject_obj):
        if subject_obj is None:
            return {}
        return {
            "id": int(subject_obj.id),
            "subject_code": str(subject_obj.subject_code or "").strip().upper(),
            "subject_name": str(subject_obj.subject_name or "").strip(),
            "credits_hp": int(subject_obj.credits or 0),
            "total_periods_ts": int(subject_obj.total_periods or 0),
            "academic_year": str(subject_obj.academic_year or "").strip(),
            "semester": int(subject_obj.semester or 0),
            "major": str(subject_obj.major or "").strip(),
            "knowledge_block": str(subject_obj.knowledge_block or "").strip(),
            "prerequisites": str(subject_obj.prerequisites or "").strip(),
            "corequisites": str(subject_obj.corequisites or "").strip(),
        }

    @staticmethod
    def _get_direct_fk_fields_to_subject():
        subject_model = Subject
        fk_fields = []
        for model in apps.get_models():
            for field in model._meta.get_fields():
                if not isinstance(field, models.ForeignKey):
                    continue
                if field.remote_field and field.remote_field.model == subject_model:
                    fk_fields.append((model, field))
        return fk_fields

    @staticmethod
    def _count_direct_fk_impacts(merge_ids):
        counts = []
        skipped = []
        for model, fk_field in Command._get_direct_fk_fields_to_subject():
            try:
                count = model.objects.filter(**{f"{fk_field.name}__in": merge_ids}).count()
            except (OperationalError, ProgrammingError) as exc:
                skipped.append(
                    {
                        "table": model._meta.db_table,
                        "model": f"{model._meta.app_label}.{model.__name__}",
                        "field": fk_field.name,
                        "error": str(exc),
                    }
                )
                continue
            if count <= 0:
                continue
            counts.append(
                {
                    "table": model._meta.db_table,
                    "model": f"{model._meta.app_label}.{model.__name__}",
                    "field": fk_field.name,
                    "count": int(count),
                }
            )
        counts.sort(key=lambda x: (x["table"], x["field"]))
        return counts, skipped

    @staticmethod
    def _count_indirect_impacts_via_section(merge_ids):
        # ScoreRecord/SubjectRegistrationItem không FK trực tiếp Subject,
        # nhưng bám qua OpenCourseSection.subject.
        return {
            "adminpanel.ScoreRecord(section__subject_id)": int(
                ScoreRecord.objects.filter(section__subject_id__in=merge_ids).count()
            ),
            "student.SubjectRegistrationItem(section__subject_id)": int(
                SubjectRegistrationItem.objects.filter(section__subject_id__in=merge_ids).count()
            ),
        }

    @staticmethod
    def _collect_tpc_conflicts(keep_id, merge_ids, subject_code):
        related_subject_ids = [int(keep_id)] + [int(x) for x in merge_ids]
        rows = list(
            TrainingProgramCourse.objects.filter(subject_id__in=related_subject_ids)
            .values(
                "id",
                "program_id",
                "subject_id",
                "section_type",
                "display_order",
                "elective_group_id",
                "mandatory_group_id",
            )
            .order_by("program_id", "display_order", "id")
        )

        by_program = defaultdict(list)
        for row in rows:
            by_program[int(row["program_id"])].append(row)

        conflicts = []
        for program_id, program_rows in by_program.items():
            # Sau merge tất cả subject_id -> keep_id.
            # Nếu một program có >1 dòng cho cùng subject_code, sẽ đụng unique(program, subject).
            if len(program_rows) <= 1:
                continue
            keep_row = next((r for r in program_rows if int(r["subject_id"]) == int(keep_id)), None)
            if keep_row is None:
                keep_row = sorted(program_rows, key=lambda r: (int(r["display_order"] or 0), int(r["id"])))[0]
            drop_rows = [r for r in program_rows if int(r["id"]) != int(keep_row["id"])]
            conflicts.append(
                {
                    "program_id": int(program_id),
                    "subject_code": str(subject_code or "").upper(),
                    "candidate_keep_row_id": int(keep_row["id"]),
                    "duplicate_row_ids_after_merge": [int(r["id"]) for r in drop_rows],
                    "rows": program_rows,
                }
            )
        return conflicts

    def handle(self, *args, **options):
        self._ensure_utf8_output()
        requested_codes = [str(code or "").strip().upper() for code in (options.get("subject_codes") or []) if str(code or "").strip()]
        if requested_codes:
            plan = {code: DEFAULT_MERGE_PLAN[code] for code in requested_codes if code in DEFAULT_MERGE_PLAN}
            unknown = [code for code in requested_codes if code not in DEFAULT_MERGE_PLAN]
        else:
            plan = dict(DEFAULT_MERGE_PLAN)
            unknown = []

        self.stdout.write(self.style.WARNING("DRY-RUN ONLY: Lệnh chỉ kiểm tra, không cập nhật DB, không xóa dữ liệu."))
        if unknown:
            self.stdout.write(self.style.WARNING(f"- Bỏ qua mã chưa có trong mapping mặc định: {', '.join(unknown)}"))

        total_subject_duplicates = 0
        total_fk_impacts = 0
        total_unique_conflicts = 0
        global_direct_fk_summary = defaultdict(int)
        global_indirect_fk_summary = defaultdict(int)

        for subject_code, config in plan.items():
            keep_id = int(config["keep"])
            merge_ids = [int(x) for x in (config.get("merge") or [])]
            all_ids = [keep_id] + merge_ids

            subjects_by_id = {
                int(item.id): item
                for item in Subject.objects.filter(id__in=all_ids).order_by("id")
            }
            keep_subject = subjects_by_id.get(keep_id)
            merge_subjects = [subjects_by_id.get(sid) for sid in merge_ids if sid in subjects_by_id]

            self.stdout.write("")
            self.stdout.write("=" * 96)
            self.stdout.write(f"subject_code: {subject_code}")
            self.stdout.write(f"keep_subject_id: {keep_id}")
            self.stdout.write(f"merge_subject_ids: {merge_ids}")

            if keep_subject is None:
                self.stdout.write(self.style.ERROR(f"- Lỗi dữ liệu: không tìm thấy Subject giữ lại id={keep_id}."))
                continue

            keep_snap = self._subject_snapshot(keep_subject)
            self.stdout.write("Subject giữ lại:")
            self.stdout.write(
                "  - "
                f"id={keep_snap['id']}, name={keep_snap['subject_name']}, HP={keep_snap['credits_hp']}, "
                f"TS={keep_snap['total_periods_ts']}, academic_year={keep_snap['academic_year']}, "
                f"semester={keep_snap['semester']}, major={keep_snap['major']}"
            )
            self.stdout.write(
                "  - "
                f"knowledge_block={keep_snap['knowledge_block']}, prerequisites={keep_snap['prerequisites'] or '--'}, "
                f"corequisites={keep_snap['corequisites'] or '--'}"
            )

            self.stdout.write("Subject dự kiến gom/xóa:")
            for subject_obj in merge_subjects:
                snap = self._subject_snapshot(subject_obj)
                self.stdout.write(
                    "  - "
                    f"id={snap['id']}, name={snap['subject_name']}, HP={snap['credits_hp']}, "
                    f"TS={snap['total_periods_ts']}, academic_year={snap['academic_year']}, "
                    f"semester={snap['semester']}, major={snap['major']}"
                )
                if (
                    snap["credits_hp"] != keep_snap["credits_hp"]
                    or snap["total_periods_ts"] != keep_snap["total_periods_ts"]
                    or snap["academic_year"] != keep_snap["academic_year"]
                    or snap["semester"] != keep_snap["semester"]
                    or snap["prerequisites"] != keep_snap["prerequisites"]
                    or snap["corequisites"] != keep_snap["corequisites"]
                ):
                    self.stdout.write(
                        self.style.WARNING(
                            "    ! Cảnh báo: metadata khác Subject giữ lại, cần rà nghiệp vụ trước khi apply."
                        )
                    )
            missing_merge_ids = [sid for sid in merge_ids if sid not in subjects_by_id]
            for sid in missing_merge_ids:
                self.stdout.write(self.style.WARNING(f"  - id={sid}: không tồn tại trong DB (bỏ qua)."))

            total_subject_duplicates += len(merge_subjects)

            direct_fk_counts, skipped_direct_fk_counts = self._count_direct_fk_impacts([s.id for s in merge_subjects])
            indirect_counts = self._count_indirect_impacts_via_section([s.id for s in merge_subjects])

            self.stdout.write("FK trực tiếp tới Subject sẽ bị ảnh hưởng (theo merge_ids):")
            if not direct_fk_counts:
                self.stdout.write("  - Không có.")
            for item in direct_fk_counts:
                self.stdout.write(
                    "  - "
                    f"{item['model']} ({item['table']}.{item['field']}): {item['count']}"
                )
                global_direct_fk_summary[(item["model"], item["table"], item["field"])] += int(item["count"])
                total_fk_impacts += int(item["count"])
            if skipped_direct_fk_counts:
                self.stdout.write("  - Bảng bỏ qua do lệch schema/migration:")
                for skipped in skipped_direct_fk_counts:
                    self.stdout.write(
                        self.style.WARNING(
                            "    * "
                            f"{skipped['model']} ({skipped['table']}.{skipped['field']}): {skipped['error']}"
                        )
                    )

            self.stdout.write("Ảnh hưởng gián tiếp qua OpenCourseSection.subject:")
            for key, count in indirect_counts.items():
                self.stdout.write(f"  - {key}: {count}")
                global_indirect_fk_summary[key] += int(count)
                total_fk_impacts += int(count)

            conflicts = self._collect_tpc_conflicts(
                keep_id=keep_id,
                merge_ids=[s.id for s in merge_subjects],
                subject_code=subject_code,
            )
            self.stdout.write("Xung đột unique tiềm năng TrainingProgramCourse(program, subject) sau merge:")
            if not conflicts:
                self.stdout.write("  - Không có.")
            for conflict in conflicts:
                total_unique_conflicts += 1
                self.stdout.write(
                    self.style.WARNING(
                        "  - "
                        f"program_id={conflict['program_id']}, subject_code={conflict['subject_code']}, "
                        f"candidate_keep_row_id={conflict['candidate_keep_row_id']}, "
                        f"duplicate_row_ids_after_merge={conflict['duplicate_row_ids_after_merge']}"
                    )
                )
                for row in conflict["rows"]:
                    self.stdout.write(
                        "    * "
                        f"row_id={row['id']}, subject_id={row['subject_id']}, section_type={row['section_type']}, "
                        f"display_order={row['display_order']}, elective_group_id={row['elective_group_id']}, "
                        f"mandatory_group_id={row['mandatory_group_id']}"
                    )
                self.stdout.write(
                    "    -> Đề xuất: giữ row candidate_keep_row_id, "
                    "các row còn lại cần loại/gộp metadata nhóm trước khi đổi FK Subject."
                )

            if subject_code == "INF1203":
                # Cảnh báo đặc biệt theo yêu cầu nghiệp vụ.
                subject_795 = subjects_by_id.get(795)
                if subject_795 is not None:
                    snapshot_795 = self._subject_snapshot(subject_795)
                    self.stdout.write(
                        self.style.WARNING(
                            "Cảnh báo riêng INF1203: id=795 đang có "
                            f"academic_year={snapshot_795['academic_year']}, semester={snapshot_795['semester']} "
                            "lệch với các bản ghi còn lại. Cần chốt nghiệp vụ trước khi apply."
                        )
                    )

        self.stdout.write("")
        self.stdout.write("=" * 96)
        self.stdout.write("TỔNG KẾT DRY-RUN")
        self.stdout.write(f"- Tổng Subject duplicate (dự kiến gom): {total_subject_duplicates}")
        self.stdout.write(f"- Tổng FK bị ảnh hưởng (trực tiếp + gián tiếp): {total_fk_impacts}")
        self.stdout.write(f"- Tổng xung đột unique tiềm năng: {total_unique_conflicts}")

        self.stdout.write("- Tổng hợp FK trực tiếp theo bảng:")
        if not global_direct_fk_summary:
            self.stdout.write("  - Không có.")
        else:
            for key in sorted(global_direct_fk_summary.keys()):
                model_name, table_name, field_name = key
                self.stdout.write(
                    f"  - {model_name} ({table_name}.{field_name}): {global_direct_fk_summary[key]}"
                )

        self.stdout.write("- Tổng hợp ảnh hưởng gián tiếp qua section:")
        if not global_indirect_fk_summary:
            self.stdout.write("  - Không có.")
        else:
            for key in sorted(global_indirect_fk_summary.keys()):
                self.stdout.write(f"  - {key}: {global_indirect_fk_summary[key]}")

        if total_unique_conflicts > 0:
            self.stdout.write(
                self.style.WARNING(
                    "Kết luận an toàn apply: CHƯA an toàn. "
                    "Cần xử lý xung đột TrainingProgramCourse(program, subject) trước khi merge FK Subject."
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    "Kết luận an toàn apply: có thể xem xét apply sau khi backup và kiểm thử lại."
                )
            )
