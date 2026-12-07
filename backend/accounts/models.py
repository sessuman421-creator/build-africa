import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models.functions import Lower


class UserManager(BaseUserManager):
    use_in_migrations = True

    @staticmethod
    def normalize_email_address(email):
        if not email:
            raise ValueError("An email address is required.")
        return email.strip().lower()

    def _create_user(self, email, password, **extra_fields):
        email = self.normalize_email_address(email)
        user = self.model(email=email, **extra_fields)
        if password is None:
            user.password = None
        else:
            user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        if password is None:
            raise ValueError("Standard users must have a local password.")
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_social_user(self, email, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, None, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        if password is None:
            raise ValueError("Superusers must have a local password.")
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("account_status", User.AccountStatus.ACTIVE)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superusers must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superusers must have is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    class AccountStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        DEACTIVATED = "deactivated", "Deactivated"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    username = models.CharField(max_length=150, blank=True, null=True)
    password = models.CharField(max_length=128, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    account_status = models.CharField(
        max_length=20, choices=AccountStatus.choices, default=AccountStatus.PENDING
    )
    email_verified_at = models.DateTimeField(null=True, blank=True)
    last_login_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    country_code = models.CharField(max_length=2, null=True, blank=True)
    preferred_locale = models.CharField(max_length=10, null=True, blank=True)
    preferred_timezone = models.CharField(max_length=63, default="UTC")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("email"), name="accounts_user_email_ci_uniq"),
            models.CheckConstraint(
                condition=(
                    models.Q(country_code__isnull=True)
                    | models.Q(country_code__regex=r"^[A-Z]{2}$")
                ),
                name="accounts_user_country_code_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["account_status", "is_active"], name="accounts_user_status_idx"),
        ]

    def check_password(self, raw_password):
        if not self.password:
            return False
        return super().check_password(raw_password)

    def __str__(self):
        return self.email


class ExternalAuthProvider(models.Model):
    class Provider(models.TextChoices):
        GOOGLE = "google", "Google"
        APPLE = "apple", "Apple"
        GITHUB = "github", "GitHub"
        AMAZON = "amazon", "Amazon"
        MICROSOFT = "microsoft", "Microsoft"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="external_providers"
    )
    provider = models.CharField(max_length=20, choices=Provider.choices)
    provider_user_id = models.CharField(max_length=255)
    provider_email = models.EmailField(null=True, blank=True)
    linked_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "provider_user_id"],
                name="accounts_provider_identity_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "provider"], name="accounts_provider_user_idx"),
        ]

    def __str__(self):
        return f"{self.provider}:{self.provider_user_id}"


class Profile(models.Model):
    class ProfileType(models.TextChoices):
        INDIVIDUAL = "individual", "Individual"
        PROFESSIONAL = "professional", "Professional"
        ENTREPRENEUR = "entrepreneur", "Entrepreneur"
        STARTUP_FOUNDER = "startup_founder", "Startup founder"
        INVESTOR = "investor", "Investor"
        ORGANISATION_REPRESENTATIVE = (
            "organisation_representative",
            "Organisation representative",
        )

    class Visibility(models.TextChoices):
        PUBLIC = "public", "Public"
        MEMBERS = "members", "Members"
        PRIVATE = "private", "Private"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="profile"
    )
    display_name = models.CharField(max_length=150)
    headline = models.CharField(max_length=255, blank=True)
    bio = models.TextField(blank=True)
    profile_type = models.CharField(
        max_length=32, choices=ProfileType.choices, default=ProfileType.INDIVIDUAL
    )
    city = models.CharField(max_length=150, blank=True)
    country_code = models.CharField(max_length=2)
    phone_e164 = models.CharField(max_length=16, null=True, blank=True)
    website_url = models.URLField(blank=True)
    linkedin_url = models.URLField(blank=True)
    avatar_url = models.URLField(blank=True)
    skills = ArrayField(models.CharField(max_length=100), blank=True, default=list)
    industries = ArrayField(models.CharField(max_length=100), blank=True, default=list)
    languages = models.JSONField(default=dict, blank=True)
    visibility = models.CharField(
        max_length=10, choices=Visibility.choices, default=Visibility.PUBLIC
    )
    onboarding_completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(display_name__regex=r"[^[:space:]]"),
                name="accounts_profile_display_name_nonblank",
            ),
            models.CheckConstraint(
                condition=models.Q(country_code__regex=r"^[A-Z]{2}$"),
                name="accounts_profile_country_code_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["country_code", "profile_type"], name="accounts_profile_country_idx"),
            models.Index(fields=["visibility"], name="accounts_profile_visible_idx"),
            GinIndex(fields=["skills"], name="acct_profile_skills_gin"),
            GinIndex(fields=["industries"], name="acct_profile_inds_gin"),
        ]

    def __str__(self):
        return self.display_name
