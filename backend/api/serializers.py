from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import serializers

from accounts.models import ExternalAuthProvider, Profile, User
from ai_audit.models import AIInteraction
from communities.models import Community, CommunityMembership, CommunityPost
from messaging.models import Conversation, ConversationParticipant, Message
from mentorship.models import MentorshipProfile, MentorshipRequest
from network.models import Connection
from notifications.models import Notification
from opportunities.models import Application, Opportunity
from organisations.models import Organisation, OrganisationMember


class RegistrationSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        min_length=8,
        max_length=128,
    )
    display_name = serializers.CharField(max_length=150)
    country_code = serializers.RegexField(r"^[A-Z]{2}$", max_length=2)
    username = serializers.CharField(
        max_length=150,
        required=False,
        allow_blank=True,
        allow_null=True,
    )

    def validate_email(self, value):
        normalized_email = User.objects.normalize_email_address(value)
        if User.objects.filter(email__iexact=normalized_email).exists():
            raise serializers.ValidationError(
                "An account with this email already exists."
            )
        return normalized_email

    def validate(self, attrs):
        candidate = User(
            email=attrs["email"],
            username=attrs.get("username"),
        )
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                {"password": list(exc.messages)}
            ) from exc
        return attrs


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_email(self, value):
        return User.objects.normalize_email_address(value)


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField(write_only=True, trim_whitespace=False)


class SocialCredentialSerializer(serializers.Serializer):
    credential = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        max_length=8192,
    )
    country_code = serializers.RegexField(
        r"^[A-Z]{2}$",
        max_length=2,
        required=False,
    )
    display_name = serializers.CharField(
        max_length=150,
        required=False,
        allow_blank=False,
    )


class RelatedUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username"]
        read_only_fields = fields


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "username",
            "is_active",
            "account_status",
            "email_verified_at",
            "last_login_at",
            "last_seen_at",
            "country_code",
            "preferred_locale",
            "preferred_timezone",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "email",
            "is_active",
            "account_status",
            "email_verified_at",
            "last_login_at",
            "last_seen_at",
            "created_at",
            "updated_at",
        ]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if request and request.user.is_staff:
            data["is_staff"] = instance.is_staff
            data["is_superuser"] = instance.is_superuser
        return data


class AuthTokenResponseSerializer(serializers.Serializer):
    user = UserSerializer(read_only=True)
    refresh = serializers.CharField(read_only=True)
    access = serializers.CharField(read_only=True)


class SocialLinkResponseSerializer(serializers.Serializer):
    provider = serializers.CharField(read_only=True)
    linked = serializers.BooleanField(read_only=True)


class HealthCheckSerializer(serializers.Serializer):
    status = serializers.CharField(read_only=True)


class ExternalAuthProviderSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExternalAuthProvider
        fields = ["id", "provider", "linked_at", "last_used_at"]
        read_only_fields = fields


class ProfileSerializer(serializers.ModelSerializer):
    user = RelatedUserSerializer(read_only=True)

    class Meta:
        model = Profile
        fields = [
            "id",
            "user",
            "display_name",
            "headline",
            "bio",
            "profile_type",
            "city",
            "country_code",
            "phone_e164",
            "website_url",
            "linkedin_url",
            "avatar_url",
            "skills",
            "industries",
            "languages",
            "visibility",
            "onboarding_completed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "user", "created_at", "updated_at"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if not request or not (
            request.user.is_staff or request.user.pk == instance.user_id
        ):
            data.pop("phone_e164", None)
            data.pop("onboarding_completed_at", None)
        return data


class OrganisationSerializer(serializers.ModelSerializer):
    owner = RelatedUserSerializer(read_only=True)

    class Meta:
        model = Organisation
        fields = [
            "id",
            "owner",
            "name",
            "slug",
            "organisation_type",
            "description",
            "country_code",
            "countries_of_operation",
            "city",
            "website_url",
            "logo_url",
            "industry",
            "size_band",
            "verification_status",
            "registration_number",
            "metadata",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "owner",
            "verification_status",
            "created_at",
            "updated_at",
        ]


class OrganisationMemberSerializer(serializers.ModelSerializer):
    user = RelatedUserSerializer(read_only=True)
    invited_by = RelatedUserSerializer(read_only=True)

    class Meta:
        model = OrganisationMember
        fields = [
            "id",
            "organisation",
            "user",
            "role",
            "status",
            "invited_by",
            "joined_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class OpportunitySerializer(serializers.ModelSerializer):
    creator = RelatedUserSerializer(read_only=True)

    class Meta:
        model = Opportunity
        fields = [
            "id",
            "creator",
            "organisation",
            "title",
            "slug",
            "opportunity_type",
            "description",
            "status",
            "country_codes",
            "location_type",
            "city",
            "industry",
            "experience_level",
            "currency",
            "budget_min",
            "budget_max",
            "application_deadline",
            "published_at",
            "closed_at",
            "metadata",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "creator",
            "status",
            "published_at",
            "closed_at",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        low = attrs.get("budget_min", getattr(self.instance, "budget_min", None))
        high = attrs.get("budget_max", getattr(self.instance, "budget_max", None))
        currency = attrs.get("currency", getattr(self.instance, "currency", None))
        if low is not None and high is not None and high < low:
            raise serializers.ValidationError(
                {"budget_max": "Must be greater than or equal to budget_min."}
            )
        if (low is not None or high is not None) and not currency:
            raise serializers.ValidationError(
                {"currency": "Currency is required when a budget is provided."}
            )
        return attrs


class ApplicationSerializer(serializers.ModelSerializer):
    applicant = RelatedUserSerializer(read_only=True)
    reviewer = RelatedUserSerializer(read_only=True)

    class Meta:
        model = Application
        fields = [
            "id",
            "opportunity",
            "applicant",
            "status",
            "cover_message",
            "form_data",
            "submitted_at",
            "reviewed_at",
            "reviewer",
            "withdrawn_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "applicant",
            "status",
            "submitted_at",
            "reviewed_at",
            "reviewer",
            "withdrawn_at",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        opportunity = attrs.get("opportunity", getattr(self.instance, "opportunity", None))
        if opportunity is None:
            return attrs
        if opportunity.status != Opportunity.Status.PUBLISHED:
            raise serializers.ValidationError(
                {"opportunity": "Applications are only accepted for published opportunities."}
            )
        if (
            opportunity.application_deadline is not None
            and opportunity.application_deadline <= timezone.now()
        ):
            raise serializers.ValidationError(
                {"opportunity": "The application deadline has passed."}
            )
        return attrs


class ApplicationReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            Application.Status.UNDER_REVIEW,
            Application.Status.SHORTLISTED,
            Application.Status.ACCEPTED,
            Application.Status.REJECTED,
        ]
    )


class ConnectionSerializer(serializers.ModelSerializer):
    requester = RelatedUserSerializer(read_only=True)
    recipient = RelatedUserSerializer(read_only=True)
    recipient_id = serializers.PrimaryKeyRelatedField(
        source="recipient", queryset=User.objects.all(), write_only=True
    )

    class Meta:
        model = Connection
        fields = [
            "id",
            "requester",
            "recipient",
            "recipient_id",
            "status",
            "message",
            "responded_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "requester",
            "recipient",
            "status",
            "responded_at",
            "created_at",
            "updated_at",
        ]

    def validate_recipient_id(self, recipient):
        request = self.context["request"]
        if recipient.pk == request.user.pk:
            raise serializers.ValidationError("You cannot connect with yourself.")
        return recipient


class ConnectionResponseSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[Connection.Status.ACCEPTED, Connection.Status.DECLINED, Connection.Status.BLOCKED]
    )


class ConversationSerializer(serializers.ModelSerializer):
    created_by = RelatedUserSerializer(read_only=True)

    class Meta:
        model = Conversation
        fields = [
            "id",
            "conversation_type",
            "title",
            "created_by",
            "last_message_at",
            "status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ConversationCreateSerializer(serializers.Serializer):
    conversation_type = serializers.ChoiceField(choices=Conversation.ConversationType.choices)
    title = serializers.CharField(max_length=255, required=False, allow_null=True, allow_blank=True)
    participant_ids = serializers.ListField(
        child=serializers.UUIDField(), allow_empty=False, write_only=True
    )


class ConversationParticipantSerializer(serializers.ModelSerializer):
    user = RelatedUserSerializer(read_only=True)

    class Meta:
        model = ConversationParticipant
        fields = [
            "id",
            "conversation",
            "user",
            "role",
            "status",
            "last_read_at",
            "joined_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class MessageSerializer(serializers.ModelSerializer):
    sender = RelatedUserSerializer(read_only=True)

    class Meta:
        model = Message
        fields = [
            "id",
            "conversation",
            "sender",
            "body",
            "message_type",
            "attachment_urls",
            "metadata",
            "status",
            "edited_at",
            "deleted_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "sender",
            "status",
            "edited_at",
            "deleted_at",
            "created_at",
            "updated_at",
        ]


class MessageCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Message
        fields = [
            "conversation",
            "body",
            "message_type",
            "attachment_urls",
            "metadata",
        ]


class MessageEditSerializer(serializers.Serializer):
    body = serializers.CharField(allow_blank=True)


class CommunitySerializer(serializers.ModelSerializer):
    creator = RelatedUserSerializer(read_only=True)

    class Meta:
        model = Community
        fields = [
            "id",
            "creator",
            "organisation",
            "name",
            "slug",
            "community_type",
            "description",
            "country_code",
            "rules",
            "status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "creator", "status", "created_at", "updated_at"]


class CommunityMembershipSerializer(serializers.ModelSerializer):
    user = RelatedUserSerializer(read_only=True)

    class Meta:
        model = CommunityMembership
        fields = [
            "id",
            "community",
            "user",
            "role",
            "status",
            "joined_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class CommunityPostSerializer(serializers.ModelSerializer):
    author = RelatedUserSerializer(read_only=True)

    class Meta:
        model = CommunityPost
        fields = [
            "id",
            "community",
            "author",
            "title",
            "body",
            "post_type",
            "status",
            "attachment_urls",
            "published_at",
            "deleted_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "author",
            "status",
            "published_at",
            "deleted_at",
            "created_at",
            "updated_at",
        ]


class MentorshipProfileSerializer(serializers.ModelSerializer):
    user = RelatedUserSerializer(read_only=True)

    class Meta:
        model = MentorshipProfile
        fields = [
            "id",
            "user",
            "role_type",
            "headline",
            "bio",
            "expertise_areas",
            "industries",
            "country_codes",
            "languages",
            "availability_status",
            "max_mentees",
            "session_format",
            "is_published",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "user", "created_at", "updated_at"]


class MentorshipRequestSerializer(serializers.ModelSerializer):
    mentee = RelatedUserSerializer(read_only=True)
    mentor = RelatedUserSerializer(read_only=True)
    mentor_id = serializers.PrimaryKeyRelatedField(
        source="mentor", queryset=User.objects.all(), write_only=True
    )

    class Meta:
        model = MentorshipRequest
        fields = [
            "id",
            "mentee",
            "mentor",
            "mentor_id",
            "mentorship_profile",
            "status",
            "message",
            "goals",
            "requested_at",
            "responded_at",
            "started_at",
            "ended_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "mentee",
            "mentor",
            "status",
            "requested_at",
            "responded_at",
            "started_at",
            "ended_at",
            "created_at",
            "updated_at",
        ]

    def validate(self, attrs):
        request = self.context["request"]
        mentor = attrs["mentor"]
        profile = attrs.get("mentorship_profile")
        if mentor.pk == request.user.pk:
            raise serializers.ValidationError("You cannot request mentorship from yourself.")
        if profile and profile.user_id != mentor.pk:
            raise serializers.ValidationError(
                {"mentorship_profile": "The selected profile does not belong to the mentor."}
            )
        if not MentorshipProfile.objects.filter(
            user=mentor,
            is_published=True,
            role_type__in=[
                MentorshipProfile.RoleType.MENTOR,
                MentorshipProfile.RoleType.BOTH,
            ],
        ).exists():
            raise serializers.ValidationError(
                {"mentor_id": "The selected user does not have a published mentor profile."}
            )
        return attrs


class NotificationSerializer(serializers.ModelSerializer):
    actor = RelatedUserSerializer(read_only=True)

    class Meta:
        model = Notification
        fields = [
            "id",
            "actor",
            "notification_type",
            "title",
            "body",
            "target_type",
            "target_id",
            "payload",
            "read_at",
            "delivery_status",
            "delivered_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class AIInteractionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIInteraction
        fields = [
            "id",
            "session_id",
            "feature",
            "provider",
            "model_name",
            "status",
            "input_token_count",
            "output_token_count",
            "estimated_cost",
            "currency",
            "latency_ms",
            "error_code",
            "started_at",
            "completed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class AIInteractionStartSerializer(serializers.Serializer):
    session_id = serializers.UUIDField(required=False, allow_null=True)
    feature = serializers.CharField(max_length=100)
    provider = serializers.CharField(max_length=100)
    model_name = serializers.CharField(max_length=100, required=False, allow_null=True)


class AIInteractionCompletionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            AIInteraction.Status.SUCCEEDED,
            AIInteraction.Status.FAILED,
            AIInteraction.Status.BLOCKED,
        ]
    )
    input_token_count = serializers.IntegerField(
        required=False, allow_null=True, min_value=0
    )
    output_token_count = serializers.IntegerField(
        required=False, allow_null=True, min_value=0
    )
    estimated_cost = serializers.DecimalField(
        max_digits=12, decimal_places=6, required=False, allow_null=True, min_value=0
    )
    currency = serializers.RegexField(
        regex=r"^[A-Z]{3}$", required=False, allow_null=True
    )
    latency_ms = serializers.IntegerField(required=False, allow_null=True, min_value=0)
    error_code = serializers.CharField(
        max_length=100, required=False, allow_null=True, allow_blank=True
    )

    def validate(self, attrs):
        if attrs["status"] == AIInteraction.Status.FAILED and not attrs.get("error_code"):
            raise serializers.ValidationError(
                {"error_code": "Failed interactions require a safe error code."}
            )
        if attrs.get("estimated_cost") is not None and not attrs.get("currency"):
            raise serializers.ValidationError(
                {"currency": "Currency is required when an estimated cost is provided."}
            )
        return attrs
