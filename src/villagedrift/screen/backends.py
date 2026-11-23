"""Decision-model backends. Each one builds the only request body its client can send, with
the data-protection settings fixed inside it, and checks every response before it is used.

- GLiDE (Fastino): `store: false` on every request; the `X-Fastino-Data-Retention` response
  header must be `not-stored` or `zero`, otherwise the call fails closed.
- Bison 1 (OpenRouter): ZDR-only routing to the pinned BaseTen endpoint, no fallbacks; the
  response must name that provider and the pinned model.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

FASTINO_URL = "https://api.fastino.ai/v1/systemone"
OPENROUTER_URL = "https://openrouter.ai/api/v1/systemone"
GLIDE_MODEL = "fastino/GLiDE"
BISON_MODEL = "baseten/bison-1-20261120"
ALLOWED_RETENTION = frozenset({"not-stored", "zero"})
RETENTION_HEADER = "x-fastino-data-retention"
SERVED_MODEL_HEADER = "x-fastino-served-model"
OPENROUTER_PROVIDER = "BaseTen"
# OpenRouter provider preferences: ZDR endpoints only, no data collection, no fallback.
ZDR_ROUTING: dict[str, Any] = {
    "zdr": True,
    "data_collection": "deny",
    "only": ["baseten"],
    "allow_fallbacks": False,
}


class DataRetentionError(RuntimeError):
    """The provider did not confirm that the request was kept out of storage."""


class PrivacyGuardError(RuntimeError):
    """A request body without the backend's data-protection settings reached the sender."""


@dataclass(frozen=True)
class Backend:
    """One decision model behind one HTTP endpoint."""

    name: str
    url: str
    model: str
    usd_per_mtok: float  # input tokens; output is free on both
    context_tokens: int  # per rendered question (state + one question)

    def build_body(self, state: str, questions: dict[str, dict]) -> dict[str, Any]:
        body: dict[str, Any] = {"model": self.model, "state": state, "questions": questions}
        if self.name == "glide":
            body["store"] = False
        else:
            body["provider"] = dict(ZDR_ROUTING)
        return body

    def assert_private(self, body: dict[str, Any]) -> None:
        """Refuse to send a body that lacks this backend's data-protection settings."""
        ok = (
            body.get("store") is False
            if self.name == "glide"
            else body.get("provider") == ZDR_ROUTING
        )
        if not ok or body.get("model") != self.model:
            raise PrivacyGuardError(f"{self.name}: request body lacks its privacy settings")

    def auth_headers(self, api_key: str) -> dict[str, str]:
        if self.name == "glide":
            return {"X-API-Key": api_key}
        return {"Authorization": f"Bearer {api_key}"}

    def check_response(self, headers: dict[str, str], body: dict[str, Any]) -> dict[str, str]:
        """Fail closed on anything that does not confirm private handling. Returns the
        provenance fields logged with every call."""
        if self.name == "glide":
            retention = headers.get(RETENTION_HEADER)
            if retention not in ALLOWED_RETENTION:
                raise DataRetentionError(
                    f"X-Fastino-Data-Retention is {retention!r}, not one of "
                    f"{sorted(ALLOWED_RETENTION)}: stopping"
                )
            return {
                "retention": retention,
                "served_model": headers.get(SERVED_MODEL_HEADER, ""),
                "response_model": str(body.get("model", "")),
            }
        provider = body.get("provider")
        if provider != OPENROUTER_PROVIDER or body.get("model") != self.model:
            raise DataRetentionError(
                f"OpenRouter served {body.get('model')!r} via {provider!r}, not the pinned "
                f"{self.model!r} via {OPENROUTER_PROVIDER!r} under ZDR routing: stopping"
            )
        return {
            "retention": "zdr-routing",
            "served_model": str(provider),
            "response_model": str(body.get("model", "")),
        }

    def cost_usd(self, billed_tokens: int) -> float:
        return billed_tokens * self.usd_per_mtok / 1e6


GLIDE = Backend("glide", FASTINO_URL, GLIDE_MODEL, usd_per_mtok=0.04, context_tokens=65_536)
BISON = Backend("bison", OPENROUTER_URL, BISON_MODEL, usd_per_mtok=0.10, context_tokens=32_768)
BACKENDS = {b.name: b for b in (GLIDE, BISON)}
