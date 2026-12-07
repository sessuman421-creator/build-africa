from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

from accounts.models import ExternalAuthProvider, Profile, User
from accounts.social_auth import SocialIdentity

_PROVIDERS = ("google", "apple", "github", "amazon", "microsoft")
_PASSWORD = "N0t-the-same-as-email!84"


class PasswordAuthenticationAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def _register(self, email="person@example.com"):
        return self.client.post(
            "/api/v1/auth/register/",
            {
                "email": email,
                "password": _PASSWORD,
                "display_name": "Person Example",
                "country_code": "NG",
            },
            format="json",
        )

    def test_registration_login_refresh_logout_and_current_user(self):
        registration = self._register("  Person@Example.com ")

        self.assertEqual(registration.status_code, 201)
        user = User.objects.get(email="person@example.com")
        self.assertTrue(user.check_password(_PASSWORD))
        self.assertEqual(user.profile.display_name, "Person Example")
        self.assertEqual(user.profile.country_code, "NG")

        login = self.client.post(
            "/api/v1/auth/login/",
            {"email": "PERSON@EXAMPLE.COM", "password": _PASSWORD},
            format="json",
        )
        self.assertEqual(login.status_code, 200)

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {login.data['access']}"
        )
        current_user = self.client.get("/api/v1/auth/me/")
        self.assertEqual(current_user.status_code, 200)
        self.assertEqual(current_user.data["email"], "person@example.com")

        refreshed = self.client.post(
            "/api/v1/auth/token/refresh/",
            {"refresh": login.data["refresh"]},
            format="json",
        )
        self.assertEqual(refreshed.status_code, 200)
        self.assertNotEqual(refreshed.data["refresh"], login.data["refresh"])

        logout = self.client.post(
            "/api/v1/auth/logout/",
            {"refresh": refreshed.data["refresh"]},
            format="json",
        )
        self.assertEqual(logout.status_code, 204)
        revoked_refresh = self.client.post(
            "/api/v1/auth/token/refresh/",
            {"refresh": refreshed.data["refresh"]},
            format="json",
        )
        self.assertEqual(revoked_refresh.status_code, 401)

    def test_registration_rejects_case_insensitive_duplicate_email(self):
        self.assertEqual(self._register().status_code, 201)

        duplicate = self._register("PERSON@example.com")

        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(User.objects.count(), 1)

    def test_login_rejects_invalid_password(self):
        self._register()

        response = self.client.post(
            "/api/v1/auth/login/",
            {"email": "person@example.com", "password": "incorrect"},
            format="json",
        )

        self.assertEqual(response.status_code, 401)


class SocialAuthenticationAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def _identity(
        self,
        provider,
        *,
        email=None,
        email_verified=False,
        provider_user_id=None,
    ):
        return SocialIdentity(
            provider=provider,
            provider_user_id=provider_user_id or f"{provider}-stable-id",
            email=email,
            email_verified=email_verified,
            name=f"{provider.title()} Person",
        )

    def _post_social(self, provider, credential, **extra_data):
        return self.client.post(
            f"/api/v1/auth/social/{provider}/",
            {"credential": credential, **extra_data},
            format="json",
        )

    def test_all_supported_providers_create_social_only_accounts_without_tokens(self):
        for provider in _PROVIDERS:
            credential = f"oauth-credential-for-{provider}"
            identity = self._identity(
                provider,
                email=f"{provider}@example.com",
                email_verified=True,
            )
            with self.subTest(provider=provider):
                with patch(
                    "api.auth_views.verify_social_credential",
                    return_value=identity,
                ) as verify:
                    response = self._post_social(
                        provider, credential, country_code="NG"
                    )

                self.assertEqual(response.status_code, 200)
                verify.assert_called_once_with(provider, credential)
                user = User.objects.get(email=f"{provider}@example.com")
                provider_identity = ExternalAuthProvider.objects.get(
                    user=user, provider=provider
                )
                self.assertIsNone(user.password)
                self.assertIsNotNone(user.profile)
                self.assertNotIn(credential, repr(user.__dict__))
                self.assertNotIn(credential, repr(provider_identity.__dict__))
                self.assertNotIn(credential, str(response.data))
                self.assertNotIn(
                    "access_token",
                    {field.name for field in ExternalAuthProvider._meta.fields},
                )
                self.assertNotIn(
                    "refresh_token",
                    {field.name for field in ExternalAuthProvider._meta.fields},
                )
                self.assertFalse(
                    OutstandingToken.objects.filter(
                        token__contains=credential
                    ).exists()
                )

    def test_verified_provider_email_links_existing_account(self):
        existing_user = User.objects.create_user(
            "existing@example.com", "local-password"
        )
        Profile.objects.create(
            user=existing_user,
            display_name="Existing Person",
            country_code="NG",
        )
        identity = self._identity(
            "google",
            email="EXISTING@example.com",
            email_verified=True,
        )

        with patch(
            "api.auth_views.verify_social_credential", return_value=identity
        ):
            response = self._post_social("google", "verified-token")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            ExternalAuthProvider.objects.get().user_id, existing_user.pk
        )
        self.assertEqual(User.objects.count(), 1)

    def test_unverified_email_collision_does_not_take_over_existing_account(self):
        existing_user = User.objects.create_user(
            "existing@example.com", "local-password"
        )
        Profile.objects.create(
            user=existing_user,
            display_name="Existing Person",
            country_code="NG",
        )
        identity = self._identity(
            "github",
            email="existing@example.com",
            email_verified=False,
        )

        with patch(
            "api.auth_views.verify_social_credential", return_value=identity
        ):
            response = self._post_social(
                "github", "unverified-token", country_code="GH"
            )

        self.assertEqual(response.status_code, 200)
        social_user = User.objects.get(
            external_providers__provider="github"
        )
        self.assertNotEqual(social_user.pk, existing_user.pk)
        self.assertNotEqual(social_user.email, existing_user.email)
        self.assertIsNone(social_user.password)
        self.assertEqual(
            ExternalAuthProvider.objects.get(user=social_user).provider_email,
            "existing@example.com",
        )

    def test_authenticated_user_can_link_multiple_providers(self):
        user = User.objects.create_user("linker@example.com", "local-password")
        Profile.objects.create(
            user=user,
            display_name="Link Owner",
            country_code="NG",
        )
        self.client.force_authenticate(user=user)

        for provider in ("google", "microsoft"):
            identity = self._identity(
                provider,
                email="unverified@example.com",
                email_verified=False,
            )
            with self.subTest(provider=provider):
                with patch(
                    "api.auth_views.verify_social_credential",
                    return_value=identity,
                ):
                    response = self.client.post(
                        f"/api/v1/auth/social/{provider}/link/",
                        {"credential": f"{provider}-credential"},
                        format="json",
                    )
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.data["linked"])

        self.assertEqual(user.external_providers.count(), 2)
        self.assertEqual(
            set(user.external_providers.values_list("provider", flat=True)),
            {"google", "microsoft"},
        )

    def test_social_account_creation_requires_country_code(self):
        identity = self._identity(
            "amazon",
            email=None,
            email_verified=False,
        )
        with patch(
            "api.auth_views.verify_social_credential", return_value=identity
        ):
            response = self._post_social("amazon", "amazon-token")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(User.objects.count(), 0)
