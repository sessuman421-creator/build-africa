from django.db import transaction
from django.utils import timezone

from notifications.models import Notification


@transaction.atomic
def create_notification(
    *,
    recipient,
    notification_type,
    title,
    actor=None,
    body=None,
    target_type=None,
    target_id=None,
    payload=None,
):
    return Notification.objects.create(
        recipient=recipient,
        actor=actor,
        notification_type=notification_type,
        title=title,
        body=body,
        target_type=target_type,
        target_id=target_id,
        payload={} if payload is None else payload,
    )


@transaction.atomic
def mark_notification_read(notification, *, recipient):
    locked_notification = Notification.objects.select_for_update().get(
        pk=notification.pk
    )
    if locked_notification.recipient_id != recipient.pk:
        raise PermissionError("Only the notification recipient can mark it as read.")
    if locked_notification.read_at is None:
        locked_notification.read_at = timezone.now()
        locked_notification.save(update_fields=["read_at", "updated_at"])
    return locked_notification
