import json
import time
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.test import SimpleTestCase, override_settings

from accounts.social_auth import SocialAuthError, verify_social_credential

_SOCIAL_SETTINGS = {
    "google": {"client_id": "google-client", "client_secret": "google-secret"},
    "apple": {"client_id": "apple-client", "client_secret": "apple-secret"},
    "github": {"client_id": "github-client", "client_secret": "github-secret"},
    "amazon": {"client_id": "amazon-client", "client_secret": "amazon-secret"},
    "microsoft": {
        "client_id": "microsoft-client",
        "client_secret": "microsoft-secret",
    },
}


@override_settings(SOCIAL_AUTH_PROVIDERS=_SOCIAL_SETTINGS)
class SocialProviderAdapterTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )
        cls.jwk = json.loads(
            jwt.algorithms.RSAAlgorithm.to_jwk(cls.private_key.public_key())
        )
        cls.jwk.update({"kid": "test-key", "use": "sig", "alg": "RS256"})

    def _oidc_credential(self, provider, *, audience=None):
        now = int(time.time())
        if provider == "google":
            issuer = "https://accounts.google.com"
            claims = {}
        elif provider == "apple":
            issuer = "https://appleid.apple.com"
            claims = {}
        else:
            issuer = "https://login.microsoftonline.com/tenant-123/v2.0"
            claims = {"tid": "tenant-123"}
        claims.update(
            {
                "iss": issuer,
                "sub": f"{provider}-subject",
                "aud": audience or f"{provider}-client",
                "exp": now + 600,
                "iat": now,
                "email": f"{provider}@example.com",
                "email_verified": True,
            }
        )
        return jwt.encode(
            claims,
            self.private_key,
            algorithm="RS256",
            headers={"kid": "test-key"},
        )

    @patch("accounts.social_auth._request_json")
    def test_google_jwks_signature_and_claims_are_verified(self, request_json):
        request_json.side_effect = [
            {
                "issuer": "https://accounts.google.com",
                "jwks_uri": "https://www.googleapis.com/oauth2/v3/certs",
            },
            {"keys": [self.jwk]},
        ]
        credential = self._oidc_credential("google")

        identity = verify_social_credential("google", credential)

        self.assertEqual(identity.provider_user_id, "google-subject")
        self.assertEqual(identity.email, "google@example.com")
        self.assertTrue(identity.email_verified)
        self.assertEqual(request_json.call_count, 2)

    @patch("accounts.social_auth._request_json")
    def test_apple_jwks_signature_and_claims_are_verified(self, request_json):
        request_json.return_value = {"keys": [self.jwk]}
        credential = self._oidc_credential("apple")

        identity = verify_social_credential("apple", credential)

        self.assertEqual(identity.provider_user_id, "apple-subject")
        self.assertTrue(identity.email_verified)
        request_json.assert_called_once_with("https://appleid.apple.com/auth/keys")

    @patch("accounts.social_auth._request_json")
    def test_microsoft_jwks_signature_and_tenant_are_verified(self, request_json):
        request_json.return_value = {"keys": [self.jwk]}
        credential = self._oidc_credential("microsoft")

        identity = verify_social_credential("microsoft", credential)

        self.assertEqual(identity.provider_user_id, "microsoft-subject")
        self.assertTrue(identity.email_verified)
        request_json.assert_called_once_with(
            "https://login.microsoftonline.com/common/discovery/v2.0/keys"
        )

    @patch("accounts.social_auth._request_json")
    def test_github_token_is_bound_to_configured_app_and_verified_email(
        self, request_json
    ):
        request_json.side_effect = [
            {"app": {"client_id": "github-client"}},
            {"id": 1234, "login": "octocat", "name": "Octo Cat"},
            [
                {
                    "email": "octo@example.com",
                    "primary": True,
                    "verified": True,
                }
            ],
        ]

        identity = verify_social_credential("github", "github-access-token")

        self.assertEqual(identity.provider_user_id, "1234")
        self.assertEqual(identity.email, "octo@example.com")
        self.assertTrue(identity.email_verified)
        self.assertEqual(request_json.call_count, 3)

    @patch("accounts.social_auth._request_json")
    def test_amazon_token_and_profile_are_checked_without_trusting_email(
        self, request_json
    ):
        request_json.side_effect = [
            {"aud": "amazon-client", "user_id": "amazon-user"},
            {
                "user_id": "amazon-user",
                "email": "amazon@example.com",
                "name": "Amazon Person",
            },
        ]

        identity = verify_social_credential("amazon", "amazon-access-token")

        self.assertEqual(identity.provider_user_id, "amazon-user")
        self.assertEqual(identity.email, "amazon@example.com")
        self.assertFalse(identity.email_verified)
        self.assertEqual(request_json.call_count, 2)

    @patch("accounts.social_auth._request_json")
    def test_google_rejects_wrong_audience(self, request_json):
        request_json.side_effect = [
            {
                "issuer": "https://accounts.google.com",
                "jwks_uri": "https://www.googleapis.com/oauth2/v3/certs",
            },
            {"keys": [self.jwk]},
        ]

        with self.assertRaisesRegex(
            SocialAuthError, "invalid identity token"
        ):
            verify_social_credential(
                "google",
                self._oidc_credential("google", audience="another-client"),
            )
