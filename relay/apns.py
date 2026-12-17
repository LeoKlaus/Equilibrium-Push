import json
import logging
import time
from dataclasses import dataclass
from typing import Protocol

import httpx2
import jwt

logger = logging.getLogger("relay")

HOSTS = {
    "production": "https://api.push.apple.com",
    "sandbox": "https://api.sandbox.push.apple.com",
}

TOPIC_SUFFIXES = {
    "liveactivity": ".push-type.liveactivity",
    "widgets": ".push-type.widgets",
    "controls": ".push-type.controls",
}

PROVIDER_TOKEN_LIFETIME = 40 * 60


@dataclass(frozen=True)
class ApnsMessage:
    token: str
    environment: str
    push_type: str
    priority: int
    expiration: int
    payload: dict
    collapse_id: str | None = None


@dataclass(frozen=True)
class ApnsResult:
    status: int
    reason: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == 200

    @property
    def token_is_dead(self) -> bool:
        """The token will never work again: the activity ended, the app was removed, or the token
        belongs to the other APNs environment."""
        return self.status == 410 or (self.status == 400 and self.reason == "BadDeviceToken")


class ApnsSender(Protocol):
    async def send(self, message: ApnsMessage) -> ApnsResult: ...

    async def aclose(self) -> None: ...


class ApnsClient:
    def __init__(
        self,
        key_id: str,
        team_id: str,
        bundle_id: str,
        private_key: str,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._key_id = key_id
        self._team_id = team_id
        self._bundle_id = bundle_id
        self._private_key = private_key
        self._transport = transport
        self._clients: dict[str, httpx2.AsyncClient] = {}
        self._provider_token: str | None = None
        self._provider_token_issued = 0.0

    def _client(self, environment: str) -> httpx2.AsyncClient:
        if environment not in self._clients:
            self._clients[environment] = httpx2.AsyncClient(
                base_url=HOSTS[environment], http2=True, timeout=10.0, transport=self._transport
            )
        return self._clients[environment]

    def provider_token(self, now: float | None = None, *, refresh: bool = False) -> str | None:
        now = time.time() if now is None else now
        if refresh or self._provider_token is None or now - self._provider_token_issued > PROVIDER_TOKEN_LIFETIME:
            self._provider_token = jwt.encode(
                {"iss": self._team_id, "iat": int(now)},
                self._private_key,
                algorithm="ES256",
                headers={"kid": self._key_id},
            )
            self._provider_token_issued = now
        return self._provider_token

    async def send(self, message: ApnsMessage) -> ApnsResult:
        result = await self._post(message)
        if result.reason == "ExpiredProviderToken":
            self.provider_token(refresh=True)
            result = await self._post(message)
        return result

    async def _post(self, message: ApnsMessage) -> ApnsResult:
        headers = {
            "authorization": f"bearer {self.provider_token()}",
            "apns-push-type": message.push_type,
            "apns-topic": self._bundle_id + TOPIC_SUFFIXES[message.push_type],
            "apns-priority": str(message.priority),
            "apns-expiration": str(message.expiration),
        }
        if message.collapse_id:
            headers["apns-collapse-id"] = message.collapse_id

        try:
            response = await self._client(message.environment).post(
                f"/3/device/{message.token}",
                headers=headers,
                content=json.dumps(message.payload, separators=(",", ":")).encode(),
            )
        except httpx2.HTTPError as error:
            logger.warning(f"APNs request failed: {type(error).__name__}")
            return ApnsResult(0, type(error).__name__)

        reason = None
        if response.status_code != 200:
            try:
                reason = response.json().get("reason")
            except ValueError:
                reason = None
        return ApnsResult(response.status_code, reason)

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()
        self._clients.clear()
