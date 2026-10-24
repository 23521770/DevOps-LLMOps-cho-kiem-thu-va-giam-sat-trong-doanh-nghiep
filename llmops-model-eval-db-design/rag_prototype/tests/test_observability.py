import json
from types import SimpleNamespace

import pytest

from rag_prototype.observability import Telemetry


def test_price_table_requires_both_non_negative_rates_and_a_model():
    assert Telemetry._load_prices("{}") == {}
    assert Telemetry._load_prices("") == {}
    assert Telemetry._load_prices(json.dumps({
        "model-a": {
            "input": 1.5,
            "output": 3.0,
            "source": "https://pricing.example/model-a",
            "as_of": "2026-10-22",
        }
    })) == {
        "model-a": {
            "input": 1.5,
            "output": 3.0,
            "source": "https://pricing.example/model-a",
            "as_of": "2026-10-22",
        }
    }
    with pytest.raises(ValueError):
        Telemetry._load_prices('{"model-a":{"input":1}}')
    with pytest.raises(ValueError):
        Telemetry._load_prices(json.dumps({
            "model-a": {
                "input": -1,
                "output": 0,
                "source": "verified source",
                "as_of": "2026-10-22",
            }
        }))


def test_metrics_calculate_only_known_token_cost(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "staging")
    monkeypatch.setenv("RAG_TRAFFIC_CLASS", "evaluation")
    monkeypatch.setenv("OTEL_TRACES_SAMPLER_ARG", "0")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "http://127.0.0.1:1/v1/traces")
    monkeypatch.setenv("LLM_PRICING_USD_PER_1M_TOKENS_JSON", json.dumps({
        "model-a": {
            "input": 2.0,
            "output": 4.0,
            "source": "https://pricing.example/model-a",
            "as_of": "2026-10-22",
        }
    }))
    telemetry = Telemetry()
    pipeline = SimpleNamespace(
        cfg=SimpleNamespace(llm_provider="bedrock"),
        _model_version=lambda: "model-a",
    )
    try:
        with telemetry.span("rag.qdrant_retrieval"):
            pass
        telemetry._record_result(
            pipeline,
            {"token_usage": {"input": 100, "output": 50}, "retrieved_contexts": [{}]},
            "ANSWERED",
            0.2,
        )
        telemetry.prices = {}
        telemetry._record_result(
            pipeline,
            {"token_usage": {"input": 100, "output": 50}, "retrieved_contexts": [{}]},
            "ANSWERED",
            0.2,
        )
        metrics = telemetry.metrics()[0].decode("utf-8")
        assert 'rag_llm_cost_usd_total{environment="staging",model="model-a",traffic_class="evaluation",usage_role="runtime"} 0.0004' in metrics
        assert 'rag_usage_unknown_total{dependency="bedrock",environment="staging",reason="missing_unit_price",traffic_class="evaluation"} 1.0' in metrics
        assert 'rag_llm_tokens_total{environment="staging",model="model-a",token_type="input",traffic_class="evaluation",usage_role="runtime"} 200.0' in metrics
        assert 'rag_stage_duration_seconds_count{environment="staging",outcome="success",stage="rag.qdrant_retrieval",traffic_class="evaluation"} 1.0' in metrics
    finally:
        telemetry.shutdown()
