import uuid

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.db.models import Q


class Community(models.Model):
    class CommunityType(models.TextChoices):
        PUBLIC = "public", "Public"
        PRIVATE = "private", "Private"
        ORGANISATION = "organisation", "Organisation"
        COUNTRY = "country", "Country"
        INDUSTRY = "industry", "Industry"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        ARCHIVED = "archived", "Archived"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_communities",
    )
    organisation = models.ForeignKey(
        "organisations.Organisation",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="communities",
    )
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True)
    community_type = models.CharField(max_length=20, choices=CommunityType.choices)
    description = models.TextField(null=True, blank=True)
    country_code = models.CharField(max_length=2, null=True, blank=True)
    rules = models.TextField(null=True, blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.ACTIVE
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(country_code__isnull=True)
                    | Q(country_code__regex=r"^[A-Z]{2}$")
                ),
                name="communities_country_code_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=["community_type", "status", "-created_at"],
                name="communities_type_status_idx",
            ),
            models.Index(
                fields=["organisation", "status"],
                name="communities_org_status_idx",
            ),
            models.Index(
                fields=["country_code", "status"],
                name="communities_country_idx",
            ),
        ]

    def __str__(self):
        return self.name


class CommunityMembership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        MODERATOR = "moderator", "Moderator"
        MEMBER = "member", "Member"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        REMOVED = "removed", "Removed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    community = models.ForeignKey(
        Community, on_delete=models.CASCADE, related_name="memberships"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="community_memberships",
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    joined_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["community", "user"],
                name="communities_member_user_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "status", "-updated_at"],
                name="communities_member_user_idx",
            ),
            models.Index(
                fields=["community", "status"],
                name="communities_member_status_idx",
            ),
        ]

    def __str__(self):
        return f"{self.user} in {self.community}"


class CommunityPost(models.Model):
    class PostType(models.TextChoices):
        DISCUSSION = "discussion", "Discussion"
        UPDATE = "update", "Update"
        QUESTION = "question", "Question"
        RESOURCE = "resource", "Resource"
        ANNOUNCEMENT = "announcement", "Announcement"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        HIDDEN = "hidden", "Hidden"
        DELETED = "deleted", "Deleted"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    community = models.ForeignKey(
        Community, on_delete=models.CASCADE, related_name="posts"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="community_posts",
    )
    title = models.CharField(max_length=255, null=True, blank=True)
    body = models.TextField()
    post_type = models.CharField(max_length=20, choices=PostType.choices)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    attachment_urls = ArrayField(
        models.URLField(), blank=True, default=list
    )
    published_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["community", "-published_at"],
                condition=Q(status="published"),
                name="communities_post_published_idx",
            ),
            models.Index(
                fields=["author", "-created_at"],
                name="communities_post_author_idx",
            ),
        ]

    def __str__(self):
        return self.title or f"{self.post_type} in {self.community}"
