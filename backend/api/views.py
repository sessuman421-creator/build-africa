from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import (
    MethodNotAllowed,
    PermissionDenied,
    ValidationError,
)
from rest_framework.filters import SearchFilter
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import ExternalAuthProvider, Profile, User
from ai_audit.models import AIInteraction
from ai_audit.services import complete_ai_interaction, start_ai_interaction
from communities.models import Community, CommunityMembership, CommunityPost
from communities.services import (
    approve_community_membership,
    create_community,
    join_community,
    publish_community_post,
    soft_delete_community_post,
)
from messaging.models import Conversation, ConversationParticipant, Message
from messaging.services import (
    create_conversation,
    edit_message,
    send_message,
    soft_delete_message,
)
from mentorship.models import MentorshipProfile, MentorshipRequest
from mentorship.services import (
    accept_mentorship_request,
    activate_mentorship,
    cancel_mentorship_request,
    complete_mentorship,
    decline_mentorship_request,
)
from network.models import Connection
from network.services import respond_to_connection
from notifications.models import Notification
from notifications.services import mark_notification_read
from opportunities.models import Application, Opportunity
from opportunities.services import (
    close_opportunity,
    publish_opportunity,
    review_application,
    submit_application,
    withdraw_application,
)
from organisations.models import Organisation, OrganisationMember
from organisations.services import create_organisation

from api.filters import (
    CommunityFilter,
    MessageFilter,
    OpportunityFilter,
    OrganisationFilter,
    ProfileFilter,
)
from api.pagination import CreatedAtCursorPagination
from api.permissions import (
    CanManageApplication,
    CanManageOpportunity,
    HasOrganisationRole,
    IsActiveConversationParticipant,
    IsApplicationApplicant,
    IsCommunityModeratorOrOwner,
    IsCommunityPostAuthorOrModerator,
    IsConnectionRecipient,
    IsOwnerOrReadOnly,
    IsRecipient,
    IsSelfOrStaff,
)
from api.serializers import (
    AIInteractionSerializer,
    AIInteractionCompletionSerializer,
    AIInteractionStartSerializer,
    ApplicationReviewSerializer,
    ApplicationSerializer,
    CommunityMembershipSerializer,
    CommunityPostSerializer,
    CommunitySerializer,
    ConnectionResponseSerializer,
    ConnectionSerializer,
    ConversationCreateSerializer,
    ConversationParticipantSerializer,
    ConversationSerializer,
    ExternalAuthProviderSerializer,
    HealthCheckSerializer,
    MentorshipProfileSerializer,
    MentorshipRequestSerializer,
    MessageCreateSerializer,
    MessageEditSerializer,
    MessageSerializer,
    NotificationSerializer,
    OpportunitySerializer,
    OrganisationMemberSerializer,
    OrganisationSerializer,
    ProfileSerializer,
    UserSerializer,
)


def _service_call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    except PermissionError as exc:
        raise PermissionDenied(str(exc)) from exc


class HealthCheckView(APIView):
    permission_classes = [permissions.AllowAny]

    @extend_schema(responses=HealthCheckSerializer)
    def get(self, request):
        return Response({"status": "ok"})


class UserViewSet(viewsets.ModelViewSet):
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated, IsSelfOrStaff]
    http_method_names = ["get", "put", "patch", "head", "options"]

    def get_queryset(self):
        queryset = User.objects.all()
        if not self.request.user.is_staff:
            queryset = queryset.filter(pk=self.request.user.pk)
        return queryset


class ExternalAuthProviderViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ExternalAuthProvider.objects.none()
    serializer_class = ExternalAuthProviderSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = ExternalAuthProvider.objects.all()
        if not self.request.user.is_staff:
            queryset = queryset.filter(user=self.request.user)
        return queryset


class ProfileViewSet(viewsets.ModelViewSet):
    serializer_class = ProfileSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_class = ProfileFilter
    search_fields = ["display_name", "headline", "bio", "city", "country_code"]

    def get_permissions(self):
        if self.request.method in permissions.SAFE_METHODS:
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated(), IsOwnerOrReadOnly()]

    def get_queryset(self):
        queryset = Profile.objects.select_related("user")
        user = self.request.user
        if user.is_staff:
            return queryset
        visibility = Q(visibility=Profile.Visibility.PUBLIC)
        if user.is_authenticated:
            visibility |= Q(visibility=Profile.Visibility.MEMBERS) | Q(user=user)
        return queryset.filter(visibility).distinct()

    def perform_create(self, serializer):
        if Profile.objects.filter(user=self.request.user).exists():
            raise ValidationError("This user already has a profile.")
        serializer.save(user=self.request.user)


class OrganisationViewSet(viewsets.ModelViewSet):
    serializer_class = OrganisationSerializer
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_class = OrganisationFilter
    search_fields = ["name", "description", "city", "country_code", "industry"]

    def get_permissions(self):
        if self.request.method in permissions.SAFE_METHODS:
            return [permissions.AllowAny()]
        if self.action == "destroy":
            self.required_organisation_roles = {OrganisationMember.Role.OWNER}
        else:
            self.required_organisation_roles = {
                OrganisationMember.Role.OWNER,
                OrganisationMember.Role.ADMIN,
            }
        return [permissions.IsAuthenticated(), HasOrganisationRole()]

    def get_queryset(self):
        return Organisation.objects.select_related("owner")

    def perform_create(self, serializer):
        organisation = _service_call(
            create_organisation,
            owner=self.request.user,
            **serializer.validated_data,
        )
        serializer.instance = organisation


class OrganisationMemberViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = OrganisationMember.objects.none()
    serializer_class = OrganisationMemberSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        if user.is_staff:
            return OrganisationMember.objects.select_related(
                "organisation", "user", "invited_by"
            )
        return (
            OrganisationMember.objects.select_related(
                "organisation", "user", "invited_by"
            )
            .filter(
                Q(user=user)
                | Q(
                    organisation__memberships__user=user,
                    organisation__memberships__status=OrganisationMember.Status.ACTIVE,
                    organisation__memberships__role__in=[
                        OrganisationMember.Role.OWNER,
                        OrganisationMember.Role.ADMIN,
                        OrganisationMember.Role.MANAGER,
                    ],
                )
            )
            .distinct()
        )


class OpportunityViewSet(viewsets.ModelViewSet):
    serializer_class = OpportunitySerializer
    pagination_class = CreatedAtCursorPagination
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_class = OpportunityFilter
    search_fields = [
        "title",
        "description",
        "city",
        "industry",
        "organisation__name",
    ]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [permissions.AllowAny()]
        if self.action == "create":
            return [permissions.IsAuthenticated()]
        return [permissions.IsAuthenticated(), CanManageOpportunity()]

    def get_queryset(self):
        queryset = Opportunity.objects.select_related("creator", "organisation")
        user = self.request.user
        if user.is_staff:
            return queryset
        visible = Q(status=Opportunity.Status.PUBLISHED)
        if user.is_authenticated:
            visible |= Q(creator=user) | Q(
                organisation__memberships__user=user,
                organisation__memberships__status=OrganisationMember.Status.ACTIVE,
                organisation__memberships__role__in=[
                    OrganisationMember.Role.OWNER,
                    OrganisationMember.Role.ADMIN,
                    OrganisationMember.Role.MANAGER,
                ],
            )
        return queryset.filter(visible).distinct()

    def perform_create(self, serializer):
        organisation = serializer.validated_data.get("organisation")
        if organisation and not OrganisationMember.objects.filter(
            organisation=organisation,
            user=self.request.user,
            status=OrganisationMember.Status.ACTIVE,
            role__in=[
                OrganisationMember.Role.OWNER,
                OrganisationMember.Role.ADMIN,
                OrganisationMember.Role.MANAGER,
            ],
        ).exists():
            raise PermissionDenied(
                "An active organisation owner, admin, or manager is required."
            )
        serializer.save(creator=self.request.user)

    def perform_update(self, serializer):
        organisation = serializer.validated_data.get(
            "organisation", serializer.instance.organisation
        )
        if organisation and not OrganisationMember.objects.filter(
            organisation=organisation,
            user=self.request.user,
            status=OrganisationMember.Status.ACTIVE,
            role__in=[
                OrganisationMember.Role.OWNER,
                OrganisationMember.Role.ADMIN,
                OrganisationMember.Role.MANAGER,
            ],
        ).exists():
            raise PermissionDenied(
                "An active organisation owner, admin, or manager is required."
            )
        serializer.save()

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        opportunity = self.get_object()
        result = _service_call(publish_opportunity, opportunity)
        return Response(self.get_serializer(result).data)

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        opportunity = self.get_object()
        result = _service_call(close_opportunity, opportunity)
        return Response(self.get_serializer(result).data)


class ApplicationViewSet(viewsets.ModelViewSet):
    queryset = Application.objects.none()
    serializer_class = ApplicationSerializer
    http_method_names = ["get", "post", "put", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("list", "retrieve", "create"):
            return [permissions.IsAuthenticated()]
        if self.action in ("submit", "withdraw", "update", "partial_update", "destroy"):
            return [permissions.IsAuthenticated(), IsApplicationApplicant()]
        if self.action == "review":
            return [permissions.IsAuthenticated(), CanManageApplication()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        queryset = Application.objects.select_related(
            "applicant", "reviewer", "opportunity", "opportunity__creator",
            "opportunity__organisation",
        )
        user = self.request.user
        if user.is_staff:
            return queryset
        return queryset.filter(
            Q(applicant=user)
            | Q(opportunity__creator=user)
            | Q(
                opportunity__organisation__memberships__user=user,
                opportunity__organisation__memberships__status=OrganisationMember.Status.ACTIVE,
                opportunity__organisation__memberships__role__in=[
                    OrganisationMember.Role.OWNER,
                    OrganisationMember.Role.ADMIN,
                    OrganisationMember.Role.MANAGER,
                ],
            )
        ).distinct()

    def perform_create(self, serializer):
        serializer.save(applicant=self.request.user)

    def perform_update(self, serializer):
        if serializer.instance.status != Application.Status.DRAFT:
            raise ValidationError("Only draft applications can be edited.")
        serializer.save()

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        application = self.get_object()
        opportunity = application.opportunity
        if opportunity.status != Opportunity.Status.PUBLISHED:
            raise ValidationError("The opportunity is not accepting applications.")
        if (
            opportunity.application_deadline is not None
            and opportunity.application_deadline <= timezone.now()
        ):
            raise ValidationError("The application deadline has passed.")
        result = _service_call(submit_application, application)
        return Response(self.get_serializer(result).data)

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        application = self.get_object()
        input_serializer = ApplicationReviewSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        result = _service_call(
            review_application,
            application,
            reviewer=request.user,
            status=input_serializer.validated_data["status"],
        )
        return Response(self.get_serializer(result).data)

    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        application = self.get_object()
        result = _service_call(withdraw_application, application)
        return Response(self.get_serializer(result).data)


class ConnectionViewSet(viewsets.ModelViewSet):
    queryset = Connection.objects.none()
    serializer_class = ConnectionSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "respond":
            return [permissions.IsAuthenticated(), IsConnectionRecipient()]
        if self.action in ("update", "partial_update", "destroy"):
            return [permissions.IsAuthenticated(), IsConnectionRecipient()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        queryset = Connection.objects.select_related("requester", "recipient")
        user = self.request.user
        if user.is_staff:
            return queryset
        return queryset.filter(Q(requester=user) | Q(recipient=user))

    def perform_create(self, serializer):
        serializer.save(requester=self.request.user)

    @action(detail=True, methods=["post"])
    def respond(self, request, pk=None):
        connection = self.get_object()
        input_serializer = ConnectionResponseSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        result = _service_call(
            respond_to_connection,
            connection,
            respondent=request.user,
            status=input_serializer.validated_data["status"],
        )
        return Response(self.get_serializer(result).data)


class ConversationViewSet(viewsets.ModelViewSet):
    queryset = Conversation.objects.none()
    serializer_class = ConversationSerializer
    permission_classes = [permissions.IsAuthenticated, IsActiveConversationParticipant]
    http_method_names = ["get", "post", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return ConversationCreateSerializer
        return ConversationSerializer

    def get_queryset(self):
        queryset = Conversation.objects.all()
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(
            participants__user=self.request.user,
            participants__status=ConversationParticipant.Status.ACTIVE,
            status=Conversation.Status.ACTIVE,
        ).distinct()

    def create(self, request, *args, **kwargs):
        input_serializer = self.get_serializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        conversation = _service_call(
            create_conversation,
            created_by=request.user,
            **input_serializer.validated_data,
        )
        return Response(
            ConversationSerializer(
                conversation, context=self.get_serializer_context()
            ).data,
            status=status.HTTP_201_CREATED,
        )


class ConversationParticipantViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ConversationParticipant.objects.none()
    serializer_class = ConversationParticipantSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = ConversationParticipant.objects.select_related(
            "conversation", "user"
        )
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(
            conversation__status=Conversation.Status.ACTIVE,
            conversation__participants__user=self.request.user,
            conversation__participants__status=ConversationParticipant.Status.ACTIVE,
        ).distinct()


class MessageViewSet(viewsets.ModelViewSet):
    queryset = Message.objects.none()
    serializer_class = MessageSerializer
    pagination_class = CreatedAtCursorPagination
    filter_backends = [DjangoFilterBackend]
    filterset_class = MessageFilter
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return MessageCreateSerializer
        if self.action == "edit":
            return MessageEditSerializer
        return MessageSerializer

    def get_permissions(self):
        return [
            permissions.IsAuthenticated(),
            IsActiveConversationParticipant(),
            IsOwnerOrReadOnly(),
        ]

    def get_queryset(self):
        queryset = Message.objects.select_related("conversation", "sender")
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(
            conversation__status=Conversation.Status.ACTIVE,
            conversation__participants__user=self.request.user,
            conversation__participants__status=ConversationParticipant.Status.ACTIVE,
        ).distinct()

    def create(self, request, *args, **kwargs):
        input_serializer = self.get_serializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        result = _service_call(
            send_message,
            conversation=input_serializer.validated_data["conversation"],
            sender=request.user,
            message_type=input_serializer.validated_data["message_type"],
            body=input_serializer.validated_data.get("body"),
            attachment_urls=input_serializer.validated_data.get("attachment_urls"),
            metadata=input_serializer.validated_data.get("metadata"),
        )
        return Response(
            MessageSerializer(result, context=self.get_serializer_context()).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["patch"])
    def edit(self, request, pk=None):
        message = self.get_object()
        input_serializer = MessageEditSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        result = _service_call(
            edit_message,
            message,
            editor=request.user,
            body=input_serializer.validated_data["body"],
        )
        return Response(MessageSerializer(result, context=self.get_serializer_context()).data)

    def destroy(self, request, *args, **kwargs):
        message = self.get_object()
        result = _service_call(soft_delete_message, message, deleter=request.user)
        return Response(
            MessageSerializer(result, context=self.get_serializer_context()).data
        )

    def update(self, request, *args, **kwargs):
        raise MethodNotAllowed(request.method)

    def partial_update(self, request, *args, **kwargs):
        raise MethodNotAllowed(request.method)


class CommunityViewSet(viewsets.ModelViewSet):
    serializer_class = CommunitySerializer
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_class = CommunityFilter
    search_fields = ["name", "description", "country_code"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [permissions.AllowAny()]
        if self.action == "join":
            return [permissions.IsAuthenticated()]
        if self.action == "create":
            return [permissions.IsAuthenticated()]
        return [permissions.IsAuthenticated(), IsCommunityModeratorOrOwner()]

    def get_queryset(self):
        queryset = Community.objects.select_related("creator", "organisation").filter(
            status=Community.Status.ACTIVE
        )
        user = self.request.user
        if user.is_staff:
            return Community.objects.select_related("creator", "organisation")
        if self.action == "join":
            return queryset
        visible = Q(
            community_type__in=[
                Community.CommunityType.PUBLIC,
                Community.CommunityType.COUNTRY,
                Community.CommunityType.INDUSTRY,
            ]
        )
        if user.is_authenticated:
            visible |= Q(creator=user) | Q(
                memberships__user=user,
                memberships__status=CommunityMembership.Status.ACTIVE,
            ) | Q(
                organisation__memberships__user=user,
                organisation__memberships__status=OrganisationMember.Status.ACTIVE,
            )
        return queryset.filter(visible).distinct()

    def perform_create(self, serializer):
        organisation = serializer.validated_data.get("organisation")
        if organisation and not OrganisationMember.objects.filter(
            organisation=organisation,
            user=self.request.user,
            status=OrganisationMember.Status.ACTIVE,
            role__in=[
                OrganisationMember.Role.OWNER,
                OrganisationMember.Role.ADMIN,
                OrganisationMember.Role.MANAGER,
            ],
        ).exists():
            raise PermissionDenied(
                "An active organisation owner, admin, or manager is required."
            )
        community = _service_call(
            create_community,
            creator=self.request.user,
            **serializer.validated_data,
        )
        serializer.instance = community

    @action(detail=True, methods=["post"])
    def join(self, request, pk=None):
        community = self.get_object()
        membership = _service_call(
            join_community, community=community, user=request.user
        )
        return Response(
            CommunityMembershipSerializer(
                membership, context=self.get_serializer_context()
            ).data,
            status=status.HTTP_200_OK,
        )


class CommunityMembershipViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = CommunityMembership.objects.none()
    serializer_class = CommunityMembershipSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        queryset = CommunityMembership.objects.select_related("community", "user")
        user = self.request.user
        if user.is_staff:
            return queryset
        return queryset.filter(
            Q(user=user)
            | Q(community__creator=user)
            | Q(
                community__memberships__user=user,
                community__memberships__status=CommunityMembership.Status.ACTIVE,
                community__memberships__role__in=[
                    CommunityMembership.Role.OWNER,
                    CommunityMembership.Role.MODERATOR,
                ],
            )
        ).distinct()

    @action(
        detail=True,
        methods=["post"],
        permission_classes=[permissions.IsAuthenticated, IsCommunityModeratorOrOwner],
    )
    def approve(self, request, pk=None):
        membership = self.get_object()
        result = _service_call(
            approve_community_membership, membership, approver=request.user
        )
        return Response(self.get_serializer(result).data)


class CommunityPostViewSet(viewsets.ModelViewSet):
    serializer_class = CommunityPostSerializer
    pagination_class = CreatedAtCursorPagination

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [permissions.AllowAny()]
        return [
            permissions.IsAuthenticated(),
            IsCommunityPostAuthorOrModerator(),
        ]

    def get_queryset(self):
        queryset = CommunityPost.objects.select_related(
            "community", "author", "community__creator"
        )
        user = self.request.user
        if user.is_staff:
            return queryset
        visible_community_filter = Q(
            community_type__in=[
                Community.CommunityType.PUBLIC,
                Community.CommunityType.COUNTRY,
                Community.CommunityType.INDUSTRY,
            ]
        )
        if user.is_authenticated:
            visible_community_filter |= Q(creator=user) | Q(
                memberships__user=user,
                memberships__status=CommunityMembership.Status.ACTIVE,
            ) | Q(
                organisation__memberships__user=user,
                organisation__memberships__status=OrganisationMember.Status.ACTIVE,
            )
        visible_communities = Community.objects.filter(
            status=Community.Status.ACTIVE
        ).filter(visible_community_filter)
        visible = Q(
            community__in=visible_communities,
            status=CommunityPost.Status.PUBLISHED,
        )
        if user.is_authenticated:
            visible |= Q(author=user)
        return queryset.filter(visible).distinct()

    def perform_create(self, serializer):
        community = serializer.validated_data["community"]
        if community.status != Community.Status.ACTIVE:
            raise ValidationError("Posts can only be created in active communities.")
        if self.request.user.pk != community.creator_id and not (
            CommunityMembership.objects.filter(
                community=community,
                user=self.request.user,
                status=CommunityMembership.Status.ACTIVE,
            ).exists()
        ):
            raise PermissionDenied("An active community membership is required.")
        serializer.save(author=self.request.user)

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        post = self.get_object()
        result = _service_call(publish_community_post, post)
        return Response(self.get_serializer(result).data)

    def destroy(self, request, *args, **kwargs):
        post = self.get_object()
        result = _service_call(
            soft_delete_community_post, post, deleter=request.user
        )
        return Response(self.get_serializer(result).data)


class MentorshipProfileViewSet(viewsets.ModelViewSet):
    serializer_class = MentorshipProfileSerializer

    def get_permissions(self):
        if self.request.method in permissions.SAFE_METHODS:
            return [permissions.AllowAny()]
        return [permissions.IsAuthenticated(), IsOwnerOrReadOnly()]

    def get_queryset(self):
        queryset = MentorshipProfile.objects.select_related("user")
        user = self.request.user
        if user.is_staff:
            return queryset
        visible = Q(is_published=True)
        if user.is_authenticated:
            visible |= Q(user=user)
        return queryset.filter(visible)

    def perform_create(self, serializer):
        if MentorshipProfile.objects.filter(user=self.request.user).exists():
            raise ValidationError("This user already has a mentorship profile.")
        serializer.save(user=self.request.user)


class MentorshipRequestViewSet(viewsets.ModelViewSet):
    queryset = MentorshipRequest.objects.none()
    serializer_class = MentorshipRequestSerializer
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "create":
            return [permissions.IsAuthenticated()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        queryset = MentorshipRequest.objects.select_related(
            "mentee", "mentor", "mentorship_profile"
        )
        user = self.request.user
        if user.is_staff:
            return queryset
        return queryset.filter(Q(mentee=user) | Q(mentor=user))

    def perform_create(self, serializer):
        serializer.save(mentee=self.request.user)

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        mentorship_request = self.get_object()
        result = _service_call(
            accept_mentorship_request, mentorship_request, mentor=request.user
        )
        return Response(self.get_serializer(result).data)

    @action(detail=True, methods=["post"])
    def decline(self, request, pk=None):
        mentorship_request = self.get_object()
        result = _service_call(
            decline_mentorship_request, mentorship_request, mentor=request.user
        )
        return Response(self.get_serializer(result).data)

    @action(detail=True, methods=["post"])
    def activate(self, request, pk=None):
        mentorship_request = self.get_object()
        result = _service_call(
            activate_mentorship, mentorship_request, actor=request.user
        )
        return Response(self.get_serializer(result).data)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        mentorship_request = self.get_object()
        result = _service_call(
            complete_mentorship, mentorship_request, actor=request.user
        )
        return Response(self.get_serializer(result).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        mentorship_request = self.get_object()
        result = _service_call(
            cancel_mentorship_request, mentorship_request, actor=request.user
        )
        return Response(self.get_serializer(result).data)


class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Notification.objects.none()
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated, IsRecipient]
    pagination_class = CreatedAtCursorPagination

    def get_queryset(self):
        queryset = Notification.objects.select_related("actor")
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(recipient=self.request.user)

    @action(detail=True, methods=["post"])
    def mark_read(self, request, pk=None):
        notification = self.get_object()
        result = _service_call(
            mark_notification_read, notification, recipient=request.user
        )
        return Response(self.get_serializer(result).data)


class AIInteractionViewSet(viewsets.ModelViewSet):
    queryset = AIInteraction.objects.none()
    serializer_class = AIInteractionSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return AIInteractionStartSerializer
        if self.action == "complete":
            return AIInteractionCompletionSerializer
        return AIInteractionSerializer

    def get_permissions(self):
        if self.action == "complete":
            return [permissions.IsAdminUser()]
        return [permissions.IsAuthenticated()]

    def get_queryset(self):
        queryset = AIInteraction.objects.all()
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(user=self.request.user)

    def create(self, request, *args, **kwargs):
        input_serializer = self.get_serializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        interaction = _service_call(
            start_ai_interaction,
            user=request.user,
            **input_serializer.validated_data,
        )
        return Response(
            AIInteractionSerializer(
                interaction, context=self.get_serializer_context()
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        interaction = self.get_object()
        input_serializer = self.get_serializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        result = _service_call(
            complete_ai_interaction,
            interaction,
            **input_serializer.validated_data,
        )
        return Response(
            AIInteractionSerializer(result, context=self.get_serializer_context()).data
        )
