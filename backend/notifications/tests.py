from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from notifications.models import Notification
from notifications.services import create_notification, mark_notification_read


class NotificationServiceTests(TestCase):
    def setUp(self):
        self.recipient = User.objects.create_user(
            "recipient@example.com", "local-password"
        )
        self.actor = User.objects.create_user("actor@example.com", "local-password")
        self.notification = create_notification(
            recipient=self.recipient,
            actor=self.actor,
            notification_type=Notification.NotificationType.CONNECTION,
            title="Connection request",
        )

    def test_recipient_can_mark_notification_read(self):
        read_notification = mark_notification_read(
            self.notification, recipient=self.recipient
        )

        self.assertIsNotNone(read_notification.read_at)
        self.assertEqual(read_notification.recipient, self.recipient)

    def test_other_user_cannot_mark_notification_read(self):
        with self.assertRaises(PermissionError):
            mark_notification_read(self.notification, recipient=self.actor)

    def test_notification_is_not_visible_to_another_user(self):
        client = APIClient()
        client.force_authenticate(user=self.actor)

        response = client.get(
            f"/api/v1/notifications/{self.notification.pk}/"
        )

        self.assertEqual(response.status_code, 404)
