"""Kiểm tra một request Bedrock nhỏ, không cần BKAI/Qdrant. Có tính phí token."""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag_prototype.config import RAGConfig
from rag_prototype.generator import LLMGenerator


def main():
    cfg = RAGConfig()
    gen = LLMGenerator(provider="bedrock", aws_region=cfg.aws_region,
                       bedrock_model_id=cfg.bedrock_model_id, max_tokens=128)
    print(f"Kiểm tra Bedrock: region={cfg.aws_region}, model={cfg.bedrock_model_id}", flush=True)
    try:
        answer, usage = gen._generate_bedrock("Kiểm tra kết nối: hãy trả lời đúng một từ OK, không cần căn cứ pháp luật.")
        print("Bedrock đã phản hồi:", answer)
        print("Token usage:", usage)
        return 0
    except Exception as error:
        # Không dump SDK response hoặc API key.
        code = getattr(error, "response", {})
        code = code.get("Error", {}).get("Code", type(error).__name__) if isinstance(code, dict) else type(error).__name__
        print(f"Bedrock thất bại ({code}). Xem GUIDE.md phần xử lý lỗi.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
