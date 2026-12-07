from uuid import UUID

from django.core import signing
from django.db.models import Q
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import NotFound
from rest_framework.pagination import CursorPagination, PageNumberPagination
from rest_framework.response import Response
from rest_framework.utils.urls import replace_query_param


class StablePageNumberPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100

    def paginate_queryset(self, queryset, request, view=None):
        if not queryset.ordered:
            model_fields = {field.name for field in queryset.model._meta.concrete_fields}
            ordering = (
                ("-created_at", "-pk")
                if "created_at" in model_fields
                else ("pk",)
            )
            queryset = queryset.order_by(*ordering)
        return super().paginate_queryset(queryset, request, view=view)


class CreatedAtCursorPagination(CursorPagination):
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100
    ordering = ("-created_at", "-pk")
    cursor_salt = "bridge-africa.created-at-cursor"
    cursor_max_age = 60 * 60 * 24 * 7

    def paginate_queryset(self, queryset, request, view=None):
        self.request = request
        self.page_size = self.get_page_size(request)
        if not self.page_size:
            return None

        self.base_url = request.build_absolute_uri()
        cursor = self._decode_cursor(request)
        direction = cursor["direction"] if cursor else "next"
        queryset = queryset.order_by(*self.ordering)

        if cursor:
            created_at = cursor["created_at"]
            primary_key = cursor["pk"]
            if direction == "next":
                queryset = queryset.filter(
                    Q(created_at__lt=created_at)
                    | Q(created_at=created_at, pk__lt=primary_key)
                )
            else:
                queryset = queryset.filter(
                    Q(created_at__gt=created_at)
                    | Q(created_at=created_at, pk__gt=primary_key)
                ).order_by("created_at", "pk")

        results = list(queryset[: self.page_size + 1])
        has_more = len(results) > self.page_size
        self.page = results[: self.page_size]
        if not self.page:
            self.has_previous = False
            self.has_next = False
            return self.page
        if direction == "previous":
            self.page.reverse()

        if cursor and direction == "next":
            self.has_previous = True
            self.has_next = has_more
        elif cursor:
            self.has_previous = has_more
            self.has_next = True
        else:
            self.has_previous = False
            self.has_next = has_more

        return self.page

    def _decode_cursor(self, request):
        encoded = request.query_params.get(self.cursor_query_param)
        if not encoded:
            return None
        try:
            payload = signing.loads(
                encoded,
                salt=self.cursor_salt,
                max_age=self.cursor_max_age,
            )
            created_at = parse_datetime(payload["created_at"])
            direction = payload["direction"]
            if created_at is None or direction not in {"next", "previous"}:
                raise ValueError
            return {
                "created_at": created_at,
                "pk": UUID(payload["pk"]),
                "direction": direction,
            }
        except (
            KeyError,
            TypeError,
            ValueError,
            signing.BadSignature,
            signing.SignatureExpired,
        ):
            raise NotFound(self.invalid_cursor_message) from None

    def _cursor_link(self, instance, direction):
        token = signing.dumps(
            {
                "created_at": instance.created_at.isoformat(),
                "pk": str(instance.pk),
                "direction": direction,
            },
            salt=self.cursor_salt,
            compress=True,
        )
        return replace_query_param(self.base_url, self.cursor_query_param, token)

    def get_next_link(self):
        if not self.has_next:
            return None
        return self._cursor_link(self.page[-1], "next")

    def get_previous_link(self):
        if not self.has_previous:
            return None
        return self._cursor_link(self.page[0], "previous")

    def get_paginated_response(self, data):
        return Response(
            {
                "next": self.get_next_link(),
                "previous": self.get_previous_link(),
                "results": data,
            }
        )
