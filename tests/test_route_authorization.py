"""Every state-changing route, and every route addressing one object, needs a user."""

from fastapi.routing import APIRoute

from app.api.v1.router import api_router
from app.core.security import get_current_user, get_current_user_or_service

# Public by design: credential exchange, or authenticated by token / HMAC inside the handler.
PUBLIC_MUTATIONS = {"register", "login", "refresh", "logout", "provider_callback"}


def _requires_auth(dependant) -> bool:
    if dependant.call in (get_current_user, get_current_user_or_service):
        return True
    return any(_requires_auth(child) for child in dependant.dependencies)


def _routes():
    return [route for route in api_router.routes if isinstance(route, APIRoute)]


def test_mutating_routes_require_authentication():
    missing = [
        route.path
        for route in _routes()
        if route.methods - {"GET", "HEAD", "OPTIONS"}
        and route.name not in PUBLIC_MUTATIONS
        and not _requires_auth(route.dependant)
    ]
    assert missing == []


def test_object_routes_require_authentication():
    """Broken object-level authorization: no outage, payment or wallet is readable anonymously."""
    missing = [
        route.path
        for route in _routes()
        if route.path.startswith(("/outages/{", "/payments/{", "/wallets/{")) and not _requires_auth(route.dependant)
    ]
    assert missing == []
