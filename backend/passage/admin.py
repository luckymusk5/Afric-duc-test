from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User,ParentContact,Student,Checkpoint,Badge,RouteWindow,RouteWindowException,Device,DeviceAssignment,Scan,Anomaly,OutboxMessage,AISummary,AuditLog

@admin.register(User)
class IdentifierUserAdmin(UserAdmin):
    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('Identité', {'fields': ('first_name', 'last_name')}),
        ('Rôle et accès', {'fields': ('role', 'is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Dates', {'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = (
        (None, {'classes': ('wide',), 'fields': ('username', 'password1', 'password2', 'role')}),
    )
    list_display = ('username', 'first_name', 'last_name', 'role', 'is_active')
    search_fields = ('username', 'first_name', 'last_name')
@admin.register(Badge)
class BadgeAdmin(admin.ModelAdmin):
    list_display=('badge_id','student','state','issued_at')
    list_filter=('state',)
    readonly_fields=('badge_id','student','secret_ciphertext','issued_at','replaced_by')
    exclude=('secret_ciphertext',)

for model in [ParentContact,Student,Checkpoint,RouteWindow,RouteWindowException,Device,DeviceAssignment,Scan,Anomaly,OutboxMessage,AISummary,AuditLog]: admin.site.register(model)


def _mfa_required_admin_permission(request):
    user = request.user
    return bool(
        user.is_active and user.is_staff
        and request.session.get('mfa_verified_user_id') == user.pk
    )


# Django Admin shares the browser's session cookie; its password-only login must
# never grant admin access or create an API-authorized session by itself.
admin.site.has_permission = _mfa_required_admin_permission
