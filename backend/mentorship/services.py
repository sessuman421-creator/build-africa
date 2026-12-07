from django.db import transaction
from django.utils import timezone

from mentorship.models import MentorshipRequest


@transaction.atomic
def accept_mentorship_request(mentorship_request, *, mentor):
    return _respond_to_request(
        mentorship_request,
        actor=mentor,
        expected_actor_field="mentor_id",
        status=MentorshipRequest.Status.ACCEPTED,
    )


@transaction.atomic
def decline_mentorship_request(mentorship_request, *, mentor):
    return _respond_to_request(
        mentorship_request,
        actor=mentor,
        expected_actor_field="mentor_id",
        status=MentorshipRequest.Status.DECLINED,
    )


def _respond_to_request(mentorship_request, *, actor, expected_actor_field, status):
    locked_request = MentorshipRequest.objects.select_for_update().get(
        pk=mentorship_request.pk
    )
    if getattr(locked_request, expected_actor_field) != actor.pk:
        raise PermissionError("Only the mentor can respond to a mentorship request.")
    if locked_request.status != MentorshipRequest.Status.PENDING:
        raise ValueError("Only pending mentorship requests can be answered.")

    locked_request.status = status
    locked_request.responded_at = timezone.now()
    locked_request.save(update_fields=["status", "responded_at", "updated_at"])
    return locked_request


@transaction.atomic
def activate_mentorship(mentorship_request, *, actor):
    locked_request = MentorshipRequest.objects.select_for_update().get(
        pk=mentorship_request.pk
    )
    if actor.pk not in (locked_request.mentor_id, locked_request.mentee_id):
        raise PermissionError("Only a mentorship participant can activate the request.")
    if locked_request.status != MentorshipRequest.Status.ACCEPTED:
        raise ValueError("Only accepted mentorship requests can be activated.")

    locked_request.status = MentorshipRequest.Status.ACTIVE
    locked_request.started_at = timezone.now()
    locked_request.save(update_fields=["status", "started_at", "updated_at"])
    return locked_request


@transaction.atomic
def complete_mentorship(mentorship_request, *, actor):
    locked_request = MentorshipRequest.objects.select_for_update().get(
        pk=mentorship_request.pk
    )
    if actor.pk not in (locked_request.mentor_id, locked_request.mentee_id):
        raise PermissionError("Only a mentorship participant can complete the request.")
    if locked_request.status != MentorshipRequest.Status.ACTIVE:
        raise ValueError("Only active mentorship requests can be completed.")
    if locked_request.started_at is None:
        raise ValueError("An active mentorship must have a start timestamp.")

    locked_request.status = MentorshipRequest.Status.COMPLETED
    locked_request.ended_at = timezone.now()
    locked_request.save(update_fields=["status", "ended_at", "updated_at"])
    return locked_request


@transaction.atomic
def cancel_mentorship_request(mentorship_request, *, actor):
    locked_request = MentorshipRequest.objects.select_for_update().get(
        pk=mentorship_request.pk
    )
    if actor.pk not in (locked_request.mentor_id, locked_request.mentee_id):
        raise PermissionError("Only a mentorship participant can cancel the request.")
    if locked_request.status not in (
        MentorshipRequest.Status.PENDING,
        MentorshipRequest.Status.ACCEPTED,
        MentorshipRequest.Status.ACTIVE,
    ):
        raise ValueError("Only pending, accepted, or active requests can be cancelled.")

    now = timezone.now()
    was_pending = locked_request.status == MentorshipRequest.Status.PENDING
    locked_request.status = MentorshipRequest.Status.CANCELLED
    locked_request.ended_at = now
    if was_pending:
        locked_request.responded_at = now
    locked_request.save(
        update_fields=["status", "responded_at", "ended_at", "updated_at"]
    )
    return locked_request
