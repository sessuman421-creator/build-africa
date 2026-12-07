import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Greatest, Least


class Connection(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        BLOCKED = "blocked", "Blocked"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_connections",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_connections",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    message = models.TextField(null=True, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(requester=models.F("recipient")),
                name="network_connection_not_self",
            ),
            models.UniqueConstraint(
                Least("requester", "recipient"),
                Greatest("requester", "recipient"),
                name="network_connection_pair_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["recipient", "status", "-created_at"],
                name="network_conn_inbox_idx",
            ),
            models.Index(
                fields=["requester", "status", "-created_at"],
                name="network_conn_sent_idx",
            ),
        ]

    def __str__(self):
        return f"{self.requester} - {self.recipient} ({self.status})"
