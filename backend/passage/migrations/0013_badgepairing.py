from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('passage', '0012_checkpoint_school')]

    operations = [
        migrations.CreateModel(
            name='BadgePairing',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('token_hash', models.CharField(max_length=64, unique=True)),
                ('expires_at', models.DateTimeField()),
                ('consumed_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('badge', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='mobile_pairings', to='passage.badge')),
            ],
        ),
        migrations.AddIndex(
            model_name='badgepairing',
            index=models.Index(fields=['badge', 'expires_at'], name='pass_badge_exp_idx'),
        ),
    ]
