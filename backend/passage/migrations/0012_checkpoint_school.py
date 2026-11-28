from django.db import migrations, models


def associate_existing_points_when_unambiguous(apps, schema_editor):
    Student = apps.get_model('passage', 'Student')
    Checkpoint = apps.get_model('passage', 'Checkpoint')
    database = schema_editor.connection.alias
    schools = list(
        Student.objects.using(database).filter(active=True)
        .exclude(school='').values_list('school', flat=True).distinct()
    )
    if len(schools) == 1:
        Checkpoint.objects.using(database).filter(school='').update(school=schools[0])


class Migration(migrations.Migration):
    dependencies = [('passage', '0011_normalize_legacy_identifiers')]

    operations = [
        migrations.AddField(
            model_name='checkpoint',
            name='school',
            field=models.CharField(blank=True, default='', max_length=120),
        ),
        migrations.RunPython(associate_existing_points_when_unambiguous, migrations.RunPython.noop),
    ]
