from django.db import transaction
from django.utils import timezone
from django.contrib.auth import get_user_model

from messaging.models import (
    Conversation,
    ConversationParticipant,
    Message,
)


@transaction.atomic
def create_conversation(
    *,
    created_by,
    conversation_type,
    participant_ids,
    title=None,
):
    unique_ids = set(participant_ids)
    if len(unique_ids) != len(participant_ids):
        raise ValueError("Conversation participants must be unique.")
    unique_ids.discard(created_by.pk)
    if conversation_type == Conversation.ConversationType.DIRECT and len(unique_ids) != 1:
        raise ValueError("A direct conversation must include exactly one other user.")
    if not unique_ids:
        raise ValueError("A conversation must include at least one other user.")

    users = list(
        get_user_model().objects.filter(pk__in=unique_ids, is_active=True)
    )
    if len(users) != len(unique_ids):
        raise ValueError("All conversation participants must be active users.")

    conversation = Conversation.objects.create(
        conversation_type=conversation_type,
        title=title,
        created_by=created_by,
    )
    now = timezone.now()
    ConversationParticipant.objects.create(
        conversation=conversation,
        user=created_by,
        role=ConversationParticipant.Role.OWNER,
        status=ConversationParticipant.Status.ACTIVE,
        joined_at=now,
    )
    ConversationParticipant.objects.bulk_create(
        [
            ConversationParticipant(
                conversation=conversation,
                user=user,
                role=ConversationParticipant.Role.MEMBER,
                status=ConversationParticipant.Status.ACTIVE,
                joined_at=now,
            )
            for user in users
        ]
    )
    return conversation


@transaction.atomic
def send_message(
    *,
    conversation,
    sender,
    message_type,
    body=None,
    attachment_urls=None,
    metadata=None,
):
    locked_conversation = Conversation.objects.select_for_update().get(
        pk=conversation.pk
    )
    if locked_conversation.status != Conversation.Status.ACTIVE:
        raise ValueError("Messages can only be sent to active conversations.")
    if not ConversationParticipant.objects.filter(
        conversation=locked_conversation,
        user=sender,
        status=ConversationParticipant.Status.ACTIVE,
    ).exists():
        raise PermissionError("The sender must be an active conversation participant.")

    message = Message.objects.create(
        conversation=locked_conversation,
        sender=sender,
        message_type=message_type,
        body=body,
        attachment_urls=[] if attachment_urls is None else attachment_urls,
        metadata={} if metadata is None else metadata,
    )
    locked_conversation.last_message_at = message.created_at
    locked_conversation.save(update_fields=["last_message_at", "updated_at"])
    return message


@transaction.atomic
def edit_message(message, *, editor, body):
    locked_message = Message.objects.select_for_update().get(pk=message.pk)
    if locked_message.sender_id != editor.pk:
        raise PermissionError("Only the message sender can edit it.")
    if locked_message.status not in (
        Message.Status.SENT,
        Message.Status.EDITED,
    ):
        raise ValueError("Only sent messages can be edited.")

    locked_message.body = body
    locked_message.status = Message.Status.EDITED
    locked_message.edited_at = timezone.now()
    locked_message.save(update_fields=["body", "status", "edited_at", "updated_at"])
    return locked_message


@transaction.atomic
def soft_delete_message(message, *, deleter):
    locked_message = Message.objects.select_for_update().get(pk=message.pk)
    if locked_message.sender_id != deleter.pk:
        raise PermissionError("Only the message sender can delete it.")
    if locked_message.status not in (
        Message.Status.SENT,
        Message.Status.EDITED,
    ):
        raise ValueError("Only sent messages can be deleted.")

    locked_message.status = Message.Status.DELETED
    locked_message.deleted_at = timezone.now()
    locked_message.save(update_fields=["status", "deleted_at", "updated_at"])
    return locked_message
