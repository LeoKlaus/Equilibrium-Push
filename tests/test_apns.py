import json

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from relay.apns import PROVIDER_TOKEN_LIFETIME, ApnsClient, ApnsMessage, ApnsResult

KEY = ec.generate_private_key(ec.SECP256R1())
PRIVATE_PEM = KEY.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
).decode()
PUBLIC_PEM = KEY.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

MESSAGE = ApnsMessage(
    token="ab" * 32,
    environment="sandbox",
    push_type="liveactivity",
    priority=5,
    expiration=0,
    payload={"aps": {"event": "update"}},
    collapse_id="scene",
)


def client_for(handler) -> ApnsClient:
    return ApnsClient("KEYID", "TEAMID", "me.example.app", PRIVATE_PEM, transport=httpx2.MockTransport(handler))


async def test_request_shape():
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200)

    result = await client_for(handler).send(MESSAGE)

    request = seen[0]
    assert result == ApnsResult(200)
    assert str(request.url) == "https://api.sandbox.push.apple.com/3/device/" + "ab" * 32
    assert request.headers["apns-push-type"] == "liveactivity"
    assert request.headers["apns-topic"] == "me.example.app.push-type.liveactivity"
    assert request.headers["apns-priority"] == "5"
    assert request.headers["apns-expiration"] == "0"
    assert request.headers["apns-collapse-id"] == "scene"
    assert json.loads(request.content) == {"aps": {"event": "update"}}


async def test_widget_topic_and_production_host():
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200)

    message = ApnsMessage("cd" * 32, "production", "widgets", 5, 0, {"aps": {"content-changed": True}})
    await client_for(handler).send(message)

    assert seen[0].url.host == "api.push.apple.com"
    assert seen[0].headers["apns-topic"] == "me.example.app.push-type.widgets"
    assert "apns-collapse-id" not in seen[0].headers


def test_provider_token_claims():
    token = client_for(lambda request: httpx2.Response(200)).provider_token(now=1000)

    assert jwt.get_unverified_header(token)["kid"] == "KEYID"
    claims = jwt.decode(token, PUBLIC_PEM, algorithms=["ES256"], options={"verify_iat": False})
    assert claims == {"iss": "TEAMID", "iat": 1000}


def test_provider_token_is_reused_until_it_gets_old():
    client = client_for(lambda request: httpx2.Response(200))
    first = client.provider_token(now=1000)
    assert client.provider_token(now=1000 + PROVIDER_TOKEN_LIFETIME - 1) == first
    assert client.provider_token(now=1000 + PROVIDER_TOKEN_LIFETIME + 1) != first


async def test_an_expired_provider_token_is_renewed_and_the_push_retried():
    tokens: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        tokens.append(request.headers["authorization"])
        if len(tokens) == 1:
            return httpx2.Response(403, json={"reason": "ExpiredProviderToken"})
        return httpx2.Response(200)

    client = client_for(handler)
    client._provider_token_issued = 0
    result = await client.send(MESSAGE)

    assert result == ApnsResult(200)
    assert len(tokens) == 2
    assert tokens[0] != tokens[1]


@pytest.mark.parametrize(
    ("status", "reason", "dead"),
    [
        (410, "Unregistered", True),
        (400, "BadDeviceToken", True),
        (400, "BadTopic", False),
        (403, "InvalidProviderToken", False),
        (429, "TooManyRequests", False),
        (200, None, False),
    ],
)
async def test_results(status, reason, dead):
    body = {"reason": reason} if reason else None
    result = await client_for(lambda request: httpx2.Response(status, json=body)).send(MESSAGE)

    assert result == ApnsResult(status, reason)
    assert result.token_is_dead is dead


async def test_an_answer_without_json_has_no_reason():
    result = await client_for(lambda request: httpx2.Response(502, text="bad gateway")).send(MESSAGE)
    assert result == ApnsResult(502, None)


async def test_network_errors_are_reported_not_raised():
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down")

    result = await client_for(handler).send(MESSAGE)

    assert result.status == 0
    assert not result.ok
    assert not result.token_is_dead
