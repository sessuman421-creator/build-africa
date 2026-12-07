import json
import uuid
from types import SimpleNamespace

from django.contrib.auth.models import AnonymousUser
from django.test import SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Profile, User
from ai_audit.models import AIInteraction
from communities.models import Community
from opportunities.models import Opportunity
from organisations.models import Organisation
from api.serializers import (
    AIInteractionCompletionSerializer,
    AIInteractionSerializer,
    AIInteractionStartSerializer,
    ExternalAuthProviderSerializer,
    ProfileSerializer,
    UserSerializer,
)


class APIPrivacyTests(SimpleTestCase):
    def setUp(self):
        self.user = User(
            id=uuid.uuid4(),
            email="private@example.com",
            username="public-name",
        )
        self.profile = Profile(
            user=self.user,
            display_name="Public Name",
            country_code="NG",
            phone_e164="+2348000000000",
            onboarding_completed_at=None,
        )

    def test_public_profile_excludes_contact_and_onboarding_fields(self):
        request = SimpleNamespace(user=AnonymousUser())

        data = ProfileSerializer(
            self.profile, context={"request": request}
        ).data

        self.assertNotIn("phone_e164", data)
        self.assertNotIn("onboarding_completed_at", data)
        self.assertNotIn("email", data["user"])

    def test_owner_profile_can_see_phone_but_not_email(self):
        request = SimpleNamespace(user=self.user)

        data = ProfileSerializer(
            self.profile, context={"request": request}
        ).data

        self.assertEqual(data["phone_e164"], "+2348000000000")
        self.assertNotIn("email", data["user"])

    def test_sensitive_credentials_and_raw_ai_content_are_not_writable(self):
        self.assertNotIn("password", UserSerializer().fields)
        self.assertNotIn(
            "provider_user_id", ExternalAuthProviderSerializer().fields
        )
        self.assertNotIn(
            "provider_email", ExternalAuthProviderSerializer().fields
        )
        self.assertNotIn(
            "input_summary", AIInteractionStartSerializer().fields
        )
        self.assertNotIn(
            "output_summary", AIInteractionCompletionSerializer().fields
        )
        self.assertNotIn("input_summary", AIInteractionSerializer().fields)
        self.assertNotIn("output_summary", AIInteractionSerializer().fields)
        self.assertNotIn("metadata", AIInteractionSerializer().fields)

    def test_health_endpoint_is_available(self):
        response = APIClient().get("/api/v1/health/", HTTP_HOST="localhost")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})


class ProfileVisibilityAPITests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            "owner@example.com", "local-password"
        )
        self.member = User.objects.create_user(
            "member@example.com", "local-password"
        )
        self.private_owner = User.objects.create_user(
            "private@example.com", "local-password"
        )
        self.public_profile = Profile.objects.create(
            user=self.owner,
            display_name="Public Profile",
            country_code="NG",
            phone_e164="+2348000000000",
            visibility=Profile.Visibility.PUBLIC,
        )
        self.members_profile = Profile.objects.create(
            user=self.member,
            display_name="Members Profile",
            country_code="GH",
            visibility=Profile.Visibility.MEMBERS,
        )
        self.private_profile = Profile.objects.create(
            user=self.private_owner,
            display_name="Private Profile",
            country_code="KE",
            phone_e164="+254700000000",
            visibility=Profile.Visibility.PRIVATE,
        )
        self.client = APIClient()

    def test_anonymous_user_sees_public_profile_without_contact_details(self):
        response = self.client.get(
            f"/api/v1/profiles/{self.public_profile.pk}/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("phone_e164", response.data)
        self.assertNotIn("email", response.data["user"])
        self.assertEqual(
            self.client.get(
                f"/api/v1/profiles/{self.members_profile.pk}/"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/profiles/{self.private_profile.pk}/"
            ).status_code,
            404,
        )

    def test_authenticated_member_sees_members_profile_but_not_private_profile(self):
        self.client.force_authenticate(user=self.owner)

        self.assertEqual(
            self.client.get(
                f"/api/v1/profiles/{self.members_profile.pk}/"
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                f"/api/v1/profiles/{self.private_profile.pk}/"
            ).status_code,
            404,
        )

    def test_private_profile_owner_can_see_phone_but_not_email(self):
        self.client.force_authenticate(user=self.private_owner)

        response = self.client.get(
            f"/api/v1/profiles/{self.private_profile.pk}/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["phone_e164"], "+254700000000")
        self.assertNotIn("email", response.data["user"])


class AIInteractionPrivacyAPITests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            "ai-user@example.com", "local-password"
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_ai_interaction_response_omits_summaries_and_metadata(self):
        interaction = AIInteraction.objects.create(
            user=self.user,
            feature="profile_summary",
            provider="test-provider",
            input_summary="raw prompt should not be exposed",
            output_summary="raw response should not be exposed",
            metadata={"api_key": "must-not-be-exposed"},
            started_at=timezone.now(),
        )

        response = self.client.get(
            f"/api/v1/ai-interactions/{interaction.pk}/"
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("input_summary", response.data)
        self.assertNotIn("output_summary", response.data)
        self.assertNotIn("metadata", response.data)
        self.assertNotIn("must-not-be-exposed", str(response.data))

    def test_ai_start_does_not_persist_caller_supplied_prompt(self):
        response = self.client.post(
            "/api/v1/ai-interactions/",
            {
                "feature": "profile_summary",
                "provider": "test-provider",
                "input_summary": "raw prompt should not be stored",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        interaction = AIInteraction.objects.get(pk=response.data["id"])
        self.assertIsNone(interaction.input_summary)
        self.assertNotIn("input_summary", response.data)
        self.assertNotIn("raw prompt should not be stored", str(response.data))


class DiscoveryAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(
            "discovery-owner@example.com", "local-password"
        )

    def test_profile_search_and_filters_keep_visibility_scope_and_privacy(self):
        public_user = User.objects.create_user(
            "public-profile@example.com", "local-password"
        )
        private_user = User.objects.create_user(
            "private-profile@example.com", "local-password"
        )
        Profile.objects.create(
            user=public_user,
            display_name="Climate Researcher",
            headline="Clean energy",
            country_code="NG",
            skills=["research", "energy"],
            phone_e164="+2348000000000",
        )
        Profile.objects.create(
            user=private_user,
            display_name="Climate Researcher Private",
            headline="Clean energy",
            country_code="NG",
            visibility=Profile.Visibility.PRIVATE,
            skills=["research"],
            phone_e164="+2348111111111",
        )

        response = self.client.get(
            "/api/v1/profiles/?search=climate&country_code=ng&skills=research"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["display_name"], "Climate Researcher"
        )
        self.assertNotIn("phone_e164", response.data["results"][0])
        self.assertNotIn("email", str(response.data["results"][0]))

    def test_organisation_search_and_structured_filters(self):
        Organisation.objects.create(
            owner=self.owner,
            name="Clean Energy Startup",
            slug="clean-energy-startup",
            organisation_type=Organisation.OrganisationType.STARTUP,
            country_code="NG",
            industry="Renewable energy",
            countries_of_operation=["NG", "KE"],
        )
        Organisation.objects.create(
            owner=self.owner,
            name="Clean Energy NGO",
            slug="clean-energy-ngo",
            organisation_type=Organisation.OrganisationType.NGO,
            country_code="GH",
            industry="Renewable energy",
        )

        response = self.client.get(
            "/api/v1/organisations/"
            "?search=clean&country_code=NG&organisation_type=startup"
            "&countries_of_operation=KE"
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(
            response.data["results"][0]["name"], "Clean Energy Startup"
        )

    def test_opportunity_cursor_pagination_and_array_filter(self):
        for index in range(27):
            Opportunity.objects.create(
                creator=self.owner,
                title=f"Cursor feed opportunity {index}",
                slug=f"cursor-feed-opportunity-{index}",
                opportunity_type=Opportunity.OpportunityType.GRANT,
                description="Searchable clean energy opportunity",
                status=Opportunity.Status.PUBLISHED,
                country_codes=["NG"],
                location_type=Opportunity.LocationType.REMOTE,
                experience_level=Opportunity.ExperienceLevel.ANY,
                published_at=timezone.now(),
            )
        Opportunity.objects.create(
            creator=self.owner,
            title="Cursor feed opportunity excluded",
            slug="cursor-feed-opportunity-excluded",
            opportunity_type=Opportunity.OpportunityType.GRANT,
            description="Searchable clean energy opportunity",
            status=Opportunity.Status.PUBLISHED,
            country_codes=["GH"],
            location_type=Opportunity.LocationType.REMOTE,
            experience_level=Opportunity.ExperienceLevel.ANY,
            published_at=timezone.now(),
        )
        Opportunity.objects.filter(
            title__startswith="Cursor feed opportunity"
        ).update(created_at=timezone.now())

        response = self.client.get(
            "/api/v1/opportunities/"
            "?search=cursor%20feed&country_codes=NG&page_size=5"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 5)
        self.assertNotIn("count", response.data)

        results = list(response.data["results"])
        next_url = response.data["next"]
        second_page = self.client.get(next_url)
        self.assertEqual(second_page.status_code, 200)
        previous_page = self.client.get(second_page.data["previous"])
        self.assertEqual(
            [item["id"] for item in previous_page.data["results"]],
            [item["id"] for item in results],
        )
        results.extend(second_page.data["results"])
        next_url = second_page.data["next"]
        while next_url:
            response = self.client.get(next_url)
            self.assertEqual(response.status_code, 200)
            results.extend(response.data["results"])
            next_url = response.data["next"]

        result_ids = [item["id"] for item in results]
        self.assertEqual(len(result_ids), 27)
        self.assertEqual(len(set(result_ids)), 27)
        self.assertTrue(all(item["country_codes"] == ["NG"] for item in results))

    def test_community_search_does_not_reveal_private_communities(self):
        Community.objects.create(
            creator=self.owner,
            name="Clean Energy Network",
            slug="clean-energy-network",
            community_type=Community.CommunityType.PUBLIC,
            description="Clean energy conversations",
        )
        Community.objects.create(
            creator=self.owner,
            name="Clean Energy Private Group",
            slug="clean-energy-private",
            community_type=Community.CommunityType.PRIVATE,
            description="Clean energy conversations",
        )

        response = self.client.get("/api/v1/communities/?search=clean")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["name"] for item in response.data["results"]],
            ["Clean Energy Network"],
        )

        private_communities = self.client.get(
            "/api/v1/communities/?search=clean&community_type=private"
        )
        self.assertEqual(private_communities.status_code, 200)
        self.assertEqual(private_communities.data["results"], [])


class OpenAPISchemaTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    def test_schema_includes_discovery_filters_and_pagination(self):
        response = self.client.get(
            "/api/schema/",
            HTTP_ACCEPT="application/vnd.oai.openapi+json",
            HTTP_HOST="localhost",
        )

        self.assertEqual(response.status_code, 200)
        schema = json.loads(response.content)
        self.assertIn("/api/v1/profiles/", schema["paths"])
        profile_parameters = {
            parameter["name"]
            for parameter in schema["paths"]["/api/v1/profiles/"]["get"][
                "parameters"
            ]
        }
        self.assertTrue(
            {"search", "country_code", "page", "page_size"} <= profile_parameters
        )
        opportunity_parameters = {
            parameter["name"]
            for parameter in schema["paths"]["/api/v1/opportunities/"]["get"][
                "parameters"
            ]
        }
        self.assertTrue(
            {"search", "country_codes", "cursor", "page_size"}
            <= opportunity_parameters
        )
        message_parameters = {
            parameter["name"]
            for parameter in schema["paths"]["/api/v1/messages/"]["get"][
                "parameters"
            ]
        }
        self.assertIn("conversation", message_parameters)
        schema_text = json.dumps(schema)
        for private_field in (
            "provider_user_id",
            "provider_email",
            "input_summary",
            "output_summary",
        ):
            self.assertNotIn(private_field, schema_text)

    def test_swagger_and_redoc_routes_are_available(self):
        for path in ("/api/docs/", "/api/redoc/"):
            with self.subTest(path=path):
                response = self.client.get(path, HTTP_HOST="localhost")
                self.assertEqual(response.status_code, 200)
                self.assertIn("text/html", response["Content-Type"])
