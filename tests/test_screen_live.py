"""Smoke test against the real decision APIs (skipped unless a key is set). Toy state only:
no dataset text is sent."""

import os

import pytest

from villagedrift.screen.backends import BISON, GLIDE
from villagedrift.screen.client import AnswerCache, DecisionClient, SpendLedger, load_api_key

STATE = "Refund request: the purchase was 10 days ago and refunds are allowed within 30 days."
Q = {"refund": {"type": "noul", "instructions": "Does this request qualify for a refund?"}}


def has_key(env: str) -> bool:
    return bool(os.environ.get(env) or os.environ.get(f"{env}_FILE"))


@pytest.mark.live_api
@pytest.mark.parametrize(
    ("backend", "env"), [(GLIDE, "FASTINO_API_KEY"), (BISON, "OPENROUTER_API_KEY")]
)
def test_live_toy_decision(tmp_path, backend, env):
    if not has_key(env):
        pytest.skip(f"{env} not set")
    client = DecisionClient(
        backend,
        load_api_key(env),
        AnswerCache(tmp_path / "cache"),
        SpendLedger(tmp_path / "ledger.jsonl", {backend.name: 0.01}),
    )
    res = client.decide(STATE, Q, est_state_tokens=50, use_cache=False)
    assert res.answers["refund"]["noul"] > 0.5
    if backend is GLIDE:
        assert res.meta["retention"] in {"not-stored", "zero"}
    else:
        assert res.meta["served_model"] == "BaseTen"
