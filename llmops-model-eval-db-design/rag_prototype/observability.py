"""Prometheus metrics, bounded OpenTelemetry export and runtime cost accounting."""
import json
import logging
import math
import os
import time
from contextlib import contextmanager
from datetime import datetime, timezone

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
from opentelemetry.trace import Status, StatusCode
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest
from prometheus_client.exposition import CONTENT_TYPE_LATEST
from .generator import PROMPT_VERSION

logger = logging.getLogger("rag.observability")
ALLOWED_ENVIRONMENTS = {"dev", "staging", "production"}
ALLOWED_TRAFFIC_CLASSES = {"user", "synthetic", "evaluation"}


def _positive_number(value, name):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} phải là số hữu hạn dương.") from exc
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{name} phải là số hữu hạn dương.")
    return number


class Telemetry:
    def __init__(self):
        self.environment = os.getenv("ENVIRONMENT", "dev")
        if self.environment not in ALLOWED_ENVIRONMENTS:
            raise ValueError("ENVIRONMENT phải là dev, staging hoặc production.")
        self.traffic_class = os.getenv("RAG_TRAFFIC_CLASS", "user")
        if self.traffic_class not in ALLOWED_TRAFFIC_CLASSES:
            raise ValueError("RAG_TRAFFIC_CLASS phải là user, synthetic hoặc evaluation.")
        self.release_id = os.getenv("RELEASE_ID", "local")
        self.service_name = os.getenv("OTEL_SERVICE_NAME", "rag-api")
        self.latency_target = _positive_number(
            os.getenv("RAG_LATENCY_TARGET_SECONDS", "15"), "RAG_LATENCY_TARGET_SECONDS")
        sample_ratio = float(os.getenv("OTEL_TRACES_SAMPLER_ARG", "1.0"))
        if not 0 <= sample_ratio <= 1 or not math.isfinite(sample_ratio):
            raise ValueError("OTEL_TRACES_SAMPLER_ARG phải nằm trong khoảng 0..1.")
        self.prices = self._load_prices(os.getenv("LLM_PRICING_USD_PER_1M_TOKENS_JSON", "{}"))

        self.registry = CollectorRegistry()
        labels = ("environment", "route", "outcome", "traffic_class")
        self.requests = Counter(
            "rag_requests_total", "Terminal RAG API requests.", labels, registry=self.registry)
        self.eligible = Counter(
            "rag_eligible_requests_total", "Valid user-query requests.", ("environment", "outcome", "traffic_class"),
            registry=self.registry)
        self.good_latency = Counter(
            "rag_good_within_latency_target_total", "Valid non-mock requests completed within the configured target.",
            ("environment", "traffic_class"), registry=self.registry)
        self.duration = Histogram(
            "rag_request_duration_seconds", "End-to-end RAG request duration.",
            labels, buckets=(0.1, 0.25, 0.5, 1, 2.5, 5, 10, 15, 30, 60), registry=self.registry)
        self.stage_duration = Histogram(
            "rag_stage_duration_seconds", "Duration of instrumented RAG pipeline stages.",
            ("environment", "traffic_class", "stage", "outcome"),
            buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60), registry=self.registry)
        self.dependencies = Counter(
            "rag_dependency_requests_total", "Calls made to instrumented RAG dependencies.",
            ("environment", "traffic_class", "dependency", "outcome"), registry=self.registry)
        self.inflight = Gauge(
            "rag_inflight_requests", "Requests currently being processed.",
            ("environment", "route"), registry=self.registry)
        self.tokens = Counter(
            "rag_llm_tokens_total", "Provider-reported LLM tokens.",
            ("environment", "traffic_class", "model", "token_type", "usage_role"), registry=self.registry)
        self.cost = Counter(
            "rag_llm_cost_usd_total", "Cost calculated only from known token usage and configured rates.",
            ("environment", "traffic_class", "model", "usage_role"), registry=self.registry)
        self.usage_unknown = Counter(
            "rag_usage_unknown_total", "Usage or unit price is unavailable.",
            ("environment", "traffic_class", "dependency", "reason"), registry=self.registry)
        self.build_info = Gauge(
            "rag_build_info", "Release identity for this service instance.",
            ("environment", "release_id"), registry=self.registry)
        self.build_info.labels(self.environment, self.release_id).set(1)

        endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "http://localhost:6006/v1/traces")
        provider = TracerProvider(
            resource=Resource.create({"service.name": self.service_name, "deployment.environment.name": self.environment}),
            sampler=ParentBased(TraceIdRatioBased(sample_ratio)),
        )
        provider.add_span_processor(BatchSpanProcessor(
            OTLPSpanExporter(endpoint=endpoint, timeout=3),
            max_queue_size=2048,
            max_export_batch_size=256,
            schedule_delay_millis=5000,
            export_timeout_millis=3000,
        ))
        self.tracer_provider = provider
        self.tracer = provider.get_tracer(__name__)
        trace.set_tracer_provider(provider)

    @staticmethod
    def _load_prices(raw):
        try:
            prices = json.loads(raw or "{}")
        except json.JSONDecodeError as exc:
            raise ValueError("LLM_PRICING_USD_PER_1M_TOKENS_JSON phải là JSON hợp lệ.") from exc
        if not isinstance(prices, dict):
            raise ValueError("Bảng giá token phải là JSON object theo model.")
        validated = {}
        for model, rates in prices.items():
            if not isinstance(model, str) or not model or not isinstance(rates, dict):
                raise ValueError("Mỗi model trong bảng giá phải có tên và object input/output.")
            source = rates.get("source")
            as_of = rates.get("as_of")
            if not isinstance(source, str) or not source.strip():
                raise ValueError(f"Thiếu nguồn đơn giá của model {model}.")
            if not isinstance(as_of, str):
                raise ValueError(f"Thiếu ngày áp dụng đơn giá YYYY-MM-DD của model {model}.")
            try:
                datetime.strptime(as_of, "%Y-%m-%d")
            except ValueError as exc:
                raise ValueError(f"Ngày đơn giá của model {model} phải theo YYYY-MM-DD.") from exc
            pair = {}
            for token_type in ("input", "output"):
                rate = rates.get(token_type)
                if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(rate) or rate < 0:
                    raise ValueError(f"Thiếu hoặc sai đơn giá {token_type} của model {model}.")
                pair[token_type] = float(rate)
            pair["source"] = source.strip()
            pair["as_of"] = as_of
            validated[model] = pair
        return validated

    @contextmanager
    def span(self, name, attributes=None):
        started = time.perf_counter()
        outcome = "success"
        instrumented_stages = {
            "rag.validation",
            "rag.query_embedding",
            "rag.qdrant_retrieval",
            "rag.context_construction",
            "rag.llm_generation",
        }
        stage_dependencies = {
            "rag.query_embedding": "embedding",
            "rag.qdrant_retrieval": "qdrant",
            "rag.llm_generation": (attributes or {}).get("llm.provider", "llm"),
        }
        with self.tracer.start_as_current_span(name) as current:
            current.set_attribute("service.name", self.service_name)
            current.set_attribute("deployment.environment.name", self.environment)
            current.set_attribute("release.id", self.release_id)
            for key, value in (attributes or {}).items():
                if value is not None:
                    current.set_attribute(key, value)
            try:
                yield current
            except Exception as exc:
                outcome = "error"
                current.record_exception(exc)
                current.set_status(Status(StatusCode.ERROR, type(exc).__name__))
                raise
            finally:
                dependency = stage_dependencies.get(name)
                if name in instrumented_stages:
                    elapsed = time.perf_counter() - started
                    self.stage_duration.labels(self.environment, self.traffic_class, name, outcome).observe(elapsed)
                if dependency:
                    self.dependencies.labels(self.environment, self.traffic_class, dependency, outcome).inc()

    def run_query(self, pipeline, question):
        started = time.perf_counter()
        self.inflight.labels(self.environment, "/ask").inc()
        attributes = {
            "llm.provider": pipeline.cfg.llm_provider,
            "llm.model": pipeline._model_version(),
            "rag.prompt.version": PROMPT_VERSION,
            "rag.kb.snapshot_id": pipeline.snapshot_id or "",
        }
        pricing = self.prices.get(pipeline._model_version())
        if pricing:
            attributes["llm.pricing.source"] = pricing["source"]
            attributes["llm.pricing.as_of"] = pricing["as_of"]
        try:
            with self.span("rag.ask", attributes) as root:
                with self.span("rag.validation"):
                    pipeline._validate_query(question)
                result = pipeline._query(question)
                elapsed = time.perf_counter() - started
                outcome = result["status"] if result["status"] in {
                    "ANSWERED", "INSUFFICIENT_EVIDENCE", "DEMO_MOCK"} else "ERROR"
                span_context = trace.get_current_span().get_span_context()
                if span_context.trace_id:
                    result["trace_id"] = f"{span_context.trace_id:032x}"
                    result["trace_sampled"] = span_context.trace_flags.sampled
                root.set_attribute("request.id", result["request_id"])
                root.set_attribute("rag.outcome", outcome)
                root.set_attribute("rag.retrieved.count", len(result["retrieved_contexts"]))
                root.set_attribute("rag.latency_ms", result["latency_ms"])
                usage = result.get("token_usage")
                if isinstance(usage, dict):
                    for kind in ("input", "output"):
                        if isinstance(usage.get(kind), int):
                            root.set_attribute(f"llm.usage.{kind}_tokens", usage[kind])
                self._record_result(pipeline, result, outcome, elapsed)
                self._log_request(result, outcome, elapsed)
                return result
        finally:
            self.inflight.labels(self.environment, "/ask").dec()

    def _record_result(self, pipeline, result, outcome, elapsed):
        model = pipeline._model_version()
        self.requests.labels(self.environment, "/ask", outcome, self.traffic_class).inc()
        self.eligible.labels(self.environment, outcome, self.traffic_class).inc()
        self.duration.labels(self.environment, "/ask", outcome, self.traffic_class).observe(elapsed)
        if outcome in {"ANSWERED", "INSUFFICIENT_EVIDENCE"} and elapsed <= self.latency_target:
            self.good_latency.labels(self.environment, self.traffic_class).inc()

        usage = result["token_usage"]
        generation_attempted = bool(result["retrieved_contexts"]) and pipeline.cfg.llm_provider != "mock"
        if not generation_attempted:
            return
        if not isinstance(usage, dict) or any(
                isinstance(usage.get(kind), bool) or not isinstance(usage.get(kind), int) or usage[kind] < 0
                for kind in ("input", "output")):
            self.usage_unknown.labels(
                self.environment, self.traffic_class, pipeline.cfg.llm_provider, "missing_token_usage").inc()
            return
        for kind in ("input", "output"):
            self.tokens.labels(self.environment, self.traffic_class, model, kind, "runtime").inc(usage[kind])
        rates = self.prices.get(model)
        if rates is None:
            self.usage_unknown.labels(
                self.environment, self.traffic_class, pipeline.cfg.llm_provider, "missing_unit_price").inc()
            return
        cost = sum(usage[kind] * rates[kind] / 1_000_000 for kind in ("input", "output"))
        self.cost.labels(self.environment, self.traffic_class, model, "runtime").inc(cost)

    def _log_request(self, result, outcome, elapsed):
        trace_id = result.get("trace_id")
        log_line = json.dumps({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": "INFO" if outcome != "ERROR" else "ERROR",
            "event": "rag.request.completed",
            "service": self.service_name,
            "environment": self.environment,
            "release_id": self.release_id,
            "request_id": result["request_id"],
            "trace_id": trace_id,
            "trace_sampled": result.get("trace_sampled"),
            "outcome": outcome,
            "error_code": result["error"]["code"] if result["error"] else None,
            "latency_ms": round(elapsed * 1000, 2),
        }, separators=(",", ":"))
        if outcome == "ERROR":
            logger.error(log_line)
        else:
            logger.info(log_line)

    def metrics(self):
        return generate_latest(self.registry), CONTENT_TYPE_LATEST

    def shutdown(self):
        self.tracer_provider.shutdown()
