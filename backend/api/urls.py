from django.urls import include, path
from rest_framework.routers import DefaultRouter

from api.auth_views import (
    AuthTokenRefreshView,
    CurrentUserView,
    LoginView,
    LogoutView,
    RegisterView,
    SocialLinkView,
    SocialSignInView,
)
from api.views import (
    AIInteractionViewSet,
    ApplicationViewSet,
    CommunityMembershipViewSet,
    CommunityPostViewSet,
    CommunityViewSet,
    ConnectionViewSet,
    ConversationParticipantViewSet,
    ConversationViewSet,
    ExternalAuthProviderViewSet,
    HealthCheckView,
    MentorshipProfileViewSet,
    MentorshipRequestViewSet,
    MessageViewSet,
    NotificationViewSet,
    OpportunityViewSet,
    OrganisationMemberViewSet,
    OrganisationViewSet,
    ProfileViewSet,
    UserViewSet,
)

app_name = "api"

router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register(
    "external-auth-providers",
    ExternalAuthProviderViewSet,
    basename="external-auth-provider",
)
router.register("profiles", ProfileViewSet, basename="profile")
router.register("organisations", OrganisationViewSet, basename="organisation")
router.register(
    "organisation-memberships",
    OrganisationMemberViewSet,
    basename="organisation-membership",
)
router.register("opportunities", OpportunityViewSet, basename="opportunity")
router.register("applications", ApplicationViewSet, basename="application")
router.register("connections", ConnectionViewSet, basename="connection")
router.register("conversations", ConversationViewSet, basename="conversation")
router.register(
    "conversation-participants",
    ConversationParticipantViewSet,
    basename="conversation-participant",
)
router.register("messages", MessageViewSet, basename="message")
router.register("communities", CommunityViewSet, basename="community")
router.register(
    "community-memberships",
    CommunityMembershipViewSet,
    basename="community-membership",
)
router.register("community-posts", CommunityPostViewSet, basename="community-post")
router.register(
    "mentorship-profiles",
    MentorshipProfileViewSet,
    basename="mentorship-profile",
)
router.register(
    "mentorship-requests",
    MentorshipRequestViewSet,
    basename="mentorship-request",
)
router.register("notifications", NotificationViewSet, basename="notification")
router.register("ai-interactions", AIInteractionViewSet, basename="ai-interaction")

urlpatterns = [
    path("health/", HealthCheckView.as_view(), name="health"),
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/token/refresh/", AuthTokenRefreshView.as_view(), name="auth-token-refresh"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/me/", CurrentUserView.as_view(), name="auth-me"),
    path(
        "auth/social/<str:provider>/",
        SocialSignInView.as_view(),
        name="auth-social-sign-in",
    ),
    path(
        "auth/social/<str:provider>/link/",
        SocialLinkView.as_view(),
        name="auth-social-link",
    ),
    path("", include(router.urls)),
]
