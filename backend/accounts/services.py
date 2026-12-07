import hashlib
import re

from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import ExternalAuthProvider, Profile, User
from accounts.social_auth import SocialAuthError, SocialIdentity

_COUNTRY_CODE_PATTERN = re.compile(r"^[A-Z]{2}$")
_BLOCKED_ACCOUNT_STATUSES = {
    User.AccountStatus.SUSPENDED,
    User.AccountStatus.DEACTIVATED,
}


def _validate_country_code(country_code):
    if not isinstance(country_code, str) or not _COUNTRY_CODE_PATTERN.fullmatch(
        country_code
    ):
        raise ValueError("A valid ISO 3166-1 alpha-2 country code is required.")
    return country_code


def _ensure_account_can_authenticate(user):
    if not user.is_active or user.account_status in _BLOCKED_ACCOUNT_STATUSES:
        raise ValueError("This account is not available for sign-in.")


def _display_name(identity, display_name):
    if isinstance(display_name, str) and display_name.strip():
        return display_name.strip()[:150]
    if identity.name:
        return identity.name[:150]
    if identity.email:
        return identity.email.partition("@")[0][:150] or "New member"
    return f"{identity.provider.title()} member"


def _synthetic_email(provider, provider_user_id):
    digest = hashlib.sha256(
        f"{provider}:{provider_user_id}".encode("utf-8")
    ).hexdigest()
    return f"social+{digest}@users.bridgeafrica.invalid"


def _save_provider_identity(user, identity, *, last_used_at):
    provider_email = (
        User.objects.normalize_email_address(identity.email)
        if identity.email
        else None
    )
    existing = ExternalAuthProvider.objects.select_for_update().filter(
        provider=identity.provider,
        provider_user_id=identity.provider_user_id,
    ).first()
    if existing:
        if existing.user_id != user.pk:
            raise ValueError("This provider identity is linked to another account.")
        existing.last_used_at = last_used_at
        if provider_email:
            existing.provider_email = provider_email
        existing.save(update_fields=["provider_email", "last_used_at"])
        return existing

    try:
        with transaction.atomic():
            return ExternalAuthProvider.objects.create(
                user=user,
                provider=identity.provider,
                provider_user_id=identity.provider_user_id,
                provider_email=provider_email,
                last_used_at=last_used_at,
            )
    except IntegrityError:
        existing = ExternalAuthProvider.objects.select_related("user").filter(
            provider=identity.provider,
            provider_user_id=identity.provider_user_id,
        ).first()
        if existing and existing.user_id == user.pk:
            existing.last_used_at = last_used_at
            existing.save(update_fields=["last_used_at"])
            return existing
        if existing:
            raise ValueError(
                "This provider identity is linked to another account."
            ) from None
        raise ValueError("The provider identity could not be linked.") from None


def _update_last_login(user, *, at):
    _ensure_account_can_authenticate(user)
    user.last_login_at = at
    user.save(update_fields=["last_login_at", "updated_at"])


@transaction.atomic
def register_user(*, email, password, display_name, country_code, username=None):
    normalized_email = User.objects.normalize_email_address(email)
    country_code = _validate_country_code(country_code)
    if not isinstance(display_name, str) or not display_name.strip():
        raise ValueError("A display name is required.")
    if User.objects.filter(email__iexact=normalized_email).exists():
        raise ValueError("An account with this email already exists.")

    try:
        with transaction.atomic():
            user = User.objects.create_user(
                normalized_email,
                password,
                username=username,
                country_code=country_code,
            )
    except IntegrityError:
        raise ValueError("An account with this email already exists.") from None

    Profile.objects.create(
        user=user,
        display_name=display_name.strip(),
        country_code=country_code,
    )
    return user


def authenticate_user(*, email, password):
    normalized_email = User.objects.normalize_email_address(email)
    user = User.objects.filter(email=normalized_email).first()
    if user is None or not user.check_password(password):
        raise ValueError("Email or password is incorrect.")
    _ensure_account_can_authenticate(user)
    user.last_login_at = timezone.now()
    user.save(update_fields=["last_login_at", "updated_at"])
    return user


@transaction.atomic
def sign_in_with_social_identity(
    identity: SocialIdentity,
    *,
    country_code=None,
    display_name=None,
):
    if identity.provider not in ExternalAuthProvider.Provider.values:
        raise SocialAuthError("Unsupported social identity provider.")
    if not identity.provider_user_id or len(identity.provider_user_id) > 255:
        raise SocialAuthError("The provider returned an invalid user identifier.")
    if country_code is not None:
        country_code = _validate_country_code(country_code)

    now = timezone.now()
    provider_identity = (
        ExternalAuthProvider.objects.select_for_update()
        .select_related("user")
        .filter(
            provider=identity.provider,
            provider_user_id=identity.provider_user_id,
        )
        .first()
    )
    if provider_identity:
        user = provider_identity.user
        _update_last_login(user, at=now)
        if identity.email:
            provider_identity.provider_email = identity.email
        provider_identity.last_used_at = now
        provider_identity.save(
            update_fields=["provider_email", "last_used_at"]
        )
        return user

    normalized_email = (
        User.objects.normalize_email_address(identity.email)
        if identity.email
        else None
    )
    user = None
    if identity.email_verified and normalized_email:
        user = (
            User.objects.select_for_update()
            .filter(email=normalized_email)
            .first()
        )

    if user is None:
        if country_code is None:
            raise ValueError(
                "country_code is required to create a social account."
            )
        account_email = (
            normalized_email
            if identity.email_verified and normalized_email
            else _synthetic_email(identity.provider, identity.provider_user_id)
        )
        try:
            with transaction.atomic():
                user = User.objects.create_social_user(
                    account_email,
                    country_code=country_code,
                    email_verified_at=(
                        now if identity.email_verified and normalized_email else None
                    ),
                )
        except IntegrityError:
            concurrent_identity = (
                ExternalAuthProvider.objects.select_for_update()
                .select_related("user")
                .filter(
                    provider=identity.provider,
                    provider_user_id=identity.provider_user_id,
                )
                .first()
            )
            if concurrent_identity:
                user = concurrent_identity.user
                _update_last_login(user, at=now)
                concurrent_identity.last_used_at = now
                concurrent_identity.save(update_fields=["last_used_at"])
                return user
            if identity.email_verified and normalized_email:
                user = (
                    User.objects.select_for_update()
                    .filter(email=normalized_email)
                    .first()
                )
            if user is None:
                raise ValueError(
                    "The social account could not be created safely."
                ) from None
    elif identity.email_verified and user.email_verified_at is None:
        user.email_verified_at = now
        user.save(update_fields=["email_verified_at", "updated_at"])

    if not Profile.objects.filter(user=user).exists():
        if country_code is None:
            raise ValueError(
                "country_code is required to complete the account profile."
            )
        Profile.objects.get_or_create(
            user=user,
            defaults={
                "display_name": _display_name(identity, display_name),
                "country_code": country_code,
            },
        )

    _save_provider_identity(user, identity, last_used_at=now)
    _update_last_login(user, at=now)
    return user


@transaction.atomic
def link_social_identity(user, identity: SocialIdentity):
    _ensure_account_can_authenticate(user)
    if identity.provider not in ExternalAuthProvider.Provider.values:
        raise SocialAuthError("Unsupported social identity provider.")
    if not identity.provider_user_id or len(identity.provider_user_id) > 255:
        raise SocialAuthError("The provider returned an invalid user identifier.")

    return _save_provider_identity(
        user,
        identity,
        last_used_at=timezone.now(),
    )
