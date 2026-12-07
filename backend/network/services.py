from django.db import transaction
from django.utils import timezone

from network.models import Connection


@transaction.atomic
def respond_to_connection(connection, *, respondent, status):
    allowed_responses = {
        Connection.Status.ACCEPTED,
        Connection.Status.DECLINED,
        Connection.Status.BLOCKED,
    }
    if status not in allowed_responses:
        raise ValueError("A connection response must be accepted, declined, or blocked.")

    locked_connection = Connection.objects.select_for_update().get(pk=connection.pk)
    if locked_connection.recipient_id != respondent.pk:
        raise PermissionError("Only the connection recipient can respond.")
    if locked_connection.status != Connection.Status.PENDING:
        raise ValueError("Only pending connection requests can be answered.")

    locked_connection.status = status
    locked_connection.responded_at = timezone.now()
    locked_connection.save(update_fields=["status", "responded_at", "updated_at"])
    return locked_connection
