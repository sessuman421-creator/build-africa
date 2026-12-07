import uuid

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.contrib.postgres.indexes import GinIndex
from django.db.models import Q


class MentorshipProfile(models.Model):
    class RoleType(models.TextChoices):
        MENTOR = "mentor", "Mentor"
        MENTEE = "mentee", "Mentee"
        BOTH = "both", "Both"

    class AvailabilityStatus(models.TextChoices):
        AVAILABLE = "available", "Available"
        LIMITED = "limited", "Limited"
        UNAVAILABLE = "unavailable", "Unavailable"

    class SessionFormat(models.TextChoices):
        VIRTUAL = "virtual", "Virtual"
        IN_PERSON = "in_person", "In person"
        BOTH = "both", "Both"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="mentorship_profile",
    )
    role_type = models.CharField(max_length=10, choices=RoleType.choices)
    headline = models.CharField(max_length=255)
    bio = models.TextField(null=True, blank=True)
    expertise_areas = ArrayField(
        models.CharField(max_length=100), blank=True, default=list
    )
    industries = ArrayField(
        models.CharField(max_length=100), blank=True, default=list
    )
    country_codes = ArrayField(
        models.CharField(max_length=2), blank=True, default=list
    )
    languages = ArrayField(
        models.CharField(max_length=10), blank=True, default=list
    )
    availability_status = models.CharField(
        max_length=20,
        choices=AvailabilityStatus.choices,
        default=AvailabilityStatus.AVAILABLE,
    )
    max_mentees = models.PositiveSmallIntegerField(null=True, blank=True)
    session_format = models.CharField(
        max_length=10, choices=SessionFormat.choices, default=SessionFormat.VIRTUAL
    )
    is_published = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["role_type", "availability_status"],
                condition=Q(is_published=True),
                name="mentor_profile_disc_idx",
            ),
            GinIndex(fields=["expertise_areas"], name="mentorship_expertise_gin"),
            GinIndex(fields=["industries"], name="mentorship_industry_gin"),
            GinIndex(fields=["country_codes"], name="mentorship_country_gin"),
        ]

    def __str__(self):
        return f"{self.user} mentorship profile"


class MentorshipRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        ACTIVE = "active", "Active"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    mentee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_mentorship_requests",
    )
    mentor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_mentorship_requests",
    )
    mentorship_profile = models.ForeignKey(
        MentorshipProfile,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="requests",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    message = models.TextField(null=True, blank=True)
    goals = models.JSONField(default=dict, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(mentee=models.F("mentor")),
                name="mentorship_request_not_self",
            ),
            models.UniqueConstraint(
                fields=["mentor", "mentee"],
                condition=Q(status__in=["pending", "active"]),
                name="mentorship_active_pair_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=["mentee", "status", "-requested_at"],
                name="mentorship_request_sent_idx",
            ),
            models.Index(
                fields=["mentor", "status", "-requested_at"],
                name="mentorship_request_inbox_idx",
            ),
        ]

    def __str__(self):
        return f"{self.mentee} to {self.mentor} ({self.status})"
