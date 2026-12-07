from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from messaging.models import (
    Conversation,
    ConversationParticipant,
    Message,
)
from messaging.services import edit_message, send_message, soft_delete_message


class MessageServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("sender@example.com", "local-password")
        self.conversation = Conversation.objects.create(
            conversation_type=Conversation.ConversationType.DIRECT,
            created_by=self.user,
        )
        ConversationParticipant.objects.create(
            conversation=self.conversation,
            user=self.user,
            role=ConversationParticipant.Role.OWNER,
            status=ConversationParticipant.Status.ACTIVE,
        )

    def test_send_edit_and_soft_delete_message(self):
        message = send_message(
            conversation=self.conversation,
            sender=self.user,
            message_type=Message.MessageType.TEXT,
            body="Original",
        )
        self.assertEqual(message.status, Message.Status.SENT)
        self.conversation.refresh_from_db()
        self.assertEqual(self.conversation.last_message_at, message.created_at)

        edited = edit_message(message, editor=self.user, body="Updated")
        self.assertEqual(edited.body, "Updated")
        self.assertEqual(edited.status, Message.Status.EDITED)
        self.assertIsNotNone(edited.edited_at)

        deleted = soft_delete_message(edited, deleter=self.user)
        self.assertEqual(deleted.status, Message.Status.DELETED)
        self.assertEqual(deleted.body, "Updated")
        self.assertIsNotNone(deleted.deleted_at)

    def test_non_participant_cannot_send_message(self):
        outsider = User.objects.create_user("outsider@example.com", "local-password")

        with self.assertRaises(PermissionError):
            send_message(
                conversation=self.conversation,
                sender=outsider,
                message_type=Message.MessageType.TEXT,
                body="Not allowed",
            )

    def test_conversation_participant_is_unique(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ConversationParticipant.objects.create(
                    conversation=self.conversation,
                    user=self.user,
                    role=ConversationParticipant.Role.MEMBER,
                    status=ConversationParticipant.Status.ACTIVE,
                )

    def test_message_is_not_visible_to_nonparticipants(self):
        message = send_message(
            conversation=self.conversation,
            sender=self.user,
            message_type=Message.MessageType.TEXT,
            body="Private conversation content",
        )
        outsider = User.objects.create_user(
            "outsider@example.com", "local-password"
        )
        client = APIClient()
        client.force_authenticate(user=outsider)

        response = client.get(f"/api/v1/messages/{message.pk}/")

        self.assertEqual(response.status_code, 404)
