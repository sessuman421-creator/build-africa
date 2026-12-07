import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class Notification(models.Model):
    class NotificationType(models.TextChoices):
        CONNECTION = "connection", "Connection"
        APPLICATION = "application", "Application"
        MESSAGE = "message", "Message"
        COMMUNITY = "community", "Community"
        MENTORSHIP = "mentorship", "Mentorship"
        SYSTEM = "system", "System"

    class DeliveryStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        SKIPPED = "skipped", "Skipped"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="triggered_notifications",
    )
    notification_type = models.CharField(max_length=20, choices=NotificationType.choices)
    title = models.CharField(max_length=255)
    body = models.TextField(null=True, blank=True)
    target_type = models.CharField(max_length=100, null=True, blank=True)
    target_id = models.UUIDField(null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    delivery_status = models.CharField(
        max_length=20, choices=DeliveryStatus.choices, default=DeliveryStatus.PENDING
    )
    delivered_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["recipient", "read_at", "created_at"],
                name="notifications_read_history_idx",
            ),
            models.Index(
                fields=["recipient", "created_at"],
                name="notifications_history_idx",
            ),
            models.Index(
                fields=["recipient", "-created_at"],
                condition=Q(read_at__isnull=True),
                name="notifications_unread_idx",
            ),
            models.Index(fields=["delivery_status"], name="notifications_delivery_idx"),
            models.Index(
                fields=["target_type", "target_id"],
                name="notifications_target_idx",
            ),
        ]

    def __str__(self):
        return f"{self.notification_type}: {self.title}"
