import re

from django.db import migrations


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


def backfill_student_class_name(apps, schema_editor):
    Student = apps.get_model("adminpanel", "Student")
    queryset = Student.objects.all().only("id", "student_code", "class_name")
    updates = []
    for student in queryset.iterator(chunk_size=500):
        current = str(getattr(student, "class_name", "") or "").strip()
        if current:
            continue
        inferred = _infer_student_class_name(getattr(student, "student_code", ""))
        if not inferred:
            continue
        student.class_name = inferred
        updates.append(student)
        if len(updates) >= 500:
            Student.objects.bulk_update(updates, ["class_name"])
            updates = []
    if updates:
        Student.objects.bulk_update(updates, ["class_name"])


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0027_backfill_student_academic_year"),
    ]

    operations = [
        migrations.RunPython(backfill_student_class_name, migrations.RunPython.noop),
    ]

