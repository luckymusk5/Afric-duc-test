"""TOTP and recovery-code helpers for the sign-in MFA flow."""
import base64
import hashlib
import hmac
import secrets
import struct
from datetime import timedelta
from urllib.parse import quote, urlencode

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone


ISSUER = 'AfricEduc'
TOTP_PERIOD = 30
TOTP_DIGITS = 6


def _fernet():
    key = hashlib.sha256((settings.SECRET_KEY + ':africeduc-login-mfa-v1').encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_mfa_secret(secret):
    return _fernet().encrypt(secret.encode('ascii')).decode('ascii')


def decrypt_mfa_secret(ciphertext):
    if not ciphertext:
        return ''
    try:
        return _fernet().decrypt(ciphertext.encode('ascii')).decode('ascii')
    except (InvalidToken, ValueError, UnicodeError):
        return ''


def new_mfa_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode('ascii').rstrip('=')


def provisioning_uri(username, secret):
    # Keep the enrollment URI below the in-project QR encoder's 192-byte limit.
    label = quote(f'{ISSUER}:{username[:12]}', safe='')
    query = urlencode({
        'secret': secret,
        'issuer': ISSUER,
        'algorithm': 'SHA1',
        'digits': TOTP_DIGITS,
        'period': TOTP_PERIOD,
    })
    return f'otpauth://totp/{label}?{query}'


def _code_at(secret, step):
    padded = secret + ('=' * (-len(secret) % 8))
    key = base64.b32decode(padded, casefold=True)
    digest = hmac.new(key, struct.pack('>Q', step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0f
    binary = struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7fffffff
    return f'{binary % (10 ** TOTP_DIGITS):0{TOTP_DIGITS}d}'


def matching_totp_step(secret, code, last_step=None, now=None):
    if not isinstance(code, str) or len(code) != TOTP_DIGITS or not code.isdigit():
        return None
    current = int((now or timezone.now()).timestamp()) // TOTP_PERIOD
    # Allow one adjacent 30-second step for normal clock drift, while rejecting replay.
    for step in (current - 1, current, current + 1):
        if step >= 0 and (last_step is None or step > last_step):
            if hmac.compare_digest(_code_at(secret, step), code):
                return step
    return None


def create_recovery_codes(count=10):
    codes = [f'{secrets.token_hex(4)}-{secrets.token_hex(4)}' for _ in range(count)]
    return codes, [make_password(code) for code in codes]


def consume_recovery_code(stored_hashes, submitted_code):
    if not isinstance(submitted_code, str) or len(submitted_code) > 32:
        return None
    for index, encoded in enumerate(stored_hashes):
        if check_password(submitted_code.strip().lower(), encoded):
            return index
    return None


@transaction.atomic
def verify_and_consume_user_code(user_id, submitted_code):
    user = get_user_model().objects.select_for_update().get(pk=user_id)
    now = timezone.now()
    if user.mfa_locked_until and user.mfa_locked_until > now:
        return False
    secret = decrypt_mfa_secret(user.mfa_secret_ciphertext)
    step = matching_totp_step(secret, submitted_code, user.mfa_last_step) if secret else None
    recovery_index = None if step is not None else consume_recovery_code(
        user.mfa_recovery_codes, submitted_code,
    )
    if step is None and recovery_index is None:
        user.mfa_failed_attempts += 1
        if user.mfa_failed_attempts >= 5:
            user.mfa_failed_attempts = 0
            user.mfa_locked_until = now + timedelta(minutes=10)
        user.save(update_fields=['mfa_failed_attempts', 'mfa_locked_until'])
        return False
    if recovery_index is not None:
        user.mfa_recovery_codes.pop(recovery_index)
    if step is not None:
        user.mfa_last_step = step
    user.mfa_failed_attempts = 0
    user.mfa_locked_until = None
    user.save(update_fields=[
        'mfa_recovery_codes', 'mfa_last_step', 'mfa_failed_attempts', 'mfa_locked_until',
    ])
    return True
