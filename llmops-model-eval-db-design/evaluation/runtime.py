"""Adapter runtime thật, không ingest và không đưa gold vào truy vấn."""
import types


class Runtime:
    def __init__(self, kb_manifest, config, budget):
        from rag_prototype import RAGConfig, RAGPipeline
        from rag_prototype.generator import SYSTEM_PROMPT, get_system_prompt
        import boto3
        from botocore.config import Config
        cfg = RAGConfig(kb_manifest_path=str(kb_manifest), llm_provider="mock")
        if cfg.use_mock_embedding or cfg.embedding_revision != config["embedding_revision"]:
            raise ValueError("Runtime cần BKAI revision đã pin, không fallback mock")
        self.pipeline = RAGPipeline(cfg)
        self.identity = {name: getattr(cfg, name) for name in (
            "embedding_model_name", "embedding_revision", "embedding_device", "use_pyvi",
            "chunk_max_tokens", "chunk_overlap_tokens", "top_k", "candidate_k", "qdrant_mode")}
        self.identity.update({"model_id": config["model_id"], "region": config["region"],
                              "max_output_tokens": config["max_output_tokens"]})
        self.pipeline.generator.provider = "bedrock"
        self.pipeline.cfg.llm_provider = "bedrock"
        self.pipeline.generator.bedrock_model_id = config["model_id"]
        self.pipeline.cfg.bedrock_model_id = config["model_id"]
        self.last_provider_response = None
        client = boto3.client("bedrock-runtime", region_name=config["region"],
            config=Config(connect_timeout=10, read_timeout=90, retries={"total_max_attempts": 1}))

        def generate(generator, prompt):
            response = budget.invoke(client, config["model_id"], get_system_prompt(), prompt,
                                     config["max_output_tokens"], "runtime")
            text = "\n".join(block["text"] for block in response["output"]["message"]["content"] if "text" in block)
            usage = response.get("usage", {})
            self.last_provider_response = {"text": text, "usage": usage,
                "request_id": response.get("ResponseMetadata", {}).get("RequestId")}
            return text, {"input": usage.get("inputTokens"), "output": usage.get("outputTokens")}
        self.pipeline.generator._generate_bedrock = types.MethodType(generate, self.pipeline.generator)

    def query(self, question):
        self.last_provider_response = None
        return self.pipeline.query(question)

    def close(self):
        self.pipeline.close()
