import uuid
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class IdentifierUserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, username, password, **extra_fields):
        if not username:
            raise ValueError('Un identifiant est obligatoire.')
        user = self.model(username=self.model.normalize_username(username), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, username, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)
        return self._create_user(username, password, **extra_fields)

    def create_superuser(self, username, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        if extra_fields.get('is_staff') is not True or extra_fields.get('is_superuser') is not True:
            raise ValueError('Un superutilisateur doit avoir is_staff et is_superuser activés.')
        return self._create_user(username, password, **extra_fields)


class User(AbstractUser):
    email = None
    objects = IdentifierUserManager()
    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = []

    mfa_secret_ciphertext = models.TextField(blank=True, default='')
    mfa_enabled = models.BooleanField(default=False)
    mfa_last_step = models.BigIntegerField(null=True, blank=True)
    mfa_recovery_codes = models.JSONField(default=list, blank=True)
    mfa_failed_attempts = models.PositiveSmallIntegerField(default=0)
    mfa_locked_until = models.DateTimeField(null=True, blank=True)

    class Role(models.TextChoices):
        ADMIN = 'admin', 'Responsable'
        AGENT = 'agent', 'Agent'
        PARENT = 'parent', 'Parent'
        STUDENT = 'student', 'Élève'

    role = models.CharField(max_length=12, choices=Role.choices, default=Role.PARENT)


class Student(models.Model):
    name = models.CharField(max_length=120)
    class_name = models.CharField(max_length=80)
    school = models.CharField(max_length=120)
    active = models.BooleanField(default=True)
    account = models.OneToOneField('User', null=True, blank=True, on_delete=models.SET_NULL, related_name='student_profile', limit_choices_to={'role': 'student'})
    parents = models.ManyToManyField(
        'ParentContact', related_name='children', db_table='parents_eleves',
    )

    def __str__(self):
        return self.name


class Checkpoint(models.Model):
    school = models.CharField(max_length=120, blank=True, default='')
    label = models.CharField(max_length=100)
    kind = models.CharField(max_length=30, default='gate')

    def __str__(self):
        return self.label


class ParentContact(models.Model):
    """Fiche de contact familiale, sans compte ni accès à l’application."""

    name = models.CharField(max_length=160)

    def __str__(self):
        return self.name


class Device(models.Model):
    device_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    active = models.BooleanField(default=True)
    token_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return str(self.device_id)


class DeviceAssignment(models.Model):
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name='assignments')
    checkpoint = models.ForeignKey(Checkpoint, on_delete=models.PROTECT)
    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['starts_at']


class Badge(models.Model):
    class State(models.TextChoices):
        ACTIVE = 'active', 'Actif'
        SUSPENDED = 'suspended', 'Suspendu'
        LOST = 'lost', 'Perdu'
        REVOKED = 'revoked', 'Révoqué'

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='badges')
    badge_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    secret_ciphertext = models.TextField()
    state = models.CharField(max_length=12, choices=State.choices, default=State.ACTIVE)
    issued_at = models.DateTimeField(auto_now_add=True)
    replaced_by = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL)


class BadgePairing(models.Model):
    badge = models.ForeignKey(Badge, on_delete=models.CASCADE, related_name='mobile_pairings')
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['badge', 'expires_at'], name='pass_badge_exp_idx')]


class BadgeUsage(models.Model):
    badge = models.ForeignKey(Badge, on_delete=models.CASCADE, related_name='usages')
    counter = models.PositiveBigIntegerField()
    scan = models.OneToOneField('Scan', on_delete=models.CASCADE, related_name='badge_usage')
    used_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['badge', 'counter'], name='unique_badge_counter_usage')]


class RouteWindow(models.Model):
    class Direction(models.TextChoices):
        ENTRY = 'entry', 'Entrée'
        EXIT = 'exit', 'Sortie'

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='route_windows')
    checkpoint = models.ForeignKey(Checkpoint, on_delete=models.CASCADE)
    sequence = models.PositiveSmallIntegerField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    days = models.JSONField(default=list)
    direction = models.CharField(max_length=8, choices=Direction.choices, default=Direction.ENTRY)
    active = models.BooleanField(default=True)


class RouteWindowException(models.Model):
    window = models.ForeignKey(RouteWindow, on_delete=models.CASCADE, related_name='exceptions')
    date_jour = models.DateField()
    active = models.BooleanField(default=True)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['window', 'date_jour'], name='unique_route_window_exception'),
        ]


class Scan(models.Model):
    class Result(models.TextChoices):
        ACCEPTED = 'accepte', 'Accepté'
        REFUSED = 'refuse', 'Refusé'

    event_id = models.UUIDField()
    badge = models.ForeignKey(Badge, null=True, blank=True, on_delete=models.PROTECT)
    checkpoint = models.ForeignKey(Checkpoint, null=True, blank=True, on_delete=models.PROTECT)
    local_time = models.DateTimeField()
    estimated_time = models.DateTimeField(null=True)
    received_at = models.DateTimeField(auto_now_add=True)
    device_id = models.CharField(max_length=100)
    clock_offset_seconds = models.FloatField(default=0)
    clock_suspect = models.BooleanField(default=False)
    result = models.CharField(max_length=8, choices=Result.choices, default=Result.ACCEPTED)
    device_record = models.ForeignKey(Device, null=True, blank=True, on_delete=models.SET_NULL, related_name='scans')
    server_time = models.DateTimeField(null=True, blank=True)
    direction = models.CharField(max_length=8, choices=RouteWindow.Direction.choices, default=RouteWindow.Direction.ENTRY)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['device_id', 'event_id'], name='unique_device_event'),
        ]


class Anomaly(models.Model):
    class State(models.TextChoices):
        OPEN = 'open', 'À traiter'
        PROVISIONAL = 'provisional', 'Provisoire'
        CAUGHT_UP = 'caught_up', 'Rattrapée'

    student = models.ForeignKey(Student, on_delete=models.CASCADE)
    kind = models.CharField(max_length=40)
    occurred_at = models.DateTimeField()
    scan = models.ForeignKey(Scan, null=True, blank=True, on_delete=models.SET_NULL)
    details = models.CharField(max_length=250, blank=True)
    state = models.CharField(max_length=12, choices=State.choices, default=State.OPEN)
    route_window = models.ForeignKey(RouteWindow, null=True, blank=True, on_delete=models.SET_NULL)
    date_jour = models.DateField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['student', 'kind', 'occurred_at', 'scan'], name='unique_student_anomaly'),
            models.UniqueConstraint(
                fields=['student', 'date_jour', 'route_window', 'kind'],
                condition=models.Q(date_jour__isnull=False, route_window__isnull=False),
                name='unique_student_window_anomaly',
            ),
        ]


class PresenceJournal(models.Model):
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='presence_journal')
    date_jour = models.DateField()
    heure_entree = models.DateTimeField(null=True, blank=True)
    heure_sortie = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['student', 'date_jour'], name='unique_student_presence_day'),
        ]


class OutboxMessage(models.Model):
    parent = models.ForeignKey(ParentContact, on_delete=models.CASCADE)
    anomaly = models.ForeignKey(Anomaly, on_delete=models.CASCADE)
    message = models.CharField(max_length=250)
    state = models.CharField(max_length=16, default='queued')
    reason = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['parent', 'anomaly'], name='unique_parent_anomaly_message')]


class AISummary(models.Model):
    cache_key = models.CharField(max_length=64, unique=True)
    model = models.CharField(max_length=100)
    text = models.TextField()
    stats = models.JSONField()
    origin = models.CharField(max_length=12)
    reason = models.CharField(max_length=200, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    estimated_cost = models.DecimalField(max_digits=9, decimal_places=6, default=0)
    created_at = models.DateTimeField(auto_now_add=True)


class AuditLog(models.Model):
    user = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)


class AIUsageLog(models.Model):
    cache_key = models.CharField(max_length=64)
    model = models.CharField(max_length=100)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    estimated_cost = models.DecimalField(max_digits=9, decimal_places=6, default=0)
    outcome = models.CharField(max_length=16)
    created_at = models.DateTimeField(auto_now_add=True)


class SyncReceipt(models.Model):
    """Ancienne table de suivi conservée pour préserver les bases existantes."""

    class State(models.TextChoices):
        PENDING = 'pending', 'En attente de publication'
        QUEUED = 'queued', 'En file RabbitMQ'
        PROCESSING = 'processing', 'En traitement'
        PROCESSED = 'processed', 'Enregistré en base'
        REJECTED = 'rejected', 'Rejeté'
        FAILED = 'failed', 'Échec définitif'

    event_id = models.UUIDField(unique=True)
    payload = models.JSONField(default=dict, blank=True)
    state = models.CharField(max_length=16, choices=State.choices, default=State.PENDING)
    task_id = models.CharField(max_length=64, blank=True)
    error = models.CharField(max_length=250, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class RevokedAccessToken(models.Model):
    jti = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(auto_now_add=True)


class DeviceClock(models.Model):
    device_id = models.CharField(max_length=100, unique=True)
    offset_seconds = models.FloatField()
    synchronized_at = models.DateTimeField()


class DeviceRateWindow(models.Model):
    device_id = models.CharField(max_length=100)
    window_start = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['device_id', 'window_start'], name='unique_device_rate_window')]
