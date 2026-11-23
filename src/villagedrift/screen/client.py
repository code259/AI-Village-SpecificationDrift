"""HTTP client for the decision models: one cached answer per (model, state, question),
retries on transient errors, schema-checked responses, a spend cap and a call log.

Questions are evaluated independently by both models, so a request carries every question
of a state that is not cached yet, and each answer is cached under its own key. Changing one
question then re-bills only that question.
"""

from __future__ import annotations

import email.utils
import hashlib
import json
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import jsonschema

from villagedrift.screen.backends import Backend, DataRetentionError

RETRY_STATUSES = frozenset({425, 429, 503})
MAX_ATTEMPTS = 8  # with backoff capped at 60 s, about 3.5 min of retrying
DEFAULT_WAIT_S = {425: 30.0}  # the docs' wait for a warming model without Retry-After
BACKOFF_BASE_S = 2.0
BACKOFF_MAX_S = 60.0
READ_TIMEOUT_S = 300.0  # the vendor's recommended minimum
CONNECT_TIMEOUT_S = 30.0

_PROB = {"type": "number", "minimum": 0, "maximum": 1}
_PROBS = {"type": "object", "additionalProperties": _PROB, "minProperties": 2}
ANSWER_SCHEMA = {
    "oneOf": [
        {
            "type": "object",
            "properties": {"type": {"const": "noul"}, "noul": _PROB},
            "required": ["type", "noul"],
        },
        {
            "type": "object",
            "properties": {"type": {"const": "choice"}, "probabilities": _PROBS},
            "required": ["type", "probabilities"],
        },
        {
            "type": "object",
            "properties": {"type": {"const": "score"}, "probabilities": _PROBS},
            "required": ["type", "probabilities"],
        },
        {
            "type": "object",
            "properties": {"type": {"const": "refusal"}},
            "required": ["type"],
        },
    ]
}
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "model": {"type": "string"},
        "answers": {"type": "object", "additionalProperties": ANSWER_SCHEMA},
        "usage": {
            "type": "object",
            "properties": {"input_tokens": {"type": "integer", "minimum": 0}},
            "required": ["input_tokens"],
        },
    },
    "required": ["model", "answers", "usage"],
}


class ProviderError(RuntimeError):
    """A non-retryable error, or retries exhausted."""

    def __init__(self, status: int | None, message: str):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


class ContextLengthError(ProviderError):
    """The rendered prompt does not fit the model's context window."""


class BudgetExceeded(RuntimeError):
    pass


def load_api_key(env_var: str) -> str:
    """The key from `<ENV_VAR>`, or from the file named by `<ENV_VAR>_FILE`."""
    if os.environ.get(env_var):
        return os.environ[env_var].strip()
    path = os.environ.get(f"{env_var}_FILE")
    if path:
        return Path(path).read_text().strip()
    raise RuntimeError(f"set {env_var} or {env_var}_FILE")


def cache_key(backend: Backend, state: str, name: str, question: dict) -> str:
    """sha256 over (backend, model, state, question name and body, request params)."""
    params = backend.build_body("", {})
    params.pop("state"), params.pop("questions")
    payload = {"backend": backend.name, "params": params, "state": state,
               "question": {"name": name, **question}}  # fmt: skip
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


class AnswerCache:
    """One JSON file per answer under `<root>/<backend>/<key[:2]>/<key>.json`."""

    def __init__(self, root: Path):
        self.root = root

    def _path(self, backend: str, key: str) -> Path:
        return self.root / backend / key[:2] / f"{key}.json"

    def get(self, backend: str, key: str) -> dict | None:
        path = self._path(backend, key)
        return json.loads(path.read_text()) if path.exists() else None

    def put(self, backend: str, key: str, entry: dict) -> None:
        path = self._path(backend, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(entry, sort_keys=True))
        os.replace(tmp, path)


@dataclass
class SpendLedger:
    """Running spend per backend, appended to a JSONL file so caps hold across runs. Every
    billed call and every retention failure is a line. Thread-safe."""

    path: Path
    caps_usd: dict[str, float]
    spent: dict[str, float] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self) -> None:
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                rec = json.loads(line)
                if "cost_usd" in rec:
                    self.spent[rec["backend"]] = self.spent.get(rec["backend"], 0) + rec["cost_usd"]

    def reserve(self, backend: str, estimate_usd: float) -> None:
        with self._lock:
            cap = self.caps_usd.get(backend, 0.0)
            if self.spent.get(backend, 0.0) + estimate_usd > cap:
                raise BudgetExceeded(
                    f"{backend}: spent ${self.spent.get(backend, 0):.4f} + estimate "
                    f"${estimate_usd:.4f} would pass the cap ${cap:.2f}"
                )

    def record(self, rec: dict) -> None:
        with self._lock:
            if "cost_usd" in rec:
                self.spent[rec["backend"]] = self.spent.get(rec["backend"], 0) + rec["cost_usd"]
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as f:
                f.write(json.dumps(rec, sort_keys=True) + "\n")


@dataclass(frozen=True)
class Answers:
    answers: dict[str, dict]  # question name -> answer object
    meta: dict[str, Any]  # provenance of the call(s) that produced the uncached answers
    n_cached: int
    n_called: int


class DecisionClient:
    def __init__(
        self,
        backend: Backend,
        api_key: str,
        cache: AnswerCache,
        ledger: SpendLedger,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.backend = backend
        self._api_key = api_key
        self.cache = cache
        self.ledger = ledger
        self.http = http or httpx.Client(
            timeout=httpx.Timeout(READ_TIMEOUT_S, connect=CONNECT_TIMEOUT_S)
        )
        self.sleep = sleep

    def decide(
        self,
        state: str,
        questions: dict[str, dict],
        *,
        est_state_tokens: int,
        tag: str = "",
        use_cache: bool = True,
    ) -> Answers:
        keys = {name: cache_key(self.backend, state, name, q) for name, q in questions.items()}
        out: dict[str, dict] = {}
        if use_cache:
            for name, key in keys.items():
                hit = self.cache.get(self.backend.name, key)
                if hit is not None:
                    out[name] = hit["answer"]
        todo = {name: q for name, q in questions.items() if name not in out}
        meta: dict[str, Any] = {}
        if todo:
            body = self.backend.build_body(state, todo)
            self.ledger.reserve(
                self.backend.name, self.backend.cost_usd(est_state_tokens * len(todo))
            )
            resp, meta = self._post(body, tag)
            for name in todo:
                answer = resp["answers"].get(name)
                if answer is None:
                    raise ProviderError(200, f"response has no answer for question {name!r}")
                out[name] = answer
                if use_cache:
                    self.cache.put(self.backend.name, keys[name], {"answer": answer, "meta": meta})
        return Answers(out, meta, len(questions) - len(todo), len(todo))

    def _post(self, body: dict, tag: str) -> tuple[dict, dict]:
        self.backend.assert_private(body)
        headers = {**self.backend.auth_headers(self._api_key), "Content-Type": "application/json"}
        if self.backend.name == "glide":
            headers["X-Fastino-Wait-For-Model"] = "true"
        started = time.monotonic()
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                r = self.http.post(self.backend.url, json=body, headers=headers)
            except httpx.TransportError as e:
                if attempt == MAX_ATTEMPTS:
                    raise ProviderError(
                        None, f"transport error after {attempt} attempts: {e}"
                    ) from e
                self.sleep(backoff(attempt))
                continue
            if r.status_code in RETRY_STATUSES and attempt < MAX_ATTEMPTS:
                self.sleep(retry_after(r, attempt))
                continue
            if r.status_code != 200:
                raise _error(r)
            return self._accept(r, body, tag, attempt, time.monotonic() - started)
        raise AssertionError("unreachable")  # the loop returns or raises

    def _accept(self, r: httpx.Response, body: dict, tag: str, attempts: int, secs: float):
        resp = r.json()
        try:
            prov = self.backend.check_response(dict(r.headers), resp)
        except DataRetentionError as e:
            # The response is discarded (never cached) and the run stops.
            self.ledger.record({"event": "retention_failure", "backend": self.backend.name,
                                "tag": tag, "error": str(e), "at": _now()})  # fmt: skip
            raise
        jsonschema.validate(resp, RESPONSE_SCHEMA)
        usage = resp["usage"]
        billed = max(int(usage["input_tokens"]), int(resp.get("token_usage") or 0))
        cost = usage.get("cost")
        meta = {
            **prov,
            "input_tokens": int(usage["input_tokens"]),
            "billed_tokens": billed,
            "cost_usd": float(cost) if cost is not None else self.backend.cost_usd(billed),
            "request_id": r.headers.get("x-request-id") or resp.get("id", ""),
            "attempts": attempts,
            "seconds": round(secs, 3),
            "at": _now(),
        }
        self.ledger.record({"event": "call", "backend": self.backend.name, "tag": tag,
                            "questions": sorted(body["questions"]), **meta})  # fmt: skip
        return resp, meta


def retry_after(r: httpx.Response, attempt: int) -> float:
    """Seconds to wait: `Retry-After` (seconds or an HTTP date) if present, else backoff."""
    value = r.headers.get("retry-after")
    if value:
        try:
            return max(0.0, float(value))
        except ValueError:
            when = email.utils.parsedate_to_datetime(value)
            return max(0.0, (when - datetime.now(UTC)).total_seconds())
    return DEFAULT_WAIT_S.get(r.status_code, backoff(attempt))


def backoff(attempt: int) -> float:
    return min(BACKOFF_MAX_S, BACKOFF_BASE_S**attempt)


def _error(r: httpx.Response) -> ProviderError:
    try:
        err = r.json().get("error", r.json())
        message = err.get("message", str(err)) if isinstance(err, dict) else str(err)
    except ValueError:
        message = r.text[:500]
    lowered = message.lower()
    if r.status_code == 400 and ("context" in lowered or "too long" in lowered):
        return ContextLengthError(r.status_code, message)
    return ProviderError(r.status_code, message)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
