from django.db import migrations


def clear_non_admin_mfa(apps, schema_editor):
    User = apps.get_model('passage', 'User')
    User.objects.exclude(role='admin').update(
        mfa_secret_ciphertext='',
        mfa_enabled=False,
        mfa_last_step=None,
        mfa_recovery_codes=[],
        mfa_failed_attempts=0,
        mfa_locked_until=None,
    )


class Migration(migrations.Migration):
    dependencies = [('passage', '0014_user_mfa')]

    operations = [migrations.RunPython(clear_non_admin_mfa, migrations.RunPython.noop)]
