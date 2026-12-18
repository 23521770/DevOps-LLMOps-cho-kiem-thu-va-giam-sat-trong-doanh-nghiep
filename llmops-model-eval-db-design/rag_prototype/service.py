"""Small HTTP service exposing the prototype and its observability endpoints."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import logging
import os
import sys

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from .config import BEDROCK_MODEL, RAGConfig
from .observability import Telemetry
from .pipeline import RAGPipeline, RETRIEVER_VERSION
from .generator import PROMPT_VERSION
from .bedrock_budget import BedrockBudget, BudgetError, attach_guard

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8")

for logger_name in ("rag.service", "rag.observability"):
    app_logger = logging.getLogger(logger_name)
    app_logger.handlers.clear()
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    app_logger.addHandler(handler)
    app_logger.setLevel(logging.INFO)
    app_logger.propagate = False


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4096)

    @field_validator("question")
    @classmethod
    def question_must_not_be_blank(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Câu hỏi không được rỗng.")
        return value


@asynccontextmanager
async def lifespan(app: FastAPI):
    telemetry = None
    pipeline = None
    app.state.ready = False
    try:
        telemetry = Telemetry()
        config = RAGConfig()
        # Không khởi động paid API nếu chưa có ledger đã provision riêng.
        budget = None
        if config.llm_provider == "bedrock":
            if ((config.aws_region, config.bedrock_model_id) not in {
                        ("us-east-1", BEDROCK_MODEL),
                        ("ap-southeast-2", "au.anthropic.claude-haiku-4-5-20251001-v1:0"),
                    }
                    or type(config.llm_max_tokens) is not int or not 1 <= config.llm_max_tokens <= 1024):
                raise BudgetError("Budget API chỉ hỗ trợ Haiku US/AU Geo đúng region và tối đa 1024 output tokens.")
            budget = BedrockBudget.from_environment()
        if not config.kb_manifest_path:
            raise ValueError("API cần KB_MANIFEST_PATH đã ready; chạy CLI --action ingest trước.")
        pipeline = RAGPipeline(config, telemetry=telemetry)
        if budget is not None:
            attach_guard(pipeline.generator, budget)
        app.state.telemetry = telemetry
        app.state.pipeline = pipeline
        app.state.ready = True
        logging.getLogger("rag.service").info(json.dumps({
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": "INFO",
            "event": "service.ready",
            "service": telemetry.service_name,
            "environment": telemetry.environment,
            "release_id": telemetry.release_id,
        }, separators=(",", ":")))
        yield
    finally:
        app.state.ready = False
        if pipeline is not None:
            pipeline.close()
        if telemetry is not None:
            telemetry.shutdown()


app = FastAPI(title="RAG Observability Demo", version="0.1.0", lifespan=lifespan)


@app.get("/health/live")
def live():
    return {"status": "live"}


@app.get("/health/ready")
def ready(request: Request):
    if not getattr(request.app.state, "ready", False):
        raise HTTPException(status_code=503, detail="Service chưa hoàn tất khởi tạo.")
    pipeline = request.app.state.pipeline
    try:
        # Probe chỉ kiểm count/snapshot, không gọi model hoặc quét toàn bộ payload.
        count = pipeline.vector_store.client.count(pipeline.collection_name,
            count_filter=pipeline.vector_store._snapshot_filter(), exact=True, timeout=2).count
        if count != pipeline.ingestion_summary["chunks"]:
            raise RuntimeError("count mismatch")
    except Exception:
        raise HTTPException(status_code=503, detail="KB snapshot chưa sẵn sàng.") from None
    return {"status": "ready", "snapshot_id": pipeline.snapshot_id}


@app.get("/version")
def version(request: Request):
    telemetry = getattr(request.app.state, "telemetry", None)
    pipeline = getattr(request.app.state, "pipeline", None)
    return {
        "service": "rag-api",
        "environment": telemetry.environment if telemetry else os.getenv("ENVIRONMENT", "dev"),
        "release_id": telemetry.release_id if telemetry else os.getenv("RELEASE_ID", "local"),
        "snapshot_id": pipeline.snapshot_id if pipeline else None,
        "collection": pipeline.collection_name if pipeline else None,
        "model_version": pipeline._model_version() if pipeline else None,
        "prompt_version": PROMPT_VERSION,
        "retriever_version": RETRIEVER_VERSION,
    }


@app.get("/metrics")
def metrics(request: Request):
    telemetry = getattr(request.app.state, "telemetry", None)
    if telemetry is None:
        raise HTTPException(status_code=503, detail="Metrics chưa sẵn sàng.")
    body, content_type = telemetry.metrics()
    return Response(content=body, media_type=content_type)


@app.post("/ask")
def ask(body: AskRequest, request: Request):
    pipeline = getattr(request.app.state, "pipeline", None)
    if pipeline is None or not getattr(request.app.state, "ready", False):
        raise HTTPException(status_code=503, detail="Service chưa sẵn sàng.")
    try:
        return pipeline.query(body.question)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
