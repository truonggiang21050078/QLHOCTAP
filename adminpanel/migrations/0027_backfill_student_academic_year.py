import re

from django.db import migrations


def _infer_student_academic_year(student_code="", class_name=""):
    code_text = str(student_code or "").strip().upper()
    class_text = str(class_name or "").strip().upper()
    start_year = 0

    code_full = re.match(r"^20(\d{2})", code_text)
    if code_full:
        start_year = 2000 + int(code_full.group(1))
    else:
        code_short = re.match(r"^(\d{2})", code_text)
        if code_short:
            start_year = 2000 + int(code_short.group(1))

    if start_year <= 0:
        class_full = re.search(r"\b(20\d{2})\b", class_text)
        if class_full:
            start_year = int(class_full.group(1))
        else:
            class_short = re.search(r"\bK?(\d{2})(?:TH\d{2})?\b", class_text, flags=re.IGNORECASE)
            if class_short:
                start_year = 2000 + int(class_short.group(1))

    if 2000 <= start_year <= 2100:
        return f"{start_year}-{start_year + 4}"
    return ""


def backfill_student_academic_year(apps, schema_editor):
    Student = apps.get_model("adminpanel", "Student")
    queryset = Student.objects.all().only("id", "student_code", "class_name", "academic_year")
    updates = []
    for student in queryset.iterator(chunk_size=500):
        current = str(getattr(student, "academic_year", "") or "").strip()
        if current:
            continue
        inferred = _infer_student_academic_year(
            student_code=getattr(student, "student_code", ""),
            class_name=getattr(student, "class_name", ""),
        )
        if not inferred:
            continue
        student.academic_year = inferred
        updates.append(student)
        if len(updates) >= 500:
            Student.objects.bulk_update(updates, ["academic_year"])
            updates = []

    if updates:
        Student.objects.bulk_update(updates, ["academic_year"])


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0026_student_academic_year"),
    ]

    operations = [
        migrations.RunPython(backfill_student_academic_year, migrations.RunPython.noop),
    ]

