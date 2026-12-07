from rest_framework import permissions, status
from rest_framework.exceptions import AuthenticationFailed, NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenRefreshView
from drf_spectacular.utils import extend_schema

from accounts.models import ExternalAuthProvider
from accounts.services import (
    authenticate_user,
    link_social_identity,
    register_user,
    sign_in_with_social_identity,
)
from accounts.social_auth import SocialAuthError, verify_social_credential
from api.serializers import (
    LoginSerializer,
    LogoutSerializer,
    RegistrationSerializer,
    AuthTokenResponseSerializer,
    SocialCredentialSerializer,
    SocialLinkResponseSerializer,
    UserSerializer,
)


def _token_response(user, *, response_status=status.HTTP_200_OK):
    refresh = RefreshToken.for_user(user)
    return Response(
        {
            "user": UserSerializer(user).data,
            "refresh": str(refresh),
            "access": str(refresh.access_token),
        },
        status=response_status,
    )


class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(
        request=RegistrationSerializer,
        responses={status.HTTP_201_CREATED: AuthTokenResponseSerializer},
    )
    def post(self, request):
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = register_user(**serializer.validated_data)
        except ValueError as exc:
            raise ValidationError({"email": str(exc)}) from exc
        return _token_response(user, response_status=status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(
        request=LoginSerializer,
        responses={status.HTTP_200_OK: AuthTokenResponseSerializer},
    )
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = authenticate_user(**serializer.validated_data)
        except ValueError as exc:
            raise AuthenticationFailed(str(exc)) from exc
        return _token_response(user)


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        request=LogoutSerializer,
        responses={status.HTTP_204_NO_CONTENT: None},
    )
    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            refresh = RefreshToken(serializer.validated_data["refresh"])
        except TokenError as exc:
            raise ValidationError({"refresh": "The refresh token is invalid."}) from exc

        user_id_claim = api_settings.USER_ID_CLAIM
        if str(refresh.get(user_id_claim)) != str(request.user.pk):
            raise AuthenticationFailed("The refresh token belongs to another account.")
        refresh.blacklist()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CurrentUserView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(responses=UserSerializer)
    def get(self, request):
        return Response(UserSerializer(request.user).data)


class SocialSignInView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(
        request=SocialCredentialSerializer,
        responses={status.HTTP_200_OK: AuthTokenResponseSerializer},
    )
    def post(self, request, provider):
        if provider not in ExternalAuthProvider.Provider.values:
            raise NotFound("Unsupported social identity provider.")
        serializer = SocialCredentialSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            identity = verify_social_credential(provider, data["credential"])
            user = sign_in_with_social_identity(
                identity,
                country_code=data.get("country_code"),
                display_name=data.get("display_name"),
            )
        except (SocialAuthError, ValueError) as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        return _token_response(user)


class SocialLinkView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(
        request=SocialCredentialSerializer,
        responses={status.HTTP_200_OK: SocialLinkResponseSerializer},
    )
    def post(self, request, provider):
        if provider not in ExternalAuthProvider.Provider.values:
            raise NotFound("Unsupported social identity provider.")
        serializer = SocialCredentialSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            identity = verify_social_credential(
                provider, serializer.validated_data["credential"]
            )
            linked_identity = link_social_identity(request.user, identity)
        except (SocialAuthError, ValueError) as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        return Response(
            {
                "provider": linked_identity.provider,
                "linked": True,
            },
            status=status.HTTP_200_OK,
        )


class AuthTokenRefreshView(TokenRefreshView):
    permission_classes = [permissions.AllowAny]
