import base64
import json
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

import jwt
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email


class SocialAuthError(Exception):
    """A provider credential could not be verified or linked safely."""


@dataclass(frozen=True)
class SocialIdentity:
    provider: str
    provider_user_id: str
    email: str | None
    email_verified: bool
    name: str | None = None


def _request_json(url, *, method="GET", form=None, headers=None):
    request_headers = {"Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    data = None
    if form is not None:
        data = urlencode(form).encode("utf-8")
        request_headers["Content-Type"] = "application/x-www-form-urlencoded"
    request = Request(url, data=data, headers=request_headers, method=method)
    try:
        with urlopen(request, timeout=10) as response:
            return json.loads(response.read())
    except (HTTPError, URLError, TimeoutError, ValueError):
        raise SocialAuthError(
            "The identity provider could not verify the credential."
        ) from None


def _provider_config(provider):
    config = getattr(settings, "SOCIAL_AUTH_PROVIDERS", {}).get(provider)
    if not config or not config.get("client_id"):
        raise SocialAuthError(
            f"Social sign-in is not configured for {provider}."
        )
    return config


def _email_verified(value):
    return value is True or (
        isinstance(value, str) and value.strip().lower() == "true"
    )


def _identity(provider, provider_user_id, email, email_verified, name=None):
    if provider_user_id is None or str(provider_user_id).strip() == "":
        raise SocialAuthError("The provider returned no stable user identifier.")
    if len(str(provider_user_id)) > 255:
        raise SocialAuthError("The provider returned an invalid user identifier.")

    normalized_email = None
    verified = False
    if isinstance(email, str) and email.strip():
        normalized_email = email.strip().lower()
        try:
            validate_email(normalized_email)
        except ValidationError:
            normalized_email = None
        else:
            verified = _email_verified(email_verified)

    return SocialIdentity(
        provider=provider,
        provider_user_id=str(provider_user_id),
        email=normalized_email,
        email_verified=verified,
        name=name.strip() if isinstance(name, str) and name.strip() else None,
    )


def _decode_oidc_token(token, *, client_id, jwks_url):
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not header.get("kid"):
            raise SocialAuthError("The provider token signing key is invalid.")

        jwks = _request_json(jwks_url)
        if not isinstance(jwks, dict):
            raise SocialAuthError("The provider returned invalid signing keys.")
        keys = jwks.get("keys")
        if not isinstance(keys, list):
            raise SocialAuthError("The provider returned invalid signing keys.")
        key_data = next(
            (
                key
                for key in keys
                if isinstance(key, dict) and key.get("kid") == header["kid"]
            ),
            None,
        )
        if (
            key_data is None
            or key_data.get("use") not in (None, "sig")
            or key_data.get("alg") not in (None, "RS256")
        ):
            raise SocialAuthError("The provider signing key is invalid.")
        signing_key = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(key_data))
        return jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            audience=client_id,
            options={"require": ["exp", "iat", "iss", "sub"]},
        )
    except (jwt.PyJWTError, KeyError, StopIteration, TypeError, ValueError):
        raise SocialAuthError(
            "The provider returned an invalid identity token."
        ) from None


def _google_identity(credential, config):
    discovery = _request_json(
        "https://accounts.google.com/.well-known/openid-configuration"
    )
    if not isinstance(discovery, dict) or discovery.get(
        "issuer"
    ) != "https://accounts.google.com":
        raise SocialAuthError("The Google identity token is invalid.")
    jwks_url = discovery.get("jwks_uri")
    parsed_jwks_url = urlparse(jwks_url or "")
    if (
        parsed_jwks_url.scheme != "https"
        or parsed_jwks_url.hostname not in {"www.googleapis.com", "accounts.google.com"}
    ):
        raise SocialAuthError("The Google signing-key endpoint is invalid.")
    claims = _decode_oidc_token(
        credential,
        client_id=config["client_id"],
        jwks_url=jwks_url,
    )
    if claims.get("iss") not in {
        "accounts.google.com",
        "https://accounts.google.com",
    }:
        raise SocialAuthError("The Google identity token is invalid.")
    return _identity(
        "google",
        claims.get("sub"),
        claims.get("email"),
        claims.get("email_verified"),
        claims.get("name"),
    )


def _apple_identity(credential, config):
    claims = _decode_oidc_token(
        credential,
        client_id=config["client_id"],
        jwks_url="https://appleid.apple.com/auth/keys",
    )
    if claims.get("iss") != "https://appleid.apple.com":
        raise SocialAuthError("The Apple identity token is invalid.")
    return _identity(
        "apple",
        claims.get("sub"),
        claims.get("email"),
        claims.get("email_verified"),
        claims.get("name"),
    )


def _github_identity(credential, config):
    client_secret = config.get("client_secret")
    if not client_secret:
        raise SocialAuthError("GitHub social sign-in is not configured.")
    basic_credentials = base64.b64encode(
        f"{config['client_id']}:{client_secret}".encode("utf-8")
    ).decode("ascii")
    verification = _request_json(
        f"https://api.github.com/applications/{config['client_id']}/token",
        method="POST",
        form={"access_token": credential},
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Basic {basic_credentials}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    if not isinstance(verification, dict):
        raise SocialAuthError("The GitHub credential is invalid.")
    app_info = verification.get("app") or {}
    if app_info.get("client_id") != config["client_id"]:
        raise SocialAuthError("The GitHub credential is for another application.")

    headers = {
        "Authorization": f"Bearer {credential}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    profile = _request_json(
        "https://api.github.com/user",
        headers=headers,
    )
    emails = _request_json(
        "https://api.github.com/user/emails",
        headers=headers,
    )
    if not isinstance(profile, dict) or not isinstance(emails, list):
        raise SocialAuthError("The GitHub identity response is invalid.")
    primary_email = next(
        (
            item
            for item in emails
            if item.get("primary") is True and isinstance(item.get("email"), str)
        ),
        None,
    )
    verified_email = next(
        (
            item
            for item in emails
            if item.get("verified") is True
            and isinstance(item.get("email"), str)
        ),
        None,
    )
    selected_email = verified_email or primary_email
    return _identity(
        "github",
        profile.get("id"),
        selected_email.get("email") if selected_email else profile.get("email"),
        bool(verified_email),
        profile.get("name") or profile.get("login"),
    )


def _amazon_identity(credential, config):
    token_info = _request_json(
        "https://api.amazon.com/auth/o2/tokeninfo?"
        + urlencode({"access_token": credential})
    )
    if not isinstance(token_info, dict):
        raise SocialAuthError("The Amazon credential is invalid.")
    if token_info.get("aud") != config["client_id"]:
        raise SocialAuthError("The Amazon credential is for another application.")
    profile = _request_json(
        "https://api.amazon.com/user/profile",
        headers={"Authorization": f"Bearer {credential}"},
    )
    if not isinstance(profile, dict):
        raise SocialAuthError("The Amazon identity response is invalid.")
    if str(profile.get("user_id")) != str(token_info.get("user_id")):
        raise SocialAuthError("The Amazon identity does not match the credential.")
    return _identity(
        "amazon",
        profile.get("user_id"),
        profile.get("email"),
        profile.get("email_verified"),
        profile.get("name"),
    )


def _microsoft_identity(credential, config):
    claims = _decode_oidc_token(
        credential,
        client_id=config["client_id"],
        jwks_url="https://login.microsoftonline.com/common/discovery/v2.0/keys",
    )
    tenant_id = claims.get("tid")
    issuer = claims.get("iss")
    expected_issuer = (
        f"https://login.microsoftonline.com/{tenant_id}/v2.0"
        if isinstance(tenant_id, str) and tenant_id
        else None
    )
    if (
        not expected_issuer
        or not isinstance(issuer, str)
        or issuer.rstrip("/") != expected_issuer
    ):
        raise SocialAuthError("The Microsoft identity token is invalid.")
    return _identity(
        "microsoft",
        claims.get("sub"),
        claims.get("email"),
        claims.get("email_verified"),
        claims.get("name"),
    )


_PROVIDER_ADAPTERS = {
    "google": _google_identity,
    "apple": _apple_identity,
    "github": _github_identity,
    "amazon": _amazon_identity,
    "microsoft": _microsoft_identity,
}


def verify_social_credential(provider, credential):
    adapter = _PROVIDER_ADAPTERS.get(provider)
    if adapter is None:
        raise SocialAuthError("Unsupported social identity provider.")
    if not isinstance(credential, str) or not credential.strip():
        raise SocialAuthError("A provider credential is required.")
    config = _provider_config(provider)
    return adapter(credential, config)
