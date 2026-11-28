from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('passage', '0013_badgepairing')]

    operations = [
        migrations.AddField(
            model_name='user', name='mfa_secret_ciphertext',
            field=models.TextField(blank=True, default=''),
        ),
        migrations.AddField(
            model_name='user', name='mfa_enabled',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='user', name='mfa_last_step',
            field=models.BigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='user', name='mfa_recovery_codes',
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name='user', name='mfa_failed_attempts',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='user', name='mfa_locked_until',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
