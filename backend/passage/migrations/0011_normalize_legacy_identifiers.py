from django.db import migrations
from django.utils.text import slugify


def normalize_legacy_identifiers(apps, schema_editor):
    User = apps.get_model('passage', 'User')
    database = schema_editor.connection.alias
    for user in User.objects.using(database).filter(username__contains='@').order_by('pk').iterator():
        name = '.'.join(part for part in (user.first_name, user.last_name) if part)
        base = slugify(name, allow_unicode=False).replace('-', '.')[:120]
        if not base:
            base = f'{user.role or "user"}-{user.pk}'
        candidate = base
        if User.objects.using(database).filter(username=candidate).exclude(pk=user.pk).exists():
            candidate = f'{base[:130]}-{user.pk}'
        User.objects.using(database).filter(pk=user.pk).update(username=candidate)


class Migration(migrations.Migration):
    dependencies = [('passage', '0010_identifier_only_accounts')]

    operations = [migrations.RunPython(normalize_legacy_identifiers, migrations.RunPython.noop)]
