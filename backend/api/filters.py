from django_filters import rest_framework as filters

from accounts.models import Profile
from communities.models import Community
from messaging.models import Message
from opportunities.models import Opportunity
from organisations.models import Organisation


def _filter_array_overlap(queryset, name, value):
    values = [item.strip() for item in value.split(",") if item.strip()]
    if not values:
        return queryset
    return queryset.filter(**{f"{name}__overlap": values})


class ProfileFilter(filters.FilterSet):
    country_code = filters.CharFilter(lookup_expr="iexact")
    city = filters.CharFilter(lookup_expr="icontains")
    skills = filters.CharFilter(method="filter_array_overlap")
    industries = filters.CharFilter(method="filter_array_overlap")

    class Meta:
        model = Profile
        fields = ("profile_type", "visibility")

    def filter_array_overlap(self, queryset, name, value):
        return _filter_array_overlap(queryset, name, value)


class OrganisationFilter(filters.FilterSet):
    country_code = filters.CharFilter(lookup_expr="iexact")
    city = filters.CharFilter(lookup_expr="icontains")
    industry = filters.CharFilter(lookup_expr="icontains")
    countries_of_operation = filters.CharFilter(method="filter_array_overlap")

    class Meta:
        model = Organisation
        fields = ("organisation_type", "verification_status", "size_band")

    def filter_array_overlap(self, queryset, name, value):
        return _filter_array_overlap(queryset, name, value)


class OpportunityFilter(filters.FilterSet):
    city = filters.CharFilter(lookup_expr="icontains")
    industry = filters.CharFilter(lookup_expr="icontains")
    country_codes = filters.CharFilter(method="filter_country_codes")

    class Meta:
        model = Opportunity
        fields = (
            "opportunity_type",
            "location_type",
            "experience_level",
            "currency",
            "status",
        )

    def filter_country_codes(self, queryset, name, value):
        values = ",".join(
            item.strip().upper() for item in value.split(",") if item.strip()
        )
        return _filter_array_overlap(queryset, name, values)


class CommunityFilter(filters.FilterSet):
    country_code = filters.CharFilter(lookup_expr="iexact")

    class Meta:
        model = Community
        fields = ("community_type", "country_code", "organisation")


class MessageFilter(filters.FilterSet):
    conversation = filters.UUIDFilter(field_name="conversation_id")

    class Meta:
        model = Message
        fields = ("conversation",)
