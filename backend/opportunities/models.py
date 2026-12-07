import uuid

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models


class Opportunity(models.Model):
    class OpportunityType(models.TextChoices):
        JOB = "job", "Job"
        INTERNSHIP = "internship", "Internship"
        GRANT = "grant", "Grant"
        INVESTMENT = "investment", "Investment"
        ACCELERATOR = "accelerator", "Accelerator"
        CONTRACT = "contract", "Contract"
        PARTNERSHIP = "partnership", "Partnership"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        PAUSED = "paused", "Paused"
        CLOSED = "closed", "Closed"
        CANCELLED = "cancelled", "Cancelled"

    class LocationType(models.TextChoices):
        ONSITE = "onsite", "On-site"
        REMOTE = "remote", "Remote"
        HYBRID = "hybrid", "Hybrid"

    class ExperienceLevel(models.TextChoices):
        ENTRY = "entry", "Entry"
        MID = "mid", "Mid"
        SENIOR = "senior", "Senior"
        LEADERSHIP = "leadership", "Leadership"
        ANY = "any", "Any"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_opportunities",
    )
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="opportunities",
    )
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255)
    opportunity_type = models.CharField(max_length=20, choices=OpportunityType.choices)
    description = models.TextField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    country_codes = ArrayField(
        models.CharField(max_length=2), blank=True, default=list
    )
    location_type = models.CharField(max_length=10, choices=LocationType.choices)
    city = models.CharField(max_length=100, null=True, blank=True)
    industry = models.CharField(max_length=100, null=True, blank=True)
    experience_level = models.CharField(
        max_length=20, choices=ExperienceLevel.choices
    )
    currency = models.CharField(max_length=3, null=True, blank=True)
    budget_min = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    budget_max = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    application_deadline = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(budget_min__isnull=True)
                    | models.Q(budget_max__isnull=True)
                    | models.Q(budget_max__gte=models.F("budget_min"))
                ),
                name="opportunities_budget_order_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(budget_min__isnull=True, budget_max__isnull=True)
                    | (
                        models.Q(currency__isnull=False)
                        & models.Q(currency__regex=r"^[A-Z]{3}$")
                    )
                ),
                name="opportunities_budget_currency_valid",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(currency__isnull=True)
                    | models.Q(currency__regex=r"^[A-Z]{3}$")
                ),
                name="opportunities_currency_format_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["status", "published_at"], name="opps_status_pub_idx"
            ),
            models.Index(
                fields=["opportunity_type", "status"], name="opps_type_status_idx"
            ),
            models.Index(
                fields=["organisation", "status"], name="opps_org_status_idx"
            ),
            models.Index(
                fields=["creator", "created_at"], name="opps_creator_created_idx"
            ),
            models.Index(
                fields=["application_deadline", "status"],
                name="opps_deadline_status_idx",
            ),
            GinIndex(fields=["country_codes"], name="opps_country_codes_gin"),
        ]

    def __str__(self):
        return self.title


class Application(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        UNDER_REVIEW = "under_review", "Under review"
        SHORTLISTED = "shortlisted", "Shortlisted"
        ACCEPTED = "accepted", "Accepted"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    opportunity = models.ForeignKey(
        Opportunity, on_delete=models.CASCADE, related_name="applications"
    )
    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="applications",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    cover_message = models.TextField(null=True, blank=True)
    form_data = models.JSONField(default=dict, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_applications",
    )
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["opportunity", "applicant"],
                name="opps_application_applicant_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["opportunity", "status"], name="opps_app_op_status_idx"
            ),
            models.Index(
                fields=["applicant", "status"], name="opps_app_user_status_idx"
            ),
            models.Index(fields=["created_at"], name="opps_app_created_idx"),
        ]

    def __str__(self):
        return f"{self.applicant} - {self.opportunity}"
