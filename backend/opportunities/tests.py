from django.db import IntegrityError, transaction
from django.test import TestCase

from accounts.models import User
from opportunities.models import Application, Opportunity
from opportunities.services import (
    close_opportunity,
    publish_opportunity,
    review_application,
    submit_application,
    withdraw_application,
)


class OpportunityServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("creator@example.com", "local-password")
        self.opportunity = Opportunity.objects.create(
            creator=self.user,
            title="Software Engineer",
            slug="software-engineer",
            opportunity_type=Opportunity.OpportunityType.JOB,
            description="Build useful software.",
            location_type=Opportunity.LocationType.REMOTE,
            experience_level=Opportunity.ExperienceLevel.ANY,
        )

    def test_publish_and_close_record_timestamps(self):
        published = publish_opportunity(self.opportunity)

        self.assertEqual(published.status, Opportunity.Status.PUBLISHED)
        self.assertIsNotNone(published.published_at)

        closed = close_opportunity(published)

        self.assertEqual(closed.status, Opportunity.Status.CLOSED)
        self.assertIsNotNone(closed.closed_at)


class ApplicationServiceTests(TestCase):
    def setUp(self):
        self.applicant = User.objects.create_user(
            "applicant@example.com", "local-password"
        )
        self.reviewer = User.objects.create_user(
            "reviewer@example.com", "local-password"
        )
        self.opportunity = Opportunity.objects.create(
            creator=self.reviewer,
            title="Research Grant",
            slug="research-grant",
            opportunity_type=Opportunity.OpportunityType.GRANT,
            description="Support research.",
            location_type=Opportunity.LocationType.REMOTE,
            experience_level=Opportunity.ExperienceLevel.ANY,
        )
        self.application = Application.objects.create(
            opportunity=self.opportunity, applicant=self.applicant
        )

    def test_submit_review_and_withdraw_record_timestamps(self):
        submitted = submit_application(self.application)
        self.assertEqual(submitted.status, Application.Status.SUBMITTED)
        self.assertIsNotNone(submitted.submitted_at)

        reviewed = review_application(
            submitted,
            reviewer=self.reviewer,
            status=Application.Status.SHORTLISTED,
        )
        self.assertEqual(reviewed.status, Application.Status.SHORTLISTED)
        self.assertEqual(reviewed.reviewer, self.reviewer)
        self.assertIsNotNone(reviewed.reviewed_at)

        withdrawn = withdraw_application(reviewed)
        self.assertEqual(withdrawn.status, Application.Status.WITHDRAWN)
        self.assertIsNotNone(withdrawn.withdrawn_at)

    def test_draft_application_cannot_be_reviewed(self):
        with self.assertRaises(ValueError):
            review_application(
                self.application,
                reviewer=self.reviewer,
                status=Application.Status.REJECTED,
            )


class OpportunityConstraintTests(TestCase):
    def setUp(self):
        self.creator = User.objects.create_user(
            "budget-owner@example.com", "local-password"
        )
        self.applicant = User.objects.create_user(
            "budget-applicant@example.com", "local-password"
        )
        self.opportunity_data = {
            "creator": self.creator,
            "title": "Funding opportunity",
            "slug": "funding-opportunity",
            "opportunity_type": Opportunity.OpportunityType.GRANT,
            "description": "Funding for a project.",
            "location_type": Opportunity.LocationType.REMOTE,
            "experience_level": Opportunity.ExperienceLevel.ANY,
        }

    def test_budget_max_cannot_be_less_than_minimum(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Opportunity.objects.create(
                    **self.opportunity_data,
                    budget_min="200.00",
                    budget_max="100.00",
                    currency="USD",
                )

    def test_budget_requires_currency(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Opportunity.objects.create(
                    **self.opportunity_data,
                    budget_min="100.00",
                )

    def test_application_is_unique_per_opportunity_and_applicant(self):
        opportunity = Opportunity.objects.create(**self.opportunity_data)
        Application.objects.create(
            opportunity=opportunity, applicant=self.applicant
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Application.objects.create(
                    opportunity=opportunity, applicant=self.applicant
                )
