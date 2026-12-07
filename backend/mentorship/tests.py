from django.db import IntegrityError, transaction
from django.test import TestCase

from accounts.models import User
from mentorship.models import MentorshipProfile, MentorshipRequest
from mentorship.services import (
    accept_mentorship_request,
    activate_mentorship,
    cancel_mentorship_request,
    complete_mentorship,
    decline_mentorship_request,
)


class MentorshipRequestServiceTests(TestCase):
    def setUp(self):
        self.mentor = User.objects.create_user("mentor@example.com", "local-password")
        self.mentee = User.objects.create_user("mentee@example.com", "local-password")
        self.profile = MentorshipProfile.objects.create(
            user=self.mentor,
            role_type=MentorshipProfile.RoleType.MENTOR,
            headline="Product mentor",
        )
        self.request = MentorshipRequest.objects.create(
            mentee=self.mentee,
            mentor=self.mentor,
            mentorship_profile=self.profile,
        )

    def test_request_can_be_accepted_activated_and_completed(self):
        accepted = accept_mentorship_request(self.request, mentor=self.mentor)
        self.assertEqual(accepted.status, MentorshipRequest.Status.ACCEPTED)
        self.assertIsNotNone(accepted.responded_at)

        active = activate_mentorship(accepted, actor=self.mentee)
        self.assertEqual(active.status, MentorshipRequest.Status.ACTIVE)
        self.assertIsNotNone(active.started_at)

        completed = complete_mentorship(active, actor=self.mentor)
        self.assertEqual(completed.status, MentorshipRequest.Status.COMPLETED)
        self.assertIsNotNone(completed.ended_at)

    def test_pending_request_can_be_declined_or_cancelled(self):
        declined = decline_mentorship_request(self.request, mentor=self.mentor)
        self.assertEqual(declined.status, MentorshipRequest.Status.DECLINED)
        self.assertIsNotNone(declined.responded_at)

        another_request = MentorshipRequest.objects.create(
            mentee=self.mentee,
            mentor=self.mentor,
            mentorship_profile=self.profile,
        )
        cancelled = cancel_mentorship_request(
            another_request, actor=self.mentee
        )
        self.assertEqual(cancelled.status, MentorshipRequest.Status.CANCELLED)
        self.assertIsNotNone(cancelled.responded_at)
        self.assertIsNotNone(cancelled.ended_at)

    def test_mentorship_profile_is_unique_per_user(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                MentorshipProfile.objects.create(
                    user=self.mentor,
                    role_type=MentorshipProfile.RoleType.MENTOR,
                    headline="Duplicate profile",
                )

    def test_request_cannot_target_self(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                MentorshipRequest.objects.create(
                    mentee=self.mentee,
                    mentor=self.mentee,
                )

    def test_pending_or_active_pair_cannot_have_duplicate_requests(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                MentorshipRequest.objects.create(
                    mentee=self.mentee,
                    mentor=self.mentor,
                    mentorship_profile=self.profile,
                )

        self.request.status = MentorshipRequest.Status.DECLINED
        self.request.save(update_fields=["status"])
        historical_request = MentorshipRequest.objects.create(
            mentee=self.mentee,
            mentor=self.mentor,
            mentorship_profile=self.profile,
        )
        self.assertEqual(
            historical_request.status, MentorshipRequest.Status.PENDING
        )
