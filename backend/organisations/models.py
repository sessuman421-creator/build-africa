import uuid

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models


class Organisation(models.Model):
    class OrganisationType(models.TextChoices):
        BUSINESS = "business", "Business"
        STARTUP = "startup", "Startup"
        INVESTOR = "investor", "Investor"
        NGO = "ngo", "NGO"
        INSTITUTION = "institution", "Institution"
        OTHER = "other", "Other"

    class SizeBand(models.TextChoices):
        MICRO = "micro", "Micro"
        SMALL = "small", "Small"
        MEDIUM = "medium", "Medium"
        LARGE = "large", "Large"
        ENTERPRISE = "enterprise", "Enterprise"

    class VerificationStatus(models.TextChoices):
        UNVERIFIED = "unverified", "Unverified"
        PENDING = "pending", "Pending"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="owned_organisations",
    )
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True)
    organisation_type = models.CharField(
        max_length=20, choices=OrganisationType.choices
    )
    description = models.TextField(blank=True)
    country_code = models.CharField(max_length=2)
    countries_of_operation = ArrayField(
        models.CharField(max_length=2), blank=True, default=list
    )
    city = models.CharField(max_length=150, blank=True)
    website_url = models.URLField(blank=True)
    logo_url = models.URLField(blank=True)
    industry = models.CharField(max_length=100, blank=True)
    size_band = models.CharField(
        max_length=20, choices=SizeBand.choices, blank=True, null=True
    )
    verification_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.UNVERIFIED,
    )
    registration_number = models.CharField(max_length=100, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(country_code__regex=r"^[A-Z]{2}$"),
                name="organisations_country_code_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["country_code", "organisation_type"],
                name="organisations_country_type_idx",
            ),
            models.Index(
                fields=["verification_status"],
                name="organisations_verification_idx",
            ),
            GinIndex(
                fields=["countries_of_operation"],
                name="org_countries_ops_gin",
            ),
        ]

    def __str__(self):
        return self.name


class OrganisationMember(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        ADMIN = "admin", "Admin"
        MANAGER = "manager", "Manager"
        MEMBER = "member", "Member"
        VIEWER = "viewer", "Viewer"

    class Status(models.TextChoices):
        INVITED = "invited", "Invited"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        REMOVED = "removed", "Removed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        Organisation, on_delete=models.CASCADE, related_name="memberships"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="organisation_memberships",
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.INVITED
    )
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    joined_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["organisation", "user"],
                name="organisations_member_user_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "status"], name="organisations_member_user_idx"
            ),
            models.Index(
                fields=["organisation", "status"],
                name="organisations_member_org_idx",
            ),
        ]

    def __str__(self):
        return f"{self.user} - {self.organisation}"
