from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from accounts.models import ExternalAuthProvider, Profile, User
from accounts.services import (
    link_social_identity,
    register_user,
    sign_in_with_social_identity,
)
from accounts.social_auth import SocialIdentity


class UserManagerTests(TestCase):
    def test_create_user_normalizes_email(self):
        user = User.objects.create_user("  Example@Example.COM  ", "local-password")

        self.assertEqual(user.email, "example@example.com")
        self.assertTrue(user.check_password("local-password"))

    def test_create_social_user_has_no_local_password(self):
        user = User.objects.create_social_user("social@example.com")

        self.assertIsNone(user.password)
        self.assertFalse(user.check_password("any-password"))


class AccountConstraintTests(TestCase):
    def test_email_uniqueness_is_case_insensitive_in_database(self):
        User.objects.create(email="Case@Example.com")

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create(email="case@example.com")

    def test_external_provider_identity_is_unique_per_provider(self):
        first_user = User.objects.create_user(
            "first@example.com", "local-password"
        )
        second_user = User.objects.create_user(
            "second@example.com", "local-password"
        )

        for provider in ExternalAuthProvider.Provider.values:
            with self.subTest(provider=provider):
                ExternalAuthProvider.objects.create(
                    user=first_user,
                    provider=provider,
                    provider_user_id="same-provider-user",
                )
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        ExternalAuthProvider.objects.create(
                            user=second_user,
                            provider=provider,
                            provider_user_id="same-provider-user",
                        )

    def test_profile_requires_nonblank_name_and_valid_country_code(self):
        user = User.objects.create_user(
            "profile@example.com", "local-password"
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Profile.objects.create(
                    user=user, display_name="   ", country_code="NG"
                )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Profile.objects.create(
                    user=user, display_name="Valid", country_code="n1"
                )


class AccountAuthServiceTests(TestCase):
    def test_registration_creates_normalized_user_and_initial_profile(self):
        user = register_user(
            email="  Person@Example.com ",
            password="Correct-Horse-Battery-94!",
            display_name="Person Example",
            country_code="NG",
        )

        self.assertEqual(user.email, "person@example.com")
        self.assertEqual(user.profile.display_name, "Person Example")
        self.assertEqual(user.profile.country_code, "NG")

    def test_verified_provider_email_links_existing_user(self):
        user = User.objects.create_user(
            "existing@example.com", "local-password"
        )
        Profile.objects.create(
            user=user,
            display_name="Existing Person",
            country_code="NG",
        )
        identity = SocialIdentity(
            provider="google",
            provider_user_id="google-existing",
            email="EXISTING@example.com",
            email_verified=True,
        )

        signed_in_user = sign_in_with_social_identity(identity)

        self.assertEqual(signed_in_user, user)
        self.assertEqual(
            user.external_providers.get().provider_user_id,
            "google-existing",
        )
        user.refresh_from_db()
        self.assertIsNotNone(user.last_login_at)

    def test_unverified_provider_email_collision_creates_separate_social_user(self):
        existing_user = User.objects.create_user(
            "claimed@example.com", "local-password"
        )
        Profile.objects.create(
            user=existing_user,
            display_name="Account Owner",
            country_code="NG",
        )
        identity = SocialIdentity(
            provider="github",
            provider_user_id="github-unverified",
            email="CLAIMED@example.com",
            email_verified=False,
        )

        social_user = sign_in_with_social_identity(
            identity, country_code="GH"
        )

        self.assertNotEqual(social_user.pk, existing_user.pk)
        self.assertNotEqual(social_user.email, existing_user.email)
        self.assertTrue(social_user.email.endswith("@users.bridgeafrica.invalid"))
        self.assertIsNone(social_user.password)
        self.assertIsNone(social_user.email_verified_at)
        self.assertEqual(
            social_user.external_providers.get().provider_email,
            "claimed@example.com",
        )

    def test_existing_provider_identity_takes_precedence_over_email_match(self):
        linked_user = User.objects.create_user(
            "linked@example.com", "local-password"
        )
        email_owner = User.objects.create_user(
            "verified@example.com", "local-password"
        )
        Profile.objects.create(
            user=linked_user,
            display_name="Linked User",
            country_code="NG",
        )
        Profile.objects.create(
            user=email_owner,
            display_name="Email Owner",
            country_code="GH",
        )
        provider_identity = ExternalAuthProvider.objects.create(
            user=linked_user,
            provider="apple",
            provider_user_id="apple-existing",
            last_used_at=timezone.now() - timedelta(days=1),
        )
        old_login = timezone.now() - timedelta(days=1)
        linked_user.last_login_at = old_login
        linked_user.save(update_fields=["last_login_at"])
        identity = SocialIdentity(
            provider="apple",
            provider_user_id="apple-existing",
            email=email_owner.email,
            email_verified=True,
        )

        signed_in_user = sign_in_with_social_identity(identity)

        provider_identity.refresh_from_db()
        linked_user.refresh_from_db()
        self.assertEqual(signed_in_user, linked_user)
        self.assertNotEqual(signed_in_user, email_owner)
        self.assertGreater(provider_identity.last_used_at, old_login)
        self.assertGreater(linked_user.last_login_at, old_login)

    def test_authenticated_linking_allows_unverified_email_without_reassignment(self):
        user = User.objects.create_user("link-owner@example.com", "local-password")
        another_user = User.objects.create_user(
            "another-owner@example.com", "local-password"
        )
        identity = SocialIdentity(
            provider="microsoft",
            provider_user_id="microsoft-account",
            email=another_user.email,
            email_verified=False,
        )

        linked_identity = link_social_identity(user, identity)

        self.assertEqual(linked_identity.user, user)
        self.assertEqual(another_user.external_providers.count(), 0)

    def test_provider_identity_cannot_be_linked_to_a_second_user(self):
        first_user = User.objects.create_user(
            "first-link@example.com", "local-password"
        )
        second_user = User.objects.create_user(
            "second-link@example.com", "local-password"
        )
        identity = SocialIdentity(
            provider="google",
            provider_user_id="already-linked",
            email="first-link@example.com",
            email_verified=True,
        )
        link_social_identity(first_user, identity)

        with self.assertRaisesRegex(ValueError, "linked to another account"):
            link_social_identity(second_user, identity)
        self.assertEqual(
            ExternalAuthProvider.objects.get().user_id, first_user.pk
        )

    def test_new_social_account_requires_profile_country_code(self):
        identity = SocialIdentity(
            provider="amazon",
            provider_user_id="amazon-no-country",
            email=None,
            email_verified=False,
        )

        with self.assertRaisesRegex(ValueError, "country_code is required"):
            sign_in_with_social_identity(identity)
        self.assertEqual(User.objects.count(), 0)
