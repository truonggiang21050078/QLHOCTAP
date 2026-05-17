from collections import defaultdict

from django.core.management.base import BaseCommand
from django.db import transaction

from adminpanel.models import (
    AcademicYearCatalog,
    GeneralSetting,
    OpenCourseRegistrationLimit,
    OpenCourseSection,
    Subject,
    TrainingProgram,
    TrainingProgramCourse,
    TrainingProgramElectiveGroup,
)
from student.models import SubjectRegistration
from student.views import _expand_program_academic_years, _normalize_academic_year


class Command(BaseCommand):
    help = "Normalize academic_year fields without generating lớp học phần từ CTĐT."

    def handle(self, *args, **options):
        stats = defaultdict(int)

        with transaction.atomic():
            self._merge_and_normalize_training_programs(stats)
            self._normalize_academic_year_catalog(stats)
            self._normalize_general_settings(stats)
            self._normalize_registration_limits(stats)
            self._normalize_subject_registrations(stats)
            self._normalize_open_course_sections(stats)
            self._sync_academic_year_catalog(stats)

        self.stdout.write(self.style.SUCCESS("Completed academic_year normalization."))
        for key in sorted(stats.keys()):
            self.stdout.write(f"- {key}: {stats[key]}")
        self.stdout.write(
            self.style.WARNING(
                "Skipped adminpanel.Subject.academic_year because this field stores curriculum year levels (1-4), not YYYY-YYYY."
            )
        )

    def _program_group_key(self, program):
        normalized_year = _normalize_academic_year(program.academic_year)
        return (str(program.major or "").strip(), str(program.cohort or "").strip(), normalized_year)

    def _choose_keeper(self, programs):
        ranked = []
        for program in programs:
            ranked.append(
                (
                    TrainingProgramCourse.objects.filter(program=program).count(),
                    TrainingProgramElectiveGroup.objects.filter(program=program).count(),
                    1 if program.is_published else 0,
                    1 if getattr(program, "is_restored", False) else 0,
                    program.updated_at,
                    program.id,
                    program,
                )
            )
        ranked.sort(reverse=True)
        return ranked[0][-1]

    def _merge_group_data(self, keeper, duplicate, stats):
        keeper_groups = {
            str(item.group_code or "").strip(): item
            for item in TrainingProgramElectiveGroup.objects.filter(program=keeper)
        }
        duplicate_group_map = {}

        for group in TrainingProgramElectiveGroup.objects.filter(program=duplicate).order_by("display_order", "id"):
            group_code = str(group.group_code or "").strip()
            existing = keeper_groups.get(group_code)
            if existing:
                duplicate_group_map[group.id] = existing.id
                continue
            group.program = keeper
            group.save(update_fields=["program", "updated_at"])
            keeper_groups[group_code] = group
            duplicate_group_map[group.id] = group.id
            stats["training_program_elective_groups_moved"] += 1

        keeper_subject_ids = set(
            TrainingProgramCourse.objects.filter(program=keeper).values_list("subject_id", flat=True)
        )
        for program_course in TrainingProgramCourse.objects.filter(program=duplicate).order_by("display_order", "id"):
            if program_course.subject_id in keeper_subject_ids:
                stats["training_program_courses_deduplicated"] += 1
                continue
            if program_course.elective_group_id:
                program_course.elective_group_id = duplicate_group_map.get(
                    program_course.elective_group_id,
                    program_course.elective_group_id,
                )
            program_course.program = keeper
            program_course.save(update_fields=["program", "elective_group", "updated_at"])
            keeper_subject_ids.add(program_course.subject_id)
            stats["training_program_courses_moved"] += 1

        if duplicate.is_published and not keeper.is_published:
            keeper.is_published = True
        if getattr(duplicate, "is_restored", False) and not getattr(keeper, "is_restored", False):
            keeper.is_restored = True
        keeper.save(update_fields=["is_published", "is_restored", "updated_at"])

    def _merge_and_normalize_training_programs(self, stats):
        grouped = defaultdict(list)
        for program in TrainingProgram.objects.all().order_by("id"):
            key = self._program_group_key(program)
            grouped[key].append(program)

        keeper_ids = set()
        for (_major, _cohort, normalized_year), programs in grouped.items():
            if not normalized_year:
                continue
            keeper = self._choose_keeper(programs)
            keeper_ids.add(keeper.id)
            for duplicate in programs:
                if duplicate.id == keeper.id:
                    continue
                self._merge_group_data(keeper, duplicate, stats)
                duplicate.delete()
                stats["training_program_duplicates_deleted"] += 1

            if keeper.academic_year != normalized_year:
                keeper.academic_year = normalized_year
                keeper.save(update_fields=["academic_year", "updated_at"])
                stats["training_program_years_normalized"] += 1

        for program in TrainingProgram.objects.exclude(id__in=keeper_ids):
            normalized_year = _normalize_academic_year(program.academic_year)
            if normalized_year and program.academic_year != normalized_year:
                program.academic_year = normalized_year
                program.save(update_fields=["academic_year", "updated_at"])
                stats["training_program_years_normalized"] += 1

    def _normalize_academic_year_catalog(self, stats):
        grouped = defaultdict(list)
        for item in AcademicYearCatalog.objects.all().order_by("id"):
            normalized_year = _normalize_academic_year(item.academic_year)
            key = normalized_year or str(item.academic_year or "").strip()
            grouped[key].append(item)

        for normalized_year, items in grouped.items():
            if not normalized_year:
                continue
            keeper = items[0]
            if keeper.academic_year != normalized_year:
                keeper.academic_year = normalized_year
                keeper.save(update_fields=["academic_year", "updated_at"])
                stats["academic_year_catalog_normalized"] += 1
            for duplicate in items[1:]:
                duplicate.delete()
                stats["academic_year_catalog_duplicates_deleted"] += 1

    def _normalize_general_settings(self, stats):
        for setting in GeneralSetting.objects.all():
            normalized_year = _normalize_academic_year(setting.current_academic_year)
            if normalized_year and setting.current_academic_year != normalized_year:
                setting.current_academic_year = normalized_year
                setting.save(update_fields=["current_academic_year", "updated_at"])
                stats["general_settings_normalized"] += 1

    def _normalize_registration_limits(self, stats):
        grouped = defaultdict(list)
        for item in OpenCourseRegistrationLimit.objects.all().order_by("id"):
            normalized_year = _normalize_academic_year(item.academic_year)
            grouped[(normalized_year, int(item.semester or 0), str(item.cohort or "").strip())].append(item)

        for (normalized_year, _semester, _cohort), items in grouped.items():
            if not normalized_year:
                continue
            keeper = items[0]
            if keeper.academic_year != normalized_year:
                keeper.academic_year = normalized_year
                keeper.save(update_fields=["academic_year", "updated_at"])
                stats["registration_limits_normalized"] += 1
            for duplicate in items[1:]:
                duplicate.delete()
                stats["registration_limits_duplicates_deleted"] += 1

    def _normalize_subject_registrations(self, stats):
        for registration in SubjectRegistration.objects.all():
            normalized_year = _normalize_academic_year(registration.academic_year)
            if normalized_year and registration.academic_year != normalized_year:
                registration.academic_year = normalized_year
                registration.save(update_fields=["academic_year", "updated_at"])
                stats["subject_registrations_normalized"] += 1

    def _normalize_open_course_sections(self, stats):
        for section in OpenCourseSection.objects.all():
            normalized_year = _normalize_academic_year(section.academic_year)
            if normalized_year and section.academic_year != normalized_year:
                section.academic_year = normalized_year
                section.save(update_fields=["academic_year", "updated_at"])
                stats["open_course_sections_normalized"] += 1

    def _sync_academic_year_catalog(self, stats):
        required_years = set()
        for program in TrainingProgram.objects.filter(is_published=True):
            normalized_year = _normalize_academic_year(program.academic_year)
            expanded_years = _expand_program_academic_years(normalized_year)
            if expanded_years:
                required_years.update(expanded_years)
            elif normalized_year:
                required_years.add(normalized_year)

        required_years.update(
            _normalize_academic_year(value)
            for value in OpenCourseSection.objects.values_list("academic_year", flat=True)
            if _normalize_academic_year(value)
        )

        existing = {
            str(item.academic_year or "").strip(): item
            for item in AcademicYearCatalog.objects.all()
        }
        for academic_year in sorted(required_years):
            if academic_year in existing:
                continue
            AcademicYearCatalog.objects.create(academic_year=academic_year)
            stats["academic_year_catalog_created"] += 1

    def _section_class_code(self, program, subject, academic_year, semester):
        year_token = str(academic_year or "").replace("-", "")
        subject_code = str(subject.subject_code or "").strip().upper()
        return f"CTDT{int(program.id)}-{subject_code}-{year_token}-HK{int(semester)}"

    def _seed_open_course_sections(self, stats):
        return
