from django.core.management.base import BaseCommand, CommandError

from adminpanel.models import OpenCourseSection, TrainingProgramCourse


class Command(BaseCommand):
    help = "Seed a few manual open-course sections across two majors so open-course filters can be tested clearly."

    def handle(self, *args, **options):
        sample_specs = [
            {
                "cohort": "28TH01",
                "major": "Công nghệ thông tin",
                "subject_code": "ENG0954",
                "class_code": "MAN28-CNTT-ENG0954-01",
                "academic_year": "2025-2026",
                "semester": 1,
                "instructor_name": "ThS. Nguyen Bao Khang",
                "capacity": 55,
                "room": "B2-201",
                "schedule_text": "Thu 2 (07:00-09:30)",
            },
            {
                "cohort": "28TH01",
                "major": "Công nghệ thông tin",
                "subject_code": "LAW0492",
                "class_code": "MAN28-CNTT-LAW0492-01",
                "academic_year": "2025-2026",
                "semester": 1,
                "instructor_name": "ThS. Le Minh Quan",
                "capacity": 60,
                "room": "A1-104",
                "schedule_text": "Thu 4 (09:40-12:10)",
            },
            {
                "cohort": "28TH01",
                "major": "Kĩ thuật phần mềm",
                "subject_code": "MAT0143",
                "class_code": "MAN28-KTPM-MAT0143-01",
                "academic_year": "2025-2026",
                "semester": 1,
                "instructor_name": "ThS. Tran Gia Huy",
                "capacity": 50,
                "room": "C3-305",
                "schedule_text": "Thu 6 (13:00-15:30)",
            },
        ]

        created_count = 0
        updated_count = 0

        for spec in sample_specs:
            program_course = (
                TrainingProgramCourse.objects.select_related("program", "subject")
                .filter(
                    program__is_published=True,
                    program__cohort__iexact=spec["cohort"],
                    program__major__iexact=spec["major"],
                    subject__subject_code__iexact=spec["subject_code"],
                )
                .order_by("program_id", "id")
                .first()
            )
            if not program_course:
                raise CommandError(
                    f"Cannot find published program course for cohort={spec['cohort']}, major={spec['major']}, subject_code={spec['subject_code']}."
                )

            section, created = OpenCourseSection.objects.update_or_create(
                class_code=spec["class_code"],
                defaults={
                    "subject": program_course.subject,
                    "academic_year": spec["academic_year"],
                    "semester": spec["semester"],
                    "instructor_name": spec["instructor_name"],
                    "capacity": spec["capacity"],
                    "enrolled_count": 0,
                    "room": spec["room"],
                    "schedule_text": spec["schedule_text"],
                    "status": OpenCourseSection.STATUS_OPEN,
                },
            )
            created_count += 1 if created else 0
            updated_count += 0 if created else 1
            self.stdout.write(
                f"- {section.class_code} | program_id={program_course.program_id} | {program_course.subject.subject_code}"
            )

        self.stdout.write(self.style.SUCCESS("Manual open-course filter sample seed completed."))
        self.stdout.write(f"- created: {created_count}")
        self.stdout.write(f"- updated: {updated_count}")
