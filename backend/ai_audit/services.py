import re
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from ai_audit.models import AIInteraction

_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")


@transaction.atomic
def start_ai_interaction(
    *,
    feature,
    provider,
    user=None,
    session_id=None,
    model_name=None,
    input_summary=None,
    metadata=None,
    started_at=None,
):
    """Create an audit entry using a summary, never a raw prompt."""
    return AIInteraction.objects.create(
        user=user,
        session_id=session_id,
        feature=feature,
        provider=provider,
        model_name=model_name,
        input_summary=input_summary,
        metadata={} if metadata is None else metadata,
        started_at=started_at or timezone.now(),
    )


@transaction.atomic
def complete_ai_interaction(
    interaction,
    *,
    status,
    output_summary=None,
    input_token_count=None,
    output_token_count=None,
    estimated_cost=None,
    currency=None,
    latency_ms=None,
    error_code=None,
    metadata=None,
    completed_at=None,
):
    terminal_statuses = {
        AIInteraction.Status.SUCCEEDED,
        AIInteraction.Status.FAILED,
        AIInteraction.Status.BLOCKED,
    }
    if status not in terminal_statuses:
        raise ValueError("An AI interaction must complete with a terminal status.")
    if status == AIInteraction.Status.FAILED and not error_code:
        raise ValueError("Failed AI interactions require a safe error code.")
    if estimated_cost is not None and currency is None:
        raise ValueError("Currency is required when an estimated cost is provided.")
    if currency is not None and not _CURRENCY_PATTERN.fullmatch(currency):
        raise ValueError("Currency must be an uppercase ISO 4217 code.")
    if estimated_cost is not None and Decimal(str(estimated_cost)) < 0:
        raise ValueError("Estimated cost cannot be negative.")

    locked_interaction = AIInteraction.objects.select_for_update().get(
        pk=interaction.pk
    )
    if locked_interaction.status != AIInteraction.Status.PENDING:
        raise ValueError("Only pending AI interactions can be completed.")

    completed_at = completed_at or timezone.now()
    locked_interaction.status = status
    locked_interaction.output_summary = output_summary
    locked_interaction.input_token_count = input_token_count
    locked_interaction.output_token_count = output_token_count
    locked_interaction.estimated_cost = estimated_cost
    locked_interaction.currency = currency
    locked_interaction.latency_ms = (
        latency_ms
        if latency_ms is not None
        else max(
            0,
            int(
                (completed_at - locked_interaction.started_at).total_seconds()
                * 1000
            ),
        )
    )
    locked_interaction.error_code = error_code
    if metadata is not None:
        locked_interaction.metadata = metadata
    locked_interaction.completed_at = completed_at
    locked_interaction.save(
        update_fields=[
            "status",
            "output_summary",
            "input_token_count",
            "output_token_count",
            "estimated_cost",
            "currency",
            "latency_ms",
            "error_code",
            "metadata",
            "completed_at",
            "updated_at",
        ]
    )
    return locked_interaction
