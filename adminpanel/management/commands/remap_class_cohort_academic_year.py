# -*- coding: utf-8 -*-
import json
import shutil
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.management import call_command
from django.db import connection, transaction
from django.db.utils import OperationalError, ProgrammingError


MAPPING = {
    "28TH1": {"new_code": "25TH01", "academic_year": "2022-2026"},
    "29TH1": {"new_code": "26TH01", "academic_year": "2023-2027"},
    "30TH1": {"new_code": "27TH01", "academic_year": "2024-2028"},
}

CLASS_LIKE_FIELDS = {"class_name", "cohort", "program_cohort", "section_cohort"}
YEAR_LIKE_FIELDS = {"academic_year", "program_academic_year", "section_academic_year"}
POLICY_SAFE_20260513 = "safe-20260513"
SUPPORTED_POLICIES = {POLICY_SAFE_20260513}
SAFE_POLICY_SKIP_ROWS = {
    ("adminpanel.TrainingProgram", 34),
}
SAFE_POLICY_OCRL_KEEP_IDS = {19, 17, 18, 25, 26, 27, 32, 33}


class Command(BaseCommand):
    help = (
        "Remap class_name/cohort and related academic_year across models using fixed mapping. "
        "Supports --dry-run and --apply with backup + transaction."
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
            "--dry-run",
            action="store_true",
            dest="dry_run",
            help="Chỉ thống kê ảnh hưởng, không ghi dữ liệu.",
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            dest="apply",
            help="Áp dụng cập nhật thật vào DB (có backup + transaction).",
        )
        parser.add_argument(
            "--backup-dir",
            dest="backup_dir",
            default="backups",
            help="Thư mục backup (mặc định: backups).",
        )

        parser.add_argument(
            "--policy",
            dest="policy",
            default="",
            help=f"Policy xu ly conflict (ho tro: {POLICY_SAFE_20260513}).",
        )

    def handle(self, *args, **options):
        self._ensure_utf8_output()
        dry_run = bool(options.get("dry_run"))
        do_apply = bool(options.get("apply"))
        backup_dir = str(options.get("backup_dir") or "backups").strip()
        policy = str(options.get("policy") or "").strip()
        if policy and policy not in SUPPORTED_POLICIES:
            raise CommandError(f"Policy khong hop le: {policy}")

        if dry_run and do_apply:
            raise CommandError("Chỉ chọn một chế độ: --dry-run hoặc --apply.")
        if not dry_run and not do_apply:
            dry_run = True

        plan = self._build_update_plan(policy=policy)
        unique_conflicts = self._detect_unique_conflicts(plan)
        self._print_dry_run_report(plan, unique_conflicts, policy=policy)

        if dry_run:
            self.stdout.write(self.style.WARNING("Kết thúc dry-run. Không có thay đổi nào được ghi vào DB."))
            return

        if unique_conflicts:
            raise CommandError("Dừng apply vì phát hiện xung đột unique. Vui lòng xử lý trước khi chạy lại.")

        backup_path = self._backup_database(backup_dir=backup_dir)
        self.stdout.write(self.style.SUCCESS(f"Đã backup DB: {backup_path}"))

        updated_rows = self._apply_plan(plan)
        self.stdout.write(self.style.SUCCESS("Apply thành công, đã commit transaction."))
        self.stdout.write(f"Tổng bản ghi đã cập nhật: {updated_rows}")

        verify = self._verify_post_apply()
        self._print_verify_report(verify)

    def _iter_target_models(self):
        for model in apps.get_models():
            concrete_fields = [f for f in model._meta.concrete_fields if getattr(f, "attname", None)]
            field_names = {f.name for f in concrete_fields}
            has_class_like = bool(field_names & CLASS_LIKE_FIELDS)
            if has_class_like:
                yield model, field_names

    def _get_existing_column_names(self, model):
        table_name = model._meta.db_table
        with connection.cursor() as cursor:
            description = connection.introspection.get_table_description(cursor, table_name)
        return {col.name for col in description}

    def _normalize_code(self, value):
        return str(value or "").strip().upper()

    def _build_update_plan(self, policy=""):
        plan = {
            "models": {},
            "summary_counts": defaultdict(lambda: defaultdict(int)),
            "business_checks": {},
            "skipped_rows": [],
            "policy": policy,
        }

        for model, field_names in self._iter_target_models():
            class_fields = sorted(list(field_names & CLASS_LIKE_FIELDS))
            year_fields = sorted(list(field_names & YEAR_LIKE_FIELDS))
            if not class_fields:
                continue
            try:
                existing_columns = self._get_existing_column_names(model)
            except Exception as exc:
                self.stdout.write(
                    self.style.WARNING(f"Bỏ qua {model._meta.label}: không đọc được schema bảng ({exc}).")
                )
                continue

            class_fields = [f for f in class_fields if f in existing_columns]
            year_fields = [f for f in year_fields if f in existing_columns]
            if not class_fields:
                continue

            rows = []
            pk_name = model._meta.pk.name
            queryset = model.objects.all().only(pk_name, *class_fields, *year_fields)
            try:
                iterator = queryset.iterator()
            except (OperationalError, ProgrammingError) as exc:
                self.stdout.write(self.style.WARNING(f"Bỏ qua {model._meta.label}: lỗi truy vấn ({exc})."))
                continue

            for obj in iterator:
                matched_old_codes = []
                before = {}
                after = {}

                for field_name in class_fields:
                    current = getattr(obj, field_name, "")
                    before[field_name] = current
                    old_key = self._normalize_code(current)
                    if old_key in MAPPING:
                        matched_old_codes.append(old_key)
                        after[field_name] = MAPPING[old_key]["new_code"]
                    else:
                        after[field_name] = current

                if not matched_old_codes:
                    continue

                matched_old_codes = sorted(set(matched_old_codes))
                if len(matched_old_codes) > 1:
                    raise CommandError(
                        f"Bản ghi {model._meta.label}#{obj.pk} có nhiều mã lớp cũ khác nhau: {matched_old_codes}."
                    )
                matched_old = matched_old_codes[0]
                target_year = MAPPING[matched_old]["academic_year"]

                for field_name in year_fields:
                    current = getattr(obj, field_name, "")
                    before[field_name] = current
                    after[field_name] = target_year

                changed_fields = [k for k, v in after.items() if before.get(k) != v]
                if not changed_fields:
                    continue
                if policy == POLICY_SAFE_20260513:
                    row_key = (model._meta.label, int(obj.pk))
                    if row_key in SAFE_POLICY_SKIP_ROWS:
                        plan["skipped_rows"].append(
                            {
                                "model": model._meta.label,
                                "pk": int(obj.pk),
                                "matched_old": matched_old,
                                "reason": "skip_remap_for_conflicted_row(training_program_conflict)",
                                "before": before,
                            }
                        )
                        continue
                    if model._meta.label == "adminpanel.OpenCourseRegistrationLimit":
                        if int(obj.pk) not in SAFE_POLICY_OCRL_KEEP_IDS:
                            plan["skipped_rows"].append(
                                {
                                    "model": model._meta.label,
                                    "pk": int(obj.pk),
                                    "matched_old": matched_old,
                                    "reason": "merge_metadata_keep_canonical_id(policy safe-20260513)",
                                    "before": before,
                                }
                            )
                            continue

                rows.append(
                    {
                        "pk": obj.pk,
                        "matched_old": matched_old,
                        "changed_fields": changed_fields,
                        "before": before,
                        "after": after,
                    }
                )
                plan["summary_counts"][model._meta.label][matched_old] += 1

            if rows:
                plan["models"][model] = {
                    "class_fields": class_fields,
                    "year_fields": year_fields,
                    "rows": rows,
                }

        plan["business_checks"] = self._build_business_check_snapshot()
        return plan

    def _detect_unique_conflicts(self, plan):
        conflicts = []
        for model, model_plan in plan["models"].items():
            rows_by_pk = {item["pk"]: item for item in model_plan["rows"]}
            constraints = list(model._meta.constraints or [])
            single_unique_fields = [f.name for f in model._meta.concrete_fields if getattr(f, "unique", False)]

            unique_field_groups = []
            for field_name in single_unique_fields:
                unique_field_groups.append((f"{model._meta.label}.{field_name}.unique", [field_name]))

            for constraint in constraints:
                fields = list(getattr(constraint, "fields", []) or [])
                condition = getattr(constraint, "condition", None)
                if fields and condition is None:
                    unique_field_groups.append((getattr(constraint, "name", "unnamed_constraint"), fields))

            for constraint_name, fields in unique_field_groups:
                if not fields:
                    continue
                if not any(field in (model_plan["class_fields"] + model_plan["year_fields"]) for field in fields):
                    continue

                key_to_pk = {}
                try:
                    pk_name = model._meta.pk.name
                    all_rows = model.objects.all().only(pk_name, *fields).iterator()
                except (OperationalError, ProgrammingError) as exc:
                    conflicts.append(
                        {
                            "model": model._meta.label,
                            "constraint": constraint_name,
                            "fields": fields,
                            "value": ("QUERY_ERROR", str(exc)),
                            "pk_1": 0,
                            "pk_2": 0,
                        }
                    )
                    continue
                for obj in all_rows:
                    source = rows_by_pk.get(obj.pk)
                    key = []
                    for field_name in fields:
                        if source and field_name in source["after"]:
                            value = source["after"][field_name]
                        else:
                            value = getattr(obj, field_name)
                        key.append(value)
                    key = tuple(key)
                    owner = key_to_pk.get(key)
                    if owner is None:
                        key_to_pk[key] = obj.pk
                    elif owner != obj.pk:
                        conflicts.append(
                            {
                                "model": model._meta.label,
                                "constraint": constraint_name,
                                "fields": fields,
                                "value": key,
                                "pk_1": owner,
                                "pk_2": obj.pk,
                            }
                        )
        return conflicts

    def _build_business_check_snapshot(self):
        Student = apps.get_model("adminpanel", "Student")
        TrainingProgram = apps.get_model("adminpanel", "TrainingProgram")
        OpenCourseSection = apps.get_model("adminpanel", "OpenCourseSection")
        ScoreRecord = apps.get_model("adminpanel", "ScoreRecord")
        MajorSelectionPeriod = apps.get_model("adminpanel", "MajorSelectionPeriod")
        SubjectRegistration = apps.get_model("student", "SubjectRegistration")
        SubjectRegistrationItem = apps.get_model("student", "SubjectRegistrationItem")
        MajorOrientationPreference = apps.get_model("student", "MajorOrientationPreference")

        old_codes = list(MAPPING.keys())
        old_new_codes = [MAPPING[key]["new_code"] for key in old_codes]

        section_ids_old = list(OpenCourseSection.objects.filter(cohort__in=old_codes).values_list("id", flat=True))
        section_ids_new = list(OpenCourseSection.objects.filter(cohort__in=old_new_codes).values_list("id", flat=True))

        return {
            "student_profile_by_old_class": Student.objects.filter(class_name__in=old_codes).count(),
            "training_program_by_old_cohort": TrainingProgram.objects.filter(cohort__in=old_codes).count(),
            "open_course_section_by_old_cohort": len(section_ids_old),
            "score_record_linked_old_cohort_sections": ScoreRecord.objects.filter(section_id__in=section_ids_old).count(),
            "subject_registration_item_linked_old_sections": SubjectRegistrationItem.objects.filter(
                section_id__in=section_ids_old
            ).count(),
            "subject_registration_old_year_scope": SubjectRegistration.objects.filter(
                academic_year__in=[item["academic_year"] for item in MAPPING.values()]
            ).count(),
            "major_selection_period_old_class": MajorSelectionPeriod.objects.filter(class_name__in=old_codes).count(),
            "major_orientation_preference_old_period_class": MajorOrientationPreference.objects.filter(
                period__class_name__in=old_codes
            ).count(),
            "open_course_section_new_cohort_existing": len(section_ids_new),
        }

    def _print_dry_run_report(self, plan, unique_conflicts, policy=""):
        self.stdout.write("=== DRY-RUN: REMAP CLASS/COHORT/ACADEMIC_YEAR ===")
        if policy:
            self.stdout.write(f"Policy: {policy}")
        self.stdout.write("Mapping:")
        for old_code, config in MAPPING.items():
            self.stdout.write(f"- {old_code} -> {config['new_code']} | academic_year: {config['academic_year']}")

        if not plan["models"]:
            self.stdout.write(self.style.WARNING("Khong co ban ghi can cap nhat theo mapping."))
            return

        self.stdout.write("\nBang/model bi anh huong:")
        for model, model_plan in plan["models"].items():
            model_label = model._meta.label
            total = len(model_plan["rows"])
            self.stdout.write(f"- {model_label}: {total} ban ghi")
            per_old = defaultdict(int)
            for row in model_plan["rows"]:
                per_old[row["matched_old"]] += 1
            for old_code in sorted(per_old.keys()):
                new_code = MAPPING[old_code]["new_code"]
                year = MAPPING[old_code]["academic_year"]
                self.stdout.write(f"  + {old_code}: {per_old[old_code]} -> {new_code} | {year}")

        if unique_conflicts:
            self.stdout.write(self.style.ERROR("\nXung dot unique phat hien:"))
            for item in unique_conflicts:
                self.stdout.write(
                    "- {model} | {constraint} | fields={fields} | value={value} | pk={pk_1} vs pk={pk_2}".format(
                        model=item["model"],
                        constraint=item["constraint"],
                        fields=item["fields"],
                        value=item["value"],
                        pk_1=item["pk_1"],
                        pk_2=item["pk_2"],
                    )
                )
        else:
            self.stdout.write(self.style.SUCCESS("\nKhong phat hien xung dot unique theo mo phong cap nhat."))

        skipped_rows = list(plan.get("skipped_rows", []))
        total_remap = sum(len(item["rows"]) for item in plan["models"].values())
        self.stdout.write("\nTong hop policy dry-run:")
        self.stdout.write(f"- remap_count: {total_remap}")
        self.stdout.write(f"- skip_count: {len(skipped_rows)}")
        if skipped_rows:
            self.stdout.write("- skip_list:")
            for item in skipped_rows:
                self.stdout.write(
                    f"  + {item['model']}#{item['pk']} | {item['reason']} | old={item.get('matched_old','')}"
                )
            kept_old = defaultdict(int)
            for item in skipped_rows:
                for value in (item.get('before') or {}).values():
                    normalized = self._normalize_code(value)
                    if normalized in MAPPING:
                        kept_old[normalized] += 1
            self.stdout.write("- old_class_cohort_kept_due_to_skip:")
            for old_code in sorted(kept_old.keys()):
                self.stdout.write(f"  + {old_code}: {kept_old[old_code]}")
        self.stdout.write(f"- safe_to_apply: {str(not unique_conflicts).lower()}")

    def _backup_database(self, backup_dir="backups"):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        root = Path(settings.BASE_DIR)
        backup_root = Path(backup_dir)
        if not backup_root.is_absolute():
            backup_root = root / backup_root
        backup_root.mkdir(parents=True, exist_ok=True)

        db_settings = settings.DATABASES.get("default", {})
        engine = str(db_settings.get("ENGINE") or "")
        db_name = str(db_settings.get("NAME") or "")

        if "sqlite3" in engine:
            source = Path(db_name)
            if not source.is_absolute():
                source = root / source
            if not source.exists():
                raise CommandError(f"Không tìm thấy file SQLite để backup: {source}")
            target = backup_root / f"{source.stem}_before_class_remap_{timestamp}{source.suffix}"
            shutil.copy2(source, target)
            return str(target)

        target = backup_root / f"db_dump_before_class_remap_{timestamp}.json"
        try:
            with target.open("w", encoding="utf-8") as f:
                call_command("dumpdata", "--natural-foreign", "--natural-primary", stdout=f)
            return str(target)
        except Exception:
            # Fallback: backup only models directly related to this remap scope,
            # useful when some unrelated legacy tables are out-of-sync with models.
            scoped_target = backup_root / f"db_dump_scope_before_class_remap_{timestamp}.json"
            scoped_models = [
                "webs.Student",
                "adminpanel.Student",
                "adminpanel.TrainingProgram",
                "adminpanel.TrainingProgramHistory",
                "adminpanel.OpenCourseSection",
                "adminpanel.ScheduleSessionHistory",
                "adminpanel.OpenCourseRegistrationLimit",
                "adminpanel.MajorSelectionPeriod",
                "adminpanel.ScoreRecord",
                "student.SubjectRegistration",
                "student.SubjectRegistrationItem",
                "student.MajorOrientationPreference",
            ]
            with scoped_target.open("w", encoding="utf-8") as f:
                call_command(
                    "dumpdata",
                    *scoped_models,
                    "--natural-foreign",
                    "--natural-primary",
                    stdout=f,
                )
            return str(scoped_target)

    def _apply_plan(self, plan):
        updated_rows = 0
        with transaction.atomic():
            for model, model_plan in plan["models"].items():
                for row in model_plan["rows"]:
                    obj = model.objects.get(pk=row["pk"])
                    update_fields = []
                    for field_name in row["changed_fields"]:
                        setattr(obj, field_name, row["after"][field_name])
                        update_fields.append(field_name)
                    if hasattr(obj, "updated_at"):
                        update_fields.append("updated_at")
                    obj.save(update_fields=sorted(set(update_fields)))
                    updated_rows += 1
        return updated_rows

    def _verify_post_apply(self):
        Student = apps.get_model("adminpanel", "Student")
        TrainingProgram = apps.get_model("adminpanel", "TrainingProgram")
        OpenCourseSection = apps.get_model("adminpanel", "OpenCourseSection")
        ScoreRecord = apps.get_model("adminpanel", "ScoreRecord")
        MajorSelectionPeriod = apps.get_model("adminpanel", "MajorSelectionPeriod")
        SubjectRegistrationItem = apps.get_model("student", "SubjectRegistrationItem")
        MajorOrientationPreference = apps.get_model("student", "MajorOrientationPreference")

        old_codes = list(MAPPING.keys())
        result = {
            "remaining_old_student_class": Student.objects.filter(class_name__in=old_codes).count(),
            "remaining_old_program_cohort": TrainingProgram.objects.filter(cohort__in=old_codes).count(),
            "remaining_old_section_cohort": OpenCourseSection.objects.filter(cohort__in=old_codes).count(),
            "remaining_old_major_selection_class": MajorSelectionPeriod.objects.filter(class_name__in=old_codes).count(),
            "score_record_total": ScoreRecord.objects.count(),
            "subject_registration_item_total": SubjectRegistrationItem.objects.count(),
            "open_course_section_total": OpenCourseSection.objects.count(),
            "major_orientation_pref_total": MajorOrientationPreference.objects.count(),
            "sections_by_new_cohort": {},
            "students_by_new_class": {},
            "program_by_new_cohort_year": {},
        }
        for old_code, config in MAPPING.items():
            new_code = config["new_code"]
            year = config["academic_year"]
            result["sections_by_new_cohort"][new_code] = OpenCourseSection.objects.filter(cohort=new_code).count()
            result["students_by_new_class"][new_code] = Student.objects.filter(class_name=new_code).count()
            result["program_by_new_cohort_year"][f"{new_code}|{year}"] = TrainingProgram.objects.filter(
                cohort=new_code, academic_year=year
            ).count()
        return result

    def _print_verify_report(self, verify):
        self.stdout.write("\n=== VERIFY SAU APPLY ===")
        self.stdout.write(
            f"- Còn class cũ trong Student: {verify['remaining_old_student_class']}"
        )
        self.stdout.write(
            f"- Còn cohort cũ trong TrainingProgram: {verify['remaining_old_program_cohort']}"
        )
        self.stdout.write(
            f"- Còn cohort cũ trong OpenCourseSection: {verify['remaining_old_section_cohort']}"
        )
        self.stdout.write(
            f"- Còn class cũ trong MajorSelectionPeriod: {verify['remaining_old_major_selection_class']}"
        )
        self.stdout.write(f"- Tổng ScoreRecord: {verify['score_record_total']}")
        self.stdout.write(f"- Tổng SubjectRegistrationItem: {verify['subject_registration_item_total']}")
        self.stdout.write(f"- Tổng OpenCourseSection: {verify['open_course_section_total']}")
        self.stdout.write(f"- Tổng MajorOrientationPreference: {verify['major_orientation_pref_total']}")
        self.stdout.write("- Section theo cohort mới:")
        self.stdout.write(json.dumps(verify["sections_by_new_cohort"], ensure_ascii=False))
        self.stdout.write("- Student theo class mới:")
        self.stdout.write(json.dumps(verify["students_by_new_class"], ensure_ascii=False))
        self.stdout.write("- CTĐT theo cohort|niên khóa mới:")
        self.stdout.write(json.dumps(verify["program_by_new_cohort_year"], ensure_ascii=False))
