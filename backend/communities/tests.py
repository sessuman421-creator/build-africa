from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import User
from communities.models import Community, CommunityMembership, CommunityPost
from communities.services import (
    approve_community_membership,
    join_community,
    publish_community_post,
    soft_delete_community_post,
)


class CommunityServiceTests(TestCase):
    def setUp(self):
        self.creator = User.objects.create_user(
            "creator@example.com", "local-password"
        )
        self.member = User.objects.create_user("member@example.com", "local-password")
        self.community = Community.objects.create(
            creator=self.creator,
            name="Founders",
            slug="founders",
            community_type=Community.CommunityType.PRIVATE,
        )

    def test_private_join_requires_approval_before_active(self):
        membership = join_community(community=self.community, user=self.member)

        self.assertEqual(membership.status, CommunityMembership.Status.PENDING)
        self.assertIsNone(membership.joined_at)

        approved = approve_community_membership(
            membership, approver=self.creator
        )

        self.assertEqual(approved.status, CommunityMembership.Status.ACTIVE)
        self.assertIsNotNone(approved.joined_at)

    def test_creator_can_publish_and_soft_delete_post(self):
        post = CommunityPost.objects.create(
            community=self.community,
            author=self.creator,
            body="Welcome.",
            post_type=CommunityPost.PostType.ANNOUNCEMENT,
        )

        published = publish_community_post(post)
        self.assertEqual(published.status, CommunityPost.Status.PUBLISHED)
        self.assertIsNotNone(published.published_at)

        deleted = soft_delete_community_post(published, deleter=self.creator)
        self.assertEqual(deleted.status, CommunityPost.Status.DELETED)
        self.assertIsNotNone(deleted.deleted_at)

    def test_membership_is_unique_per_community_and_user(self):
        CommunityMembership.objects.create(
            community=self.community,
            user=self.member,
            status=CommunityMembership.Status.ACTIVE,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CommunityMembership.objects.create(
                    community=self.community,
                    user=self.member,
                    status=CommunityMembership.Status.PENDING,
                )

    def test_country_code_constraint_rejects_invalid_values(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Community.objects.create(
                    creator=self.creator,
                    name="Invalid country",
                    slug="invalid-country",
                    community_type=Community.CommunityType.COUNTRY,
                    country_code="n1",
                )

    def test_private_community_posts_are_not_visible_to_nonmembers(self):
        post = CommunityPost.objects.create(
            community=self.community,
            author=self.creator,
            body="Private announcement",
            post_type=CommunityPost.PostType.ANNOUNCEMENT,
            status=CommunityPost.Status.PUBLISHED,
        )
        client = APIClient()
        client.force_authenticate(user=self.member)

        response = client.get(f"/api/v1/community-posts/{post.pk}/")

        self.assertEqual(response.status_code, 404)
