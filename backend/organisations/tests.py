from django.test import TestCase

from accounts.models import User
from organisations.models import OrganisationMember
from organisations.services import create_organisation


class CreateOrganisationTests(TestCase):
    def test_creates_active_owner_membership(self):
        owner = User.objects.create_user("owner@example.com", "local-password")

        organisation = create_organisation(
            owner=owner,
            name="Bridge Africa",
            slug="bridge-africa",
            organisation_type="business",
            country_code="NG",
        )

        membership = OrganisationMember.objects.get(
            organisation=organisation, user=owner
        )
        self.assertEqual(organisation.owner, owner)
        self.assertEqual(membership.organisation.owner, membership.user)
        self.assertEqual(membership.role, OrganisationMember.Role.OWNER)
        self.assertEqual(membership.status, OrganisationMember.Status.ACTIVE)
        self.assertIsNotNone(membership.joined_at)
