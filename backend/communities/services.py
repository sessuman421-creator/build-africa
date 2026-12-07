from django.db import transaction
from django.utils import timezone

from communities.models import Community, CommunityMembership, CommunityPost


@transaction.atomic
def create_community(*, creator, **community_fields):
    community = Community.objects.create(creator=creator, **community_fields)
    CommunityMembership.objects.create(
        community=community,
        user=creator,
        role=CommunityMembership.Role.OWNER,
        status=CommunityMembership.Status.ACTIVE,
        joined_at=timezone.now(),
    )
    return community


@transaction.atomic
def join_community(*, community, user):
    locked_community = Community.objects.select_for_update().get(pk=community.pk)
    if locked_community.status != Community.Status.ACTIVE:
        raise ValueError("Only active communities can be joined.")

    membership = CommunityMembership.objects.filter(
        community=locked_community, user=user
    ).first()
    if membership is not None:
        if membership.status in (
            CommunityMembership.Status.ACTIVE,
            CommunityMembership.Status.PENDING,
        ):
            return membership
        raise ValueError("A suspended or removed membership cannot be rejoined.")

    is_private = locked_community.community_type == Community.CommunityType.PRIVATE
    status = (
        CommunityMembership.Status.PENDING
        if is_private
        else CommunityMembership.Status.ACTIVE
    )
    return CommunityMembership.objects.create(
        community=locked_community,
        user=user,
        status=status,
        joined_at=None if is_private else timezone.now(),
    )


@transaction.atomic
def approve_community_membership(membership, *, approver):
    community_id = CommunityMembership.objects.only("community_id").get(
        pk=membership.pk
    ).community_id
    community = Community.objects.select_for_update().get(pk=community_id)
    locked_membership = CommunityMembership.objects.select_for_update().get(
        pk=membership.pk
    )
    if community.status != Community.Status.ACTIVE:
        raise ValueError("Memberships cannot be approved in inactive communities.")
    if approver.pk != community.creator_id:
        is_moderator = CommunityMembership.objects.filter(
            community=community,
            user=approver,
            role__in=[
                CommunityMembership.Role.OWNER,
                CommunityMembership.Role.MODERATOR,
            ],
            status=CommunityMembership.Status.ACTIVE,
        ).exists()
        if not is_moderator:
            raise PermissionError(
                "Only a community owner or moderator can approve members."
            )
    if locked_membership.status != CommunityMembership.Status.PENDING:
        raise ValueError("Only pending memberships can be approved.")

    locked_membership.status = CommunityMembership.Status.ACTIVE
    locked_membership.joined_at = timezone.now()
    locked_membership.save(update_fields=["status", "joined_at", "updated_at"])
    return locked_membership


@transaction.atomic
def publish_community_post(post):
    locked_post = CommunityPost.objects.select_for_update().select_related(
        "community"
    ).get(pk=post.pk)
    if locked_post.status != CommunityPost.Status.DRAFT:
        raise ValueError("Only draft community posts can be published.")
    if locked_post.community.status != Community.Status.ACTIVE:
        raise ValueError("Posts can only be published in active communities.")
    is_member = CommunityMembership.objects.filter(
        community=locked_post.community,
        user=locked_post.author,
        status=CommunityMembership.Status.ACTIVE,
    ).exists()
    if locked_post.author_id != locked_post.community.creator_id and not is_member:
        raise PermissionError("The post author must be an active community member.")

    locked_post.status = CommunityPost.Status.PUBLISHED
    locked_post.published_at = timezone.now()
    locked_post.save(update_fields=["status", "published_at", "updated_at"])
    return locked_post


@transaction.atomic
def soft_delete_community_post(post, *, deleter):
    locked_post = CommunityPost.objects.select_for_update().select_related(
        "community"
    ).get(pk=post.pk)
    if locked_post.status not in (
        CommunityPost.Status.DRAFT,
        CommunityPost.Status.PUBLISHED,
        CommunityPost.Status.HIDDEN,
    ):
        raise ValueError("Only undeleted community posts can be deleted.")
    if (
        deleter.pk != locked_post.author_id
        and deleter.pk != locked_post.community.creator_id
    ):
        can_moderate = CommunityMembership.objects.filter(
            community=locked_post.community,
            user=deleter,
            role__in=[
                CommunityMembership.Role.OWNER,
                CommunityMembership.Role.MODERATOR,
            ],
            status=CommunityMembership.Status.ACTIVE,
        ).exists()
        if not can_moderate:
            raise PermissionError(
                "Only the author or a community moderator can delete posts."
            )

    locked_post.status = CommunityPost.Status.DELETED
    locked_post.deleted_at = timezone.now()
    locked_post.save(update_fields=["status", "deleted_at", "updated_at"])
    return locked_post
