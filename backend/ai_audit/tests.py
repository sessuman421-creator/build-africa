from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from ai_audit.models import AIInteraction
from ai_audit.services import complete_ai_interaction, start_ai_interaction


class AIInteractionServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("user@example.com", "local-password")

    def test_interaction_records_summaries_and_completion_metrics(self):
        interaction = start_ai_interaction(
            user=self.user,
            feature="profile_summary",
            provider="example-provider",
            input_summary="Summarized user profile data",
        )

        completed = complete_ai_interaction(
            interaction,
            status=AIInteraction.Status.SUCCEEDED,
            output_summary="Generated a short profile summary",
            input_token_count=100,
            output_token_count=25,
            estimated_cost="0.001250",
            currency="USD",
        )

        self.assertEqual(completed.status, AIInteraction.Status.SUCCEEDED)
        self.assertIsNotNone(completed.completed_at)
        self.assertIsNotNone(completed.latency_ms)
        self.assertEqual(completed.currency, "USD")

    def test_completion_requires_terminal_status_and_cost_currency(self):
        interaction = start_ai_interaction(
            feature="profile_summary",
            provider="example-provider",
        )

        with self.assertRaises(ValueError):
            complete_ai_interaction(interaction, status=AIInteraction.Status.PENDING)
        with self.assertRaises(ValueError):
            complete_ai_interaction(
                interaction,
                status=AIInteraction.Status.FAILED,
                error_code="provider_error",
                estimated_cost="0.01",
            )
        with self.assertRaises(ValueError):
            complete_ai_interaction(
                interaction,
                status=AIInteraction.Status.FAILED,
            )

    def test_database_requires_currency_for_cost_and_completion_time(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AIInteraction.objects.create(
                    user=self.user,
                    feature="profile_summary",
                    provider="example-provider",
                    estimated_cost="0.001000",
                    started_at=timezone.now(),
                )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AIInteraction.objects.create(
                    user=self.user,
                    feature="profile_summary",
                    provider="example-provider",
                    status=AIInteraction.Status.SUCCEEDED,
                    started_at=timezone.now(),
                )

    def test_database_requires_safe_error_code_for_failed_status(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AIInteraction.objects.create(
                    user=self.user,
                    feature="profile_summary",
                    provider="example-provider",
                    status=AIInteraction.Status.FAILED,
                    completed_at=timezone.now(),
                    started_at=timezone.now(),
                )
