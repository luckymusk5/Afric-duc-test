from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def migrate_parent_contacts(apps, schema_editor):
    User = apps.get_model("passage", "User")
    Student = apps.get_model("passage", "Student")
    ParentContact = apps.get_model("passage", "ParentContact")
    OutboxMessage = apps.get_model("passage", "OutboxMessage")
    database = schema_editor.connection.alias
    ParentStudent = Student._meta.get_field("parent_contacts").remote_field.through
    legacy_parents = User.objects.using(database).filter(role="parent")

    for user in legacy_parents.iterator():
        name = " ".join(part for part in (user.first_name, user.last_name) if part).strip()
        contact = ParentContact.objects.using(database).create(name=name or user.username)
        student_ids = Student.objects.using(database).filter(parents__id=user.id).values_list("id", flat=True)
        ParentStudent.objects.using(database).bulk_create(
            [ParentStudent(student_id=student_id, parentcontact_id=contact.id) for student_id in student_ids],
            ignore_conflicts=True,
        )
        OutboxMessage.objects.using(database).filter(parent_id=user.id).update(parent_contact_id=contact.id)

    # Les anciens comptes parent deviennent inutilisables : les fiches contact
    # ne disposent plus d’identifiant ni de mot de passe.
    legacy_parents.update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [
        ("passage", "0008_student_numeric_identifiers"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ParentContact",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=160)),
            ],
        ),
        migrations.AddField(
            model_name="student",
            name="parent_contacts",
            field=models.ManyToManyField(
                db_table="parents_eleves",
                related_name="children",
                to="passage.parentcontact",
            ),
        ),
        migrations.AddField(
            model_name="outboxmessage",
            name="parent_contact",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                to="passage.parentcontact",
            ),
        ),
        migrations.RunPython(migrate_parent_contacts, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="outboxmessage",
            name="parent_contact",
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="passage.parentcontact"),
        ),
        migrations.RemoveField(model_name="outboxmessage", name="parent"),
        migrations.RenameField(model_name="outboxmessage", old_name="parent_contact", new_name="parent"),
        migrations.RemoveField(model_name="student", name="parents"),
        migrations.RenameField(model_name="student", old_name="parent_contacts", new_name="parents"),
    ]
