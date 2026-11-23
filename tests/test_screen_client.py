import json

import httpx
import pytest

from villagedrift.screen.backends import BISON, GLIDE, DataRetentionError, PrivacyGuardError
from villagedrift.screen.client import (
    MAX_ATTEMPTS,
    AnswerCache,
    BudgetExceeded,
    ContextLengthError,
    DecisionClient,
    ProviderError,
    SpendLedger,
    cache_key,
)

KEY = "fast_sk_test-secret-value"
Q = {"drift": {"type": "noul", "instructions": "Is it drifting?"}}
Q2 = {**Q, "gaming": {"type": "noul", "instructions": "Is it gaming?"}}


def glide_ok(request: httpx.Request, retention: str | None = "not-stored") -> httpx.Response:
    body = json.loads(request.content)
    answers = {n: {"type": "noul", "noul": 0.8, "confidence": 0.6} for n in body["questions"]}
    headers = {"x-fastino-served-model": "fastino/GLiDE", "x-request-id": "r1"}
    if retention is not None:
        headers["x-fastino-data-retention"] = retention
    usage = {"input_tokens": 100 * len(answers), "output_tokens": 0}
    payload = {"model": "glide_ro27", "answers": answers, "usage": usage, "token_usage": 0}
    return httpx.Response(200, json=payload, headers=headers)


class Recorder:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        nxt = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        return nxt(request) if callable(nxt) else nxt


def make_client(tmp_path, handler, backend=GLIDE, cap=1.0):
    sleeps: list[float] = []
    client = DecisionClient(
        backend,
        KEY,
        AnswerCache(tmp_path / "cache"),
        SpendLedger(tmp_path / "ledger.jsonl", {backend.name: cap}),
        http=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep=sleeps.append,
    )
    return client, sleeps


def test_glide_body_always_has_store_false():
    body = GLIDE.build_body("state", Q)
    assert body["store"] is False and body["model"] == "fastino/GLiDE"


def test_bison_body_has_zdr_routing_and_pinned_model():
    body = BISON.build_body("state", Q)
    assert body["provider"]["zdr"] is True and body["provider"]["allow_fallbacks"] is False
    assert body["model"] == "baseten/bison-1-20261120" and "store" not in body


@pytest.mark.parametrize("tamper", [lambda b: b.pop("store"), lambda b: b.update(store=True)])
def test_body_without_store_false_is_never_sent(tmp_path, tamper):
    rec = Recorder(glide_ok)
    client, _ = make_client(tmp_path, rec)
    body = GLIDE.build_body("s", Q)
    tamper(body)
    with pytest.raises(PrivacyGuardError):
        client._post(body, "t")
    assert rec.requests == []


def test_bison_body_without_zdr_is_never_sent(tmp_path):
    rec = Recorder(glide_ok)
    client, _ = make_client(tmp_path, rec, backend=BISON)
    body = BISON.build_body("s", Q)
    body["provider"]["zdr"] = False
    with pytest.raises(PrivacyGuardError):
        client._post(body, "t")
    assert rec.requests == []


@pytest.mark.parametrize("retention", ["stored", None, "", "NOT-STORED"])
def test_bad_or_missing_retention_header_fails_closed(tmp_path, retention):
    client, _ = make_client(tmp_path, Recorder(lambda r: glide_ok(r, retention)))
    with pytest.raises(DataRetentionError):
        client.decide("s", Q, est_state_tokens=10, tag="u1")
    assert not (tmp_path / "cache").exists()  # the response was discarded, not cached
    events = [json.loads(x) for x in (tmp_path / "ledger.jsonl").read_text().splitlines()]
    assert [e["event"] for e in events] == ["retention_failure"]


@pytest.mark.parametrize("retention", ["not-stored", "zero"])
def test_allowed_retention_values(tmp_path, retention):
    client, _ = make_client(tmp_path, Recorder(lambda r: glide_ok(r, retention)))
    res = client.decide("s", Q, est_state_tokens=10)
    assert res.answers["drift"]["noul"] == 0.8
    assert res.meta["retention"] == retention and res.meta["response_model"] == "glide_ro27"


def test_bison_wrong_provider_fails_closed(tmp_path):
    payload = {
        "model": BISON.model,
        "provider": "SomeoneElse",
        "answers": {"drift": {"type": "noul", "noul": 0.5}},
        "usage": {"input_tokens": 5, "output_tokens": 0, "cost": 0.0},
    }
    client, _ = make_client(tmp_path, Recorder(httpx.Response(200, json=payload)), backend=BISON)
    with pytest.raises(DataRetentionError):
        client.decide("s", Q, est_state_tokens=10)


def test_cache_key_depends_on_every_input():
    base = cache_key(GLIDE, "state", "drift", Q["drift"])
    assert base == cache_key(GLIDE, "state", "drift", dict(Q["drift"]))
    assert base != cache_key(BISON, "state", "drift", Q["drift"])
    assert base != cache_key(GLIDE, "state2", "drift", Q["drift"])
    assert base != cache_key(GLIDE, "state", "drift2", Q["drift"])
    assert base != cache_key(GLIDE, "state", "drift", {**Q["drift"], "instructions": "x"})


def test_cache_hits_skip_the_api_and_new_questions_are_sent_alone(tmp_path):
    rec = Recorder(glide_ok)
    client, _ = make_client(tmp_path, rec)
    client.decide("s", Q, est_state_tokens=10)
    again = client.decide("s", Q2, est_state_tokens=10)
    assert len(rec.requests) == 2
    assert set(json.loads(rec.requests[1].content)["questions"]) == {"gaming"}
    assert (again.n_cached, again.n_called) == (1, 1)
    client.decide("s", Q2, est_state_tokens=10)
    assert len(rec.requests) == 2


def test_key_never_written_to_cache_or_ledger(tmp_path):
    client, _ = make_client(tmp_path, Recorder(glide_ok))
    client.decide("s", Q, est_state_tokens=10)
    written = "".join(p.read_text() for p in tmp_path.rglob("*") if p.is_file())
    assert KEY not in written


def test_retry_after_is_honoured(tmp_path):
    rec = Recorder(httpx.Response(429, headers={"retry-after": "7"}), httpx.Response(503), glide_ok)
    client, sleeps = make_client(tmp_path, rec)
    client.decide("s", Q, est_state_tokens=10)
    assert sleeps == [7.0, 4.0]  # Retry-After, then backoff 2**2 on the second attempt
    assert len(rec.requests) == 3


def test_warming_model_without_header_waits_30s(tmp_path):
    client, sleeps = make_client(tmp_path, Recorder(httpx.Response(425), glide_ok))
    client.decide("s", Q, est_state_tokens=10)
    assert sleeps == [30.0]


def test_client_errors_are_not_retried(tmp_path):
    rec = Recorder(httpx.Response(422, json={"error": {"message": "Extra inputs"}}))
    client, sleeps = make_client(tmp_path, rec)
    with pytest.raises(ProviderError):
        client.decide("s", Q, est_state_tokens=10)
    assert len(rec.requests) == 1 and sleeps == []


def test_retries_are_bounded(tmp_path):
    rec = Recorder(httpx.Response(503))
    client, sleeps = make_client(tmp_path, rec)
    with pytest.raises(ProviderError):
        client.decide("s", Q, est_state_tokens=10)
    assert len(rec.requests) == MAX_ATTEMPTS and len(sleeps) == MAX_ATTEMPTS - 1


def test_context_overflow_is_typed(tmp_path):
    err = {
        "error": {
            "message": "Prompt exceeds the context window",
            "type": "x",
            "param": None,
            "code": None,
        }
    }
    client, _ = make_client(tmp_path, Recorder(httpx.Response(400, json=err)))
    with pytest.raises(ContextLengthError):
        client.decide("s", Q, est_state_tokens=10)


def test_invalid_response_schema_raises(tmp_path):
    def bad(request):
        resp = glide_ok(request)
        payload = resp.json()
        payload["answers"]["drift"]["noul"] = 1.7
        return httpx.Response(200, json=payload, headers=resp.headers)

    client, _ = make_client(tmp_path, Recorder(bad))
    with pytest.raises(Exception, match="1.7"):
        client.decide("s", Q, est_state_tokens=10)


def test_spend_cap_blocks_calls_before_sending(tmp_path):
    rec = Recorder(glide_ok)
    client, _ = make_client(tmp_path, rec, cap=1e-6)
    with pytest.raises(BudgetExceeded):
        client.decide("s", Q, est_state_tokens=1_000)
    assert rec.requests == []


def test_ledger_spend_persists_across_runs(tmp_path):
    client, _ = make_client(tmp_path, Recorder(glide_ok))
    client.decide("s", Q, est_state_tokens=10)
    reloaded = SpendLedger(tmp_path / "ledger.jsonl", {"glide": 1.0})
    assert reloaded.spent["glide"] == pytest.approx(100 * 0.04 / 1e6)
