from django.db import migrations
import passage.models


def replace_demo_email_logins(apps, schema_editor):
    User = apps.get_model('passage', 'User')
    database = schema_editor.connection.alias
    replacements = (
        ('admin@afric-educ.test', 'admin-demo', 'admin'),
        ('agent@afric-educ.test', 'agent-demo', 'agent'),
    )
    for old_identifier, new_identifier, role in replacements:
        user = User.objects.using(database).filter(
            username=old_identifier, role=role,
        ).first()
        if user is None:
            continue
        if User.objects.using(database).filter(username=new_identifier).exclude(pk=user.pk).exists():
            raise RuntimeError(
                f"Impossible de remplacer l'identifiant de démonstration {old_identifier!r}: "
                f"{new_identifier!r} est déjà utilisé."
            )
        User.objects.using(database).filter(pk=user.pk).update(username=new_identifier)



class Migration(migrations.Migration):
    dependencies = [('passage', '0009_parent_contacts')]

    operations = [
        migrations.RunPython(replace_demo_email_logins, migrations.RunPython.noop),
        migrations.RemoveField(model_name='user', name='email'),
        migrations.AlterModelManagers(
            name='user',
            managers=[('objects', passage.models.IdentifierUserManager())],
        ),
    ]
