import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class AIInteraction(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        BLOCKED = "blocked", "Blocked"

    TERMINAL_STATUSES = (Status.SUCCEEDED, Status.FAILED, Status.BLOCKED)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ai_interactions",
    )
    session_id = models.UUIDField(null=True, blank=True)
    feature = models.CharField(max_length=100)
    provider = models.CharField(max_length=100)
    model_name = models.CharField(max_length=100, null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    input_summary = models.TextField(null=True, blank=True)
    output_summary = models.TextField(null=True, blank=True)
    input_token_count = models.PositiveIntegerField(null=True, blank=True)
    output_token_count = models.PositiveIntegerField(null=True, blank=True)
    estimated_cost = models.DecimalField(
        max_digits=12, decimal_places=6, null=True, blank=True
    )
    currency = models.CharField(max_length=3, null=True, blank=True)
    latency_ms = models.PositiveIntegerField(null=True, blank=True)
    error_code = models.CharField(max_length=100, null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    started_at = models.DateTimeField()
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(estimated_cost__isnull=True)
                    | Q(estimated_cost__gte=0)
                ),
                name="ai_interaction_cost_nonnegative",
            ),
            models.CheckConstraint(
                condition=(
                    Q(estimated_cost__isnull=True)
                    | (
                        Q(currency__isnull=False)
                        & Q(currency__regex=r"^[A-Z]{3}$")
                    )
                ),
                name="ai_interaction_cost_currency_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(currency__isnull=True)
                    | Q(currency__regex=r"^[A-Z]{3}$")
                ),
                name="ai_interaction_currency_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="pending", completed_at__isnull=True)
                    | Q(
                        status__in=["succeeded", "failed", "blocked"],
                        completed_at__isnull=False,
                    )
                ),
                name="ai_interaction_completion_consistent",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(status="failed")
                    | (
                        Q(error_code__isnull=False)
                        & ~Q(error_code="")
                    )
                ),
                name="ai_interaction_failure_has_code",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "-created_at"],
                name="ai_interaction_user_idx",
            ),
            models.Index(
                fields=["feature", "status", "-created_at"],
                name="ai_interaction_feature_idx",
            ),
            models.Index(
                fields=["provider", "model_name", "-created_at"],
                name="ai_interaction_provider_idx",
            ),
            models.Index(
                fields=["-created_at"],
                condition=Q(status="failed"),
                name="ai_interaction_failed_idx",
            ),
            models.Index(
                fields=["session_id", "-created_at"],
                name="ai_interaction_session_idx",
            ),
        ]

    def __str__(self):
        return f"{self.feature} ({self.status})"
