"""Top-level URL routes. Paths mirror the FastAPI router prefixes."""
from django.urls import path

from .views import (
    auth_views,
    chat,
    compare,
    concepts,
    geography,
    health,
    intent_overview,
    signals,
    taxonomy,
    users,
)

urlpatterns = [
    # Health
    path("health", health.health),
    path("api/health", health.api_health_detail),
    path("api/features", health.features),

    # Auth (BFF OAuth)
    path("auth/login/<str:provider>", auth_views.login),
    path("auth/callback/<str:provider>", auth_views.callback),
    path("auth/logout", auth_views.logout),
    path("auth/session", auth_views.session_view),

    # Users
    path("api/me", users.current_user),
    path("admin/users", users.users_collection),

    # Signals
    path("api/signals", signals.api_signals),

    # Taxonomy
    path("api/taxonomy", taxonomy.api_taxonomy),

    # Intent overview
    path("api/search-volume-annual", intent_overview.api_search_volume_annual),
    path("api/search-volume-monthly", intent_overview.api_search_volume_monthly),
    path("api/brand-share", intent_overview.api_brand_share),
    path("api/market-share", intent_overview.api_market_share),

    # Compare (materialized views)
    path("api/platform-pulse", compare.api_platform_pulse),
    path("api/brand-market-matrix", compare.api_brand_market_matrix),
    path("api/brand-platform-matrix", compare.api_brand_platform_matrix),
    path("api/intent-funnel", compare.api_intent_funnel),
    path("api/signal-momentum", compare.api_signal_momentum),
    path("api/category-intent", compare.api_category_intent),

    # Geography
    path("api/country-signals", geography.api_country_signals),

    # # Concepts TODO
    # path("api/concepts/template", concepts.concepts_template),
    # path("api/concepts/upload", concepts.concepts_upload),

    # # Chat TODO
    # path("api/chat", chat.api_chat),
]
