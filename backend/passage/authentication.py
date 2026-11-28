from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework.authentication import SessionAuthentication
from .models import RevokedAccessToken


class MFASessionAuthentication(SessionAuthentication):
    """Require MFA for administrators while allowing ordinary user sessions."""

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return None
        user, auth = result
        if user.role == 'admin' and request.session.get('mfa_verified_user_id') != user.pk:
            return None
        return user, auth


class RevocableJWTAuthentication(JWTAuthentication):
    def get_validated_token(self,raw_token):
        token=super().get_validated_token(raw_token)
        if RevokedAccessToken.objects.filter(jti=token.get('jti')).exists():
            from rest_framework_simplejwt.exceptions import InvalidToken
            raise InvalidToken('Session expirée.')
        return token

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if user.role == 'parent':
            from rest_framework_simplejwt.exceptions import InvalidToken
            raise InvalidToken('Ce profil ne dispose pas d’un accès à l’application.')
        if user.role == 'admin' and validated_token.get('mfa_verified') is not True:
            from rest_framework_simplejwt.exceptions import InvalidToken
            raise InvalidToken('Une authentification MFA est requise pour ce compte.')
        return user
