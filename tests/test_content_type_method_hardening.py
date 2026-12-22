"""Security regression tests for API content-type and HTTP method handling.

These tests use a minimal ASGI app so they do not require database or Redis
services. They lock down two request-smuggling classes:

- body-bearing methods must declare an exact, supported media type;
- method override headers must not change the method the router observes.
"""

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.middleware.content_type import ContentTypeMiddleware


async def echo(request):
    body = await request.body()
    return JSONResponse({"method": request.method, "received": len(body)})


@pytest.fixture
def client():
    app = Starlette(
        routes=[
            Route("/echo", echo, methods=["POST", "PUT", "PATCH"]),
            Route("/read-only", echo, methods=["GET"]),
        ]
    )
    app.add_middleware(ContentTypeMiddleware)
    return TestClient(app)


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH"])
def test_body_methods_reject_wrong_media_type(client, method):
    response = client.request(
        method,
        "/echo",
        content=b"hello",
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 415
    assert response.json()["status"] == 415
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["correlation_id"] == response.headers["x-correlation-id"]


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH"])
def test_body_methods_accept_json_and_structured_json_suffix(client, method):
    for content_type in ("application/json", "application/problem+json"):
        response = client.request(
            method,
            "/echo",
            content=b"{}",
            headers={"Content-Type": f"{content_type}; charset=utf-8"},
        )
        assert response.status_code == 200
        assert response.json()["method"] == method


def test_json_prefix_spoof_is_rejected(client):
    response = client.post(
        "/echo",
        content=b"{}",
        headers={"Content-Type": "application/json-evil"},
    )
    assert response.status_code == 415


def test_get_with_body_is_not_subject_to_content_type_check(client):
    response = client.get(
        "/read-only",
        content=b"ignored",
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 200


def test_method_override_header_does_not_change_routed_method(client):
    response = client.post(
        "/echo",
        content=b"{}",
        headers={"Content-Type": "application/json", "X-HTTP-Method-Override": "DELETE"},
    )
    assert response.status_code == 200
    assert response.json()["method"] == "POST"


def test_method_override_header_cannot_reach_read_only_route(client):
    response = client.get(
        "/read-only",
        headers={"X-HTTP-Method-Override": "POST", "Content-Type": "application/json"},
    )
    assert response.status_code == 200
    assert response.json()["method"] == "GET"


def test_unsupported_method_returns_405(client):
    response = client.delete(
        "/echo",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 405
