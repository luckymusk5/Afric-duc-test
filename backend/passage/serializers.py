from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from datetime import time
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from .models import Student, ParentContact, Checkpoint, Badge, Scan, Anomaly, OutboxMessage
from .models import RouteWindow
from .badge_security import create_badge
from .auth_mfa import verify_and_consume_user_code


def _ensure_default_entry_window(student):
    checkpoint = Checkpoint.objects.filter(label__iexact='Portail entrée').first()
    if checkpoint and not RouteWindow.objects.filter(
        student=student, checkpoint=checkpoint, direction=RouteWindow.Direction.ENTRY, active=True,
    ).exists():
        RouteWindow.objects.create(
            student=student, checkpoint=checkpoint, sequence=1,
            start_time=time(7, 0), end_time=time(7, 45), days=[1, 2, 3, 4, 5],
            direction=RouteWindow.Direction.ENTRY,
        )


def _next_student_identifier():
    """Allocate a year-prefixed student login ID while serializing admin enrollments."""
    User = get_user_model()
    User.objects.select_for_update().filter(role=User.Role.ADMIN).order_by('pk').first()
    year = str(timezone.localdate().year)
    used = User.objects.filter(
        role=User.Role.STUDENT, username__startswith=year,
    ).values_list('username', flat=True)
    sequence = max(
        (int(value[4:]) for value in used if len(value) == 8 and value[4:].isdigit()),
        default=0,
    ) + 1
    while sequence <= 9999:
        identifier = f'{year}{sequence:04d}'
        if not User.objects.filter(username=identifier).exists():
            return identifier
        sequence += 1
    raise serializers.ValidationError('La séquence d’identifiants élèves de cette année est épuisée.')


class ValidatedPasswordField(serializers.CharField):
    def __init__(self, **kwargs):
        kwargs.setdefault('max_length', 1024)
        super().__init__(min_length=8, write_only=True, trim_whitespace=False, **kwargs)

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        try:
            validate_password(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from error
        return value


class SessionLoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150, allow_blank=False, trim_whitespace=True)
    password = serializers.CharField(max_length=1024, allow_blank=False, trim_whitespace=False, write_only=True)


class BoundedTokenObtainPairSerializer(TokenObtainPairSerializer):
    password = serializers.CharField(max_length=1024, allow_blank=False, trim_whitespace=False, write_only=True)
    mfa_code = serializers.CharField(max_length=32, required=False, allow_blank=False, write_only=True)

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['mfa_verified'] = False
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        if self.user.role == get_user_model().Role.PARENT:
            raise serializers.ValidationError('Identifiant ou mot de passe invalide.')
        if self.user.role == get_user_model().Role.ADMIN:
            if not self.user.mfa_enabled or not verify_and_consume_user_code(
                self.user.pk, attrs.get('mfa_code', ''),
            ):
                raise serializers.ValidationError('Code MFA invalide ou MFA non configuré. Connectez-vous à la session sécurisée pour terminer la configuration.')
            refresh = self.get_token(self.user)
            refresh['mfa_verified'] = True
            data['refresh'] = str(refresh)
            data['access'] = str(refresh.access_token)
        return data


class MFATokenRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        try:
            token = RefreshToken(attrs['refresh'])
        except Exception as error:
            raise serializers.ValidationError('Session expirée. Reconnectez-vous avec votre MFA.') from error
        User = get_user_model()
        user = User.objects.filter(pk=token.get('user_id'), is_active=True).first()
        if user is None:
            raise serializers.ValidationError('Session expirée. Reconnectez-vous.')
        if user.role == User.Role.ADMIN and token.get('mfa_verified') is not True:
            raise serializers.ValidationError('Ce jeton a été émis sans MFA. Reconnectez-vous avec votre MFA.')
        return super().validate(attrs)


class DeviceStateSerializer(serializers.Serializer):
    active = serializers.BooleanField()


class BadgeStateSerializer(serializers.Serializer):
    state = serializers.ChoiceField(choices=Badge.State.choices)


class ParentProvisionSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=160, allow_blank=False)


class ParentContactSerializer(serializers.ModelSerializer):
    name = serializers.CharField(max_length=160, allow_blank=False, trim_whitespace=True)

    class Meta:
        model = ParentContact
        fields = ['id', 'name']


class StudentProvisionSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    class_name = serializers.CharField(max_length=80)
    school = serializers.CharField(max_length=120)
    active = serializers.BooleanField(default=True)
    password = ValidatedPasswordField(required=False, allow_blank=True)
    parent_id = serializers.IntegerField(required=False, min_value=1)
    new_parent = ParentProvisionSerializer(required=False)

    def validate(self, attrs):
        name = attrs.get('name', '').strip()
        class_name = attrs.get('class_name', '').strip()
        school = attrs.get('school', '').strip()
        if Student.objects.filter(
            name__iexact=name, class_name__iexact=class_name, school__iexact=school,
        ).exists():
            raise serializers.ValidationError(
                {'name': 'Un élève portant ce nom est déjà inscrit dans cette classe et cet établissement.'}
            )
        existing_parent = attrs.get('parent_id')
        new_parent = attrs.get('new_parent')
        if bool(existing_parent) == bool(new_parent):
            raise serializers.ValidationError(
                'Sélectionnez un parent existant ou renseignez son nom pour en créer un.'
            )
        if existing_parent and not ParentContact.objects.filter(pk=existing_parent).exists():
            raise serializers.ValidationError({'parent_id': 'Le parent est invalide.'})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        User = get_user_model()
        parent_id = validated_data.pop('parent_id', None)
        parent_data = validated_data.pop('new_parent', None)
        password = validated_data.pop('password', None)
        if parent_id:
            parent = ParentContact.objects.select_for_update().get(pk=parent_id)
        elif parent_data:
            parent, _ = ParentContact.objects.get_or_create(
                name__iexact=parent_data['name'].strip(),
                defaults={'name': parent_data['name'].strip()},
            )
        else:
            parent = None
        account = User.objects.create_user(
            username=_next_student_identifier(),
            password=password or None,
            first_name=validated_data['name'],
            role=User.Role.STUDENT,
        )
        student = Student.objects.create(account=account, **validated_data)
        if parent:
            student.parents.add(parent)
        create_badge(student)  # Never return the badge secret to the admin UI.
        _ensure_default_entry_window(student)
        return student


class AccountProvisionSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150, allow_blank=False, trim_whitespace=True)
    password = ValidatedPasswordField()
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)

    def validate_username(self, value):
        if not value.replace('.', '').replace('-', '').replace('_', '').isalnum():
            raise serializers.ValidationError(
                'Utilisez un identifiant composé de lettres, chiffres, points, tirets ou tirets bas.'
            )
        if get_user_model().objects.filter(username=value).exists():
            raise serializers.ValidationError('Cet identifiant est déjà utilisé.')
        return value


class AdminAccountSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()

    class Meta:
        model = get_user_model()
        fields = ['id', 'name', 'username', 'first_name', 'last_name', 'date_joined', 'is_active']

    def get_name(self, obj):
        return obj.get_full_name() or obj.username


class StudentSerializer(serializers.ModelSerializer):
    has_account = serializers.SerializerMethodField()
    login_identifier = serializers.SerializerMethodField()
    parents = serializers.SerializerMethodField()
    parent_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), write_only=True, required=False,
    )
    login_password = ValidatedPasswordField(required=False)

    class Meta:
        model = Student
        fields = ['id', 'name', 'class_name', 'school', 'active', 'has_account', 'login_identifier', 'parents', 'parent_ids', 'login_password']
        read_only_fields = ['has_account']

    def get_has_account(self, obj):
        return obj.account_id is not None

    def get_login_identifier(self, obj):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if not obj.account_id or not user or not user.is_authenticated:
            return None
        if user.role == 'admin' or (user.role == 'student' and obj.account_id == user.pk):
            return obj.account.username
        return None

    def get_parents(self, obj):
        parents = obj.parents.all()
        return [
            {'id': parent.id, 'name': parent.name}
            for parent in parents.order_by('name', 'id')
        ]

    def validate(self, attrs):
        if self.instance and self.instance.account_id and attrs.get('login_password'):
            raise serializers.ValidationError({'login_password': 'Un compte élève existe déjà pour cet élève.'})
        parent_ids = attrs.get('parent_ids')
        if parent_ids is not None:
            if not parent_ids or len(parent_ids) != len(set(parent_ids)):
                raise serializers.ValidationError({'parent_ids': 'Au moins un parent distinct est obligatoire.'})
            parents = ParentContact.objects.filter(pk__in=parent_ids)
            if parents.count() != len(parent_ids):
                raise serializers.ValidationError({'parent_ids': 'Un ou plusieurs comptes parents sont invalides.'})
        if self.instance and not self.instance.parents.exists() and not parent_ids:
            raise serializers.ValidationError({'parent_ids': 'L’élève doit être lié à au moins un parent.'})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        password = validated_data.pop('login_password', None)
        student = super().create(validated_data)
        if password:
            User = get_user_model()
            student.account = User.objects.create_user(username=_next_student_identifier(), password=password, role='student', first_name=student.name)
            student.save(update_fields=['account'])
            _ensure_default_entry_window(student)
            if not student.badges.filter(state=Badge.State.ACTIVE).exists():
                create_badge(student)
        return student

    @transaction.atomic
    def update(self, instance, validated_data):
        parent_ids = validated_data.pop('parent_ids', None)
        password = validated_data.pop('login_password', None)
        student = super().update(instance, validated_data)
        if parent_ids is not None:
            student.parents.set(parent_ids)
        if password:
            User = get_user_model()
            student.account = User.objects.create_user(username=_next_student_identifier(), password=password, role='student', first_name=student.name)
            student.save(update_fields=['account'])
            _ensure_default_entry_window(student)
            if not student.badges.filter(state=Badge.State.ACTIVE).exists():
                create_badge(student)
        if not student.parents.exists():
            raise serializers.ValidationError({'parent_ids': 'Chaque élève doit être lié à au moins un parent.'})
        return student


class CheckpointSerializer(serializers.ModelSerializer):
    school = serializers.CharField(max_length=120, allow_blank=False, trim_whitespace=True)

    class Meta:
        model = Checkpoint
        fields = '__all__'

    def validate_school(self, value):
        if not Student.objects.filter(school=value).exists():
            raise serializers.ValidationError('Choisissez un établissement déjà enregistré dans la base.')
        return value


class ScanInputSerializer(serializers.Serializer):
    eventId = serializers.UUIDField()
    token = serializers.CharField(max_length=80, trim_whitespace=False)
    checkpointId = serializers.IntegerField(min_value=1)
    localTime = serializers.DateTimeField()
    estimatedTime = serializers.DateTimeField()
    deviceId = serializers.CharField(max_length=100, trim_whitespace=True)
    clockOffsetSeconds = serializers.FloatField(min_value=-86400, max_value=86400)


class DeviceTimeSyncSerializer(serializers.Serializer):
    deviceId = serializers.CharField(max_length=100, trim_whitespace=True)
    localTime = serializers.DateTimeField()


class PassageSyncEventSerializer(serializers.Serializer):
    event_id = serializers.UUIDField()
    token = serializers.CharField(max_length=80, trim_whitespace=False, allow_blank=False)
    local_time = serializers.DateTimeField()
    est_time = serializers.DateTimeField()


class DeviceEnrollmentSerializer(serializers.Serializer):
    checkpoint_id = serializers.IntegerField(write_only=True, min_value=1)
    device_id = serializers.UUIDField(required=False)


class ScanSerializer(serializers.ModelSerializer):
    checkpoint = serializers.CharField(source='checkpoint.label', read_only=True)

    class Meta:
        model = Scan
        fields = ['id', 'event_id', 'checkpoint', 'local_time', 'estimated_time', 'received_at', 'device_id', 'clock_suspect']


class BadgeSerializer(serializers.ModelSerializer):
    student_id = serializers.IntegerField(read_only=True)
    replaced_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Badge
        fields = ['badge_id', 'student_id', 'state', 'issued_at', 'replaced_by_id']


class AnomalySerializer(serializers.ModelSerializer):
    student = StudentSerializer(read_only=True)

    class Meta:
        model = Anomaly
        fields = ['id', 'student', 'kind', 'occurred_at', 'details', 'state']


class MessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = OutboxMessage
        fields = ['id', 'message', 'state', 'reason', 'created_at']
