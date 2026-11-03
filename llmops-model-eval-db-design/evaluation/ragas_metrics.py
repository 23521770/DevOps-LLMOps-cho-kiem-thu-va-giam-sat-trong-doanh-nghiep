"""Bốn metric Ragas thật, chỉ nhận contexts runtime; embedding BKAI cố định."""
import asyncio
import importlib.metadata
import math
import os

from .dataset import ragas_input
from .judge import ragas_llm


def embeddings(config, cache_path):
    from ragas.embeddings import BaseRagasEmbeddings
    from rag_prototype.embeddings import EmbeddingManager
    backend = EmbeddingManager(model_name=config["embedding_model"], revision=config["embedding_revision"],
        use_pyvi=config["use_pyvi"], use_mock=False, cache_path=cache_path, device="cpu", max_tokens=224)

    class BKAIAdapter(BaseRagasEmbeddings):
        def embed_query(self, text):
            return backend.embed_query(text)

        def embed_documents(self, texts):
            return backend.embed_documents(texts)

        async def aembed_query(self, text):
            return await asyncio.to_thread(self.embed_query, text)

        async def aembed_documents(self, texts):
            return await asyncio.to_thread(self.embed_documents, texts)

    return BKAIAdapter()


class RagasScorer:
    def __init__(self, config, judge, cache_path, selected_metrics=None):
        os.environ["RAGAS_DO_NOT_TRACK"] = "true"
        os.environ["LANGCHAIN_TRACING_V2"] = "false"
        if importlib.metadata.version("ragas") != config["ragas_version"]:
            raise ValueError("Ragas version khác evaluator config")
        from ragas.run_config import RunConfig
        from ragas.metrics import Faithfulness, ResponseRelevancy, LLMContextPrecisionWithReference, LLMContextRecall
        run_config = RunConfig(max_retries=1, max_workers=1, timeout=180)
        llm = ragas_llm(judge, run_config)
        selected = selected_metrics or config["metrics"]
        names = {"faithfulness", "answer_relevancy", "context_precision", "context_recall"}
        if not selected or len(set(selected)) != len(selected) or set(selected) - names:
            raise ValueError("Metric lựa chọn không hợp lệ")
        # Chỉ Answer Relevancy cần embedding; tránh tải thêm BKAI cho metric context.
        embed = embeddings(config, cache_path) if "answer_relevancy" in selected else None
        self.metrics = {
            "faithfulness": Faithfulness(llm=llm),
            "answer_relevancy": ResponseRelevancy(llm=llm, embeddings=embed, strictness=config["answer_relevancy_strictness"]),
            "context_precision": LLMContextPrecisionWithReference(llm=llm),
            "context_recall": LLMContextRecall(llm=llm)}
        self.metrics = {name: self.metrics[name] for name in selected}
        for metric in self.metrics.values():
            # Không dịch prompt bằng model có phí. Chỉ cố định ngôn ngữ output trong config adapter.
            metric.init(run_config)
        self.judge = judge

    async def score(self, case, result, checkpoint):
        from ragas.dataset_schema import SingleTurnSample
        self.judge.faithfulness_trace.clear()
        sample = SingleTurnSample(**ragas_input(case, result))
        scores = {}
        for name, metric in self.metrics.items():
            self.judge.phase = "ragas." + name
            value = float(await metric.single_turn_ascore(sample))
            if not math.isfinite(value):
                raise ValueError("Metric không hữu hạn: " + name)
            scores[name] = value
            checkpoint(dict(scores), faithfulness_trace=list(self.judge.faithfulness_trace))
        return scores
