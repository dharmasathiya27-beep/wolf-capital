import json
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from backend.app.ai.research import (
    AIUnavailable,
    ResearchClient,
    RoleReport,
    generate_research,
    validate_report,
)
from backend.app.core.config import Settings
from backend.app.database.keys import snapshot_key
from backend.app.integrations import PriceBar, Quote, Snapshot
from backend.app.repositories.bootstrap import bootstrap
from backend.tests.memory_store import MemoryStore


def role_output(role: str) -> dict[str, object]:
    return {
        "role": role,
        "thesis": "Evidence is limited; further verification is required.",
        "findings": [
            {
                "interpretation": "The supplied price is an observation, not a valuation thesis.",
                "evidence_ids": ["price"],
            }
        ],
        "risks": ["Market losses remain possible."],
        "hypothetical_catalysts": [
            "Improving cash generation would require fresh filing evidence."
        ],
        "uncertainties": ["No private portfolio suitability assessment was supplied."],
    }


@pytest.mark.parametrize("provider", ["openai", "claude", "gemini"])
async def test_provider_adapters_validate_structured_outputs_without_live_calls(
    provider: str,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        data = json.loads(request.content)
        assert "private_portfolio_balance" not in request.content.decode()
        report = role_output("Market Scout")
        if provider == "openai":
            assert data["store"] is False and data["text"]["format"]["strict"] is True
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "output": [{"content": [{"type": "output_text", "text": json.dumps(report)}]}],
                },
            )
        if provider == "claude":
            return httpx.Response(
                200,
                json={
                    "content": [{"type": "tool_use", "name": "submit_research", "input": report}]
                },
            )
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"finishReason": "STOP", "content": {"parts": [{"text": json.dumps(report)}]}}
                ]
            },
        )

    config = Settings(
        _env_file=None,
        environment="test",
        openai_api_key=SecretStr("test-only"),
        anthropic_api_key=SecretStr("test-only"),
        gemini_api_key=SecretStr("test-only"),
        openai_model="test-model",
        claude_model="test-model",
        gemini_model="test-model",
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        report = await ResearchClient(config, http).generate(
            provider, "Market Scout", {"price": {"source": "Mock evidence"}}
        )
    assert report.role == "Market Scout" and report.risks


def test_ai_cannot_cite_unknown_evidence_or_introduce_numerical_claims() -> None:
    output = role_output("Risk Analyst")
    output["findings"] = [{"interpretation": "Invented evidence", "evidence_ids": ["nonexistent"]}]
    with pytest.raises(ValueError, match="not supplied"):
        validate_report(output, "Risk Analyst", {"price"})
    output = role_output("Risk Analyst")
    output["thesis"] = "Profits will rise 900% in 2027"
    with pytest.raises(ValueError, match="numerical"):
        validate_report(output, "Risk Analyst", {"price"})
    output = role_output("Risk Analyst")
    output["risks"] = []
    with pytest.raises(ValueError):
        validate_report(output, "Risk Analyst", {"price"})


async def test_ai_pipeline_caches_reports_and_persists_immutable_journal() -> None:
    store = MemoryStore()
    await bootstrap(store)
    now = datetime.now(UTC)
    snapshot = Snapshot(
        quote=Quote(
            price=Decimal("100.01"),
            currency="USD",
            as_of=now,
            retrieved_at=now,
            source="Mock provider (test only)",
            source_url="https://example.invalid/mock",
        ),
        history=[PriceBar(date=now.date(), close=Decimal("100.01"))],
        mode="live",
        history_basis="Mock unit test data",
    )
    await store.put(
        "market_snapshots",
        snapshot_key("msft", "1mo", "live"),
        {
            "asset_id": "msft",
            "period": "1mo",
            "mode": "live",
            "retrieved_at": now,
            "payload": snapshot.model_dump(mode="json"),
        },
    )
    await store.put(
        "screening_results",
        "live:growth:msft",
        {
            "asset_id": "msft",
            "mode": "live",
            "strategy": "growth",
            "status": "insufficient_data",
            "opportunity_score": None,
            "risk_score": None,
        },
    )
    config = Settings(
        _env_file=None,
        environment="test",
        ai_provider="openai",
        openai_api_key=SecretStr("test-only"),
        openai_model="test-model",
    )

    class FakeClient:
        calls = 0

        async def generate(
            self, provider: str, role: str, evidence: dict[str, object]
        ) -> RoleReport:
            self.calls += 1
            assert "portfolio" not in evidence
            return RoleReport.model_validate(role_output(role))

    fake = FakeClient()
    record = await generate_research(store, config, "msft", client=fake)  # type: ignore[arg-type]
    assert fake.calls == 5
    again = await generate_research(store, config, "msft", client=fake)  # type: ignore[arg-type]
    assert again["id"] == record["id"] and fake.calls == 5
    assert await store.count("decision_journal") == 1
    saved = await store.get("decision_journal", record["id"])
    assert saved and saved["price_at_analysis"] == Decimal("100.01")
    assert saved["subsequent_performance"] is None


async def test_missing_ai_credentials_fail_without_network() -> None:
    config = Settings(_env_file=None, environment="test")
    with pytest.raises(AIUnavailable):
        await ResearchClient(config).generate("openai", "Risk Analyst", {})
