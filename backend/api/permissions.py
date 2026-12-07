from rest_framework.permissions import BasePermission, SAFE_METHODS

from communities.models import CommunityMembership
from messaging.models import Conversation, ConversationParticipant
from network.models import Connection
from opportunities.models import Application, Opportunity
from organisations.models import OrganisationMember


class IsSelfOrStaff(BasePermission):
    def has_object_permission(self, request, view, obj):
        return bool(
            request.user.is_authenticated
            and (
                request.user.is_staff
                or getattr(obj, "pk", None) == request.user.pk
                or getattr(obj, "user_id", None) == request.user.pk
            )
        )


class IsOwnerOrReadOnly(BasePermission):
    owner_fields = (
        "owner_id",
        "creator_id",
        "author_id",
        "sender_id",
        "applicant_id",
        "mentee_id",
        "user_id",
    )

    def has_object_permission(self, request, view, obj):
        if request.method in SAFE_METHODS:
            return True
        if not request.user.is_authenticated:
            return False
        return request.user.is_staff or any(
            getattr(obj, field, None) == request.user.pk
            for field in self.owner_fields
        )


class IsRecipient(BasePermission):
    def has_object_permission(self, request, view, obj):
        if not request.user.is_authenticated:
            return False
        return request.user.is_staff or getattr(
            obj, "recipient_id", None
        ) == request.user.pk


class HasOrganisationRole(BasePermission):
    allowed_roles = {
        OrganisationMember.Role.OWNER,
        OrganisationMember.Role.ADMIN,
    }

    def has_object_permission(self, request, view, obj):
        if not request.user.is_authenticated:
            return False
        if request.user.is_staff:
            return True

        organisation_id = getattr(obj, "organisation_id", None)
        if organisation_id is None and isinstance(obj, OrganisationMember):
            organisation_id = obj.organisation_id
        if organisation_id is None and hasattr(obj, "memberships"):
            organisation_id = obj.pk
        if organisation_id is None:
            return False

        roles = getattr(view, "required_organisation_roles", self.allowed_roles)
        return OrganisationMember.objects.filter(
            organisation_id=organisation_id,
            user=request.user,
            status=OrganisationMember.Status.ACTIVE,
            role__in=roles,
        ).exists()


class IsActiveConversationParticipant(BasePermission):
    def has_object_permission(self, request, view, obj):
        if not request.user.is_authenticated:
            return False
        if request.user.is_staff:
            return True
        conversation_id = getattr(obj, "conversation_id", None)
        if conversation_id is None and isinstance(obj, Conversation):
            conversation_id = obj.pk
        if conversation_id is None:
            return False
        return ConversationParticipant.objects.filter(
            conversation_id=conversation_id,
            conversation__status=Conversation.Status.ACTIVE,
            user=request.user,
            status=ConversationParticipant.Status.ACTIVE,
        ).exists()


class IsCommunityModeratorOrOwner(BasePermission):
    def has_object_permission(self, request, view, obj):
        if not request.user.is_authenticated:
            return False
        if request.user.is_staff:
            return True
        community_id = getattr(obj, "community_id", None)
        if community_id is None and hasattr(obj, "memberships"):
            community_id = obj.pk
        if community_id is None:
            return False
        community = getattr(obj, "community", obj)
        if getattr(community, "creator_id", None) == request.user.pk:
            return True
        return CommunityMembership.objects.filter(
            community_id=community_id,
            user=request.user,
            role__in=[
                CommunityMembership.Role.OWNER,
                CommunityMembership.Role.MODERATOR,
            ],
            status=CommunityMembership.Status.ACTIVE,
        ).exists()


class IsCommunityPostAuthorOrModerator(BasePermission):
    def has_object_permission(self, request, view, obj):
        if not request.user.is_authenticated:
            return False
        if request.user.is_staff or obj.author_id == request.user.pk:
            return True
        return IsCommunityModeratorOrOwner().has_object_permission(
            request, view, obj
        )


class CanManageOpportunity(BasePermission):
    allowed_roles = {
        OrganisationMember.Role.OWNER,
        OrganisationMember.Role.ADMIN,
        OrganisationMember.Role.MANAGER,
    }

    def has_object_permission(self, request, view, obj):
        if not request.user.is_authenticated:
            return False
        if request.user.is_staff or obj.creator_id == request.user.pk:
            return True
        return bool(
            obj.organisation_id
            and OrganisationMember.objects.filter(
                organisation_id=obj.organisation_id,
                user=request.user,
                status=OrganisationMember.Status.ACTIVE,
                role__in=self.allowed_roles,
            ).exists()
        )


class CanManageApplication(BasePermission):
    def has_object_permission(self, request, view, obj: Application):
        if not request.user.is_authenticated:
            return False
        if request.user.is_staff or obj.opportunity.creator_id == request.user.pk:
            return True
        organisation_id = obj.opportunity.organisation_id
        return bool(
            organisation_id
            and OrganisationMember.objects.filter(
                organisation_id=organisation_id,
                user=request.user,
                status=OrganisationMember.Status.ACTIVE,
                role__in=[
                    OrganisationMember.Role.OWNER,
                    OrganisationMember.Role.ADMIN,
                    OrganisationMember.Role.MANAGER,
                ],
            ).exists()
        )


class IsApplicationApplicant(BasePermission):
    def has_object_permission(self, request, view, obj: Application):
        return bool(
            request.user.is_authenticated
            and (request.user.is_staff or obj.applicant_id == request.user.pk)
        )


class IsConnectionRecipient(BasePermission):
    def has_object_permission(self, request, view, obj: Connection):
        return bool(
            request.user.is_authenticated
            and (request.user.is_staff or obj.recipient_id == request.user.pk)
        )
