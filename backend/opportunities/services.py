from django.db import transaction
from django.utils import timezone

from opportunities.models import Application, Opportunity


@transaction.atomic
def publish_opportunity(opportunity):
    locked_opportunity = Opportunity.objects.select_for_update().get(
        pk=opportunity.pk
    )
    if locked_opportunity.status not in (
        Opportunity.Status.DRAFT,
        Opportunity.Status.PAUSED,
        Opportunity.Status.PUBLISHED,
    ):
        raise ValueError(
            "Only draft, paused, or published opportunities can be published."
        )

    locked_opportunity.status = Opportunity.Status.PUBLISHED
    if locked_opportunity.published_at is None:
        locked_opportunity.published_at = timezone.now()
    locked_opportunity.closed_at = None
    locked_opportunity.save(
        update_fields=["status", "published_at", "closed_at", "updated_at"]
    )
    return locked_opportunity


@transaction.atomic
def close_opportunity(opportunity):
    locked_opportunity = Opportunity.objects.select_for_update().get(
        pk=opportunity.pk
    )
    if locked_opportunity.status == Opportunity.Status.CANCELLED:
        raise ValueError("Cancelled opportunities cannot be closed.")

    locked_opportunity.status = Opportunity.Status.CLOSED
    if locked_opportunity.closed_at is None:
        locked_opportunity.closed_at = timezone.now()
    locked_opportunity.save(update_fields=["status", "closed_at", "updated_at"])
    return locked_opportunity


@transaction.atomic
def submit_application(application):
    locked_application = Application.objects.select_for_update().get(
        pk=application.pk
    )
    if locked_application.status != Application.Status.DRAFT:
        raise ValueError("Only draft applications can be submitted.")

    locked_application.status = Application.Status.SUBMITTED
    locked_application.submitted_at = timezone.now()
    locked_application.save(
        update_fields=["status", "submitted_at", "updated_at"]
    )
    return locked_application


@transaction.atomic
def review_application(application, *, reviewer, status):
    allowed_review_statuses = {
        Application.Status.UNDER_REVIEW,
        Application.Status.SHORTLISTED,
        Application.Status.ACCEPTED,
        Application.Status.REJECTED,
    }
    if status not in allowed_review_statuses:
        raise ValueError("The requested status is not a review outcome.")

    locked_application = Application.objects.select_for_update().get(
        pk=application.pk
    )
    if locked_application.status not in (
        Application.Status.SUBMITTED,
        Application.Status.UNDER_REVIEW,
        Application.Status.SHORTLISTED,
    ):
        raise ValueError("Only submitted applications can be reviewed.")
    if locked_application.submitted_at is None:
        raise ValueError(
            "An application must have a submission timestamp before review."
        )

    locked_application.status = status
    locked_application.reviewer = reviewer
    locked_application.reviewed_at = timezone.now()
    locked_application.save(
        update_fields=["status", "reviewer", "reviewed_at", "updated_at"]
    )
    return locked_application


@transaction.atomic
def withdraw_application(application):
    locked_application = Application.objects.select_for_update().get(
        pk=application.pk
    )
    if locked_application.status not in (
        Application.Status.SUBMITTED,
        Application.Status.UNDER_REVIEW,
        Application.Status.SHORTLISTED,
    ):
        raise ValueError("Only submitted applications can be withdrawn.")
    if locked_application.submitted_at is None:
        raise ValueError(
            "An application must have a submission timestamp before withdrawal."
        )

    locked_application.status = Application.Status.WITHDRAWN
    locked_application.withdrawn_at = timezone.now()
    locked_application.save(
        update_fields=["status", "withdrawn_at", "updated_at"]
    )
    return locked_application
