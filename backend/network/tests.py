from django.db import IntegrityError, transaction
from django.test import TestCase

from accounts.models import User
from network.models import Connection
from network.services import respond_to_connection


class ConnectionServiceTests(TestCase):
    def setUp(self):
        self.requester = User.objects.create_user(
            "requester@example.com", "local-password"
        )
        self.recipient = User.objects.create_user(
            "recipient@example.com", "local-password"
        )
        self.connection = Connection.objects.create(
            requester=self.requester,
            recipient=self.recipient,
        )

    def test_recipient_can_accept_request(self):
        accepted = respond_to_connection(
            self.connection,
            respondent=self.recipient,
            status=Connection.Status.ACCEPTED,
        )

        self.assertEqual(accepted.status, Connection.Status.ACCEPTED)
        self.assertIsNotNone(accepted.responded_at)

    def test_non_recipient_cannot_respond(self):
        with self.assertRaises(PermissionError):
            respond_to_connection(
                self.connection,
                respondent=self.requester,
                status=Connection.Status.ACCEPTED,
            )

    def test_connection_pair_is_unique_without_direction(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Connection.objects.create(
                    requester=self.recipient,
                    recipient=self.requester,
                )

    def test_connection_cannot_be_created_with_self(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Connection.objects.create(
                    requester=self.requester,
                    recipient=self.requester,
                )
