from django.db import transaction
from django.utils import timezone

from organisations.models import Organisation, OrganisationMember


@transaction.atomic
def create_organisation(*, owner, **organisation_fields):
    organisation = Organisation.objects.create(
        owner=owner, **organisation_fields
    )
    OrganisationMember.objects.create(
        organisation=organisation,
        user=owner,
        invited_by=owner,
        role=OrganisationMember.Role.OWNER,
        status=OrganisationMember.Status.ACTIVE,
        joined_at=timezone.now(),
    )
    return organisation
