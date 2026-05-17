from django.db import migrations


def _repair_examschedule_subject_id_schema(apps, schema_editor):
    connection = schema_editor.connection
    introspection = connection.introspection
    table_name = "adminpanel_examschedule"
    section_table = "adminpanel_opencoursesection"

    with connection.cursor() as cursor:
        table_names = set(introspection.table_names(cursor))
    if table_name not in table_names:
        return

    def get_columns():
        with connection.cursor() as cursor:
            description = introspection.get_table_description(cursor, table_name)
        columns = set()
        for column in description or []:
            name = str(getattr(column, "name", "") or "").strip()
            if name:
                columns.add(name)
        return columns

    columns = get_columns()
    qn = schema_editor.quote_name
    quoted_table = qn(table_name)

    if "subject_id" not in columns and "subject" in columns:
        with connection.cursor() as cursor:
            cursor.execute(
                f"ALTER TABLE {quoted_table} RENAME COLUMN {qn('subject')} TO {qn('subject_id')}"
            )
        columns = get_columns()

    if "subject_id" not in columns:
        with connection.cursor() as cursor:
            cursor.execute(
                f"ALTER TABLE {quoted_table} ADD COLUMN {qn('subject_id')} bigint NULL"
            )
        columns = get_columns()

    if "subject_id" in columns and "section_id" in columns and section_table in table_names:
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                UPDATE {quoted_table}
                SET {qn('subject_id')} = (
                    SELECT sec.{qn('subject_id')}
                    FROM {qn(section_table)} sec
                    WHERE sec.{qn('id')} = {quoted_table}.{qn('section_id')}
                )
                WHERE {qn('subject_id')} IS NULL
                  AND {qn('section_id')} IS NOT NULL
                """
            )

    try:
        with connection.cursor() as cursor:
            constraints = introspection.get_constraints(cursor, table_name)
        has_subject_id_index = any(
            ("subject_id" in (detail.get("columns") or []))
            and bool(detail.get("index") or detail.get("foreign_key"))
            for detail in (constraints or {}).values()
        )
        if not has_subject_id_index:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"CREATE INDEX {qn('idx_examschedule_subject_id')} ON {quoted_table} ({qn('subject_id')})"
                )
    except Exception:
        # Bỏ qua lỗi tạo index để migration không chặn môi trường đã có index tên khác.
        pass


class Migration(migrations.Migration):
    dependencies = [
        ("adminpanel", "0040_subject_total_periods_subject_course_type"),
    ]

    operations = [
        migrations.RunPython(
            _repair_examschedule_subject_id_schema,
            reverse_code=migrations.RunPython.noop,
        ),
    ]

