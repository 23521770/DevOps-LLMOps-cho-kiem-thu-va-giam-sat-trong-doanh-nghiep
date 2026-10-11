"""Chạy trực tiếp hoặc bằng python -m rag_prototype.run_prototype. Xem GUIDE.md."""
import argparse
import json
import sys
from pathlib import Path

# Cho phép chạy script bên trong package từ bất kỳ thư mục terminal nào.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rag_prototype import RAGConfig, RAGPipeline


def parser_for_cli():
    parser = argparse.ArgumentParser(description="RAG GĐ2 trên corpus đã xử lý trong datasets_raw")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--fast-test", action="store_true", help="Mock embedding + mock LLM, không tải BKAI/gọi API.")
    modes.add_argument("--real-embedding", action="store_true", help="Bắt buộc dùng BKAI thật; dừng nếu tải model lỗi.")
    parser.add_argument("--qdrant-mode", choices=["memory", "local", "docker"], default=None)
    parser.add_argument("--llm", choices=["mock", "bedrock", "openai", "ollama"], default=None)
    parser.add_argument("--limit-docs", type=int, default=None, help="N văn bản đầu từ corpus, >=1.")
    parser.add_argument("--limit-articles", type=int, default=None, help="N Điều đầu mỗi văn bản; 0 = toàn bộ.")
    parser.add_argument("--question", default="Tư cách hợp lệ của nhà thầu được quy định như thế nào?")
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--output", type=Path, default=None, help="Lưu JSON kết quả; trong interactive lưu câu gần nhất.")
    return parser


def print_result(result):
    print(f"\nTrạng thái: {result['status']} | Latency: {result['latency_ms']} ms")
    for hit in result["retrieved_contexts"]:
        p = hit["payload"]
        print(f"  {hit['rank']}. score={hit['score']:.4f} | {p['so_ky_hieu']} | "
              f"{p.get('article_number') or p['section']} | Khoản {p.get('clause_number') or 'N/A'}")
    if result["status"] == "ERROR":
        print(f"[LỖI] {result['error']['code']}: {result['error']['message']}", file=sys.stderr)
    else:
        print("\n" + result["answer"])
        print(f"\nToken usage: {result['token_usage']}")


def main(argv=None):
    parser = parser_for_cli()
    args = parser.parse_args(argv)
    if args.fast_test and args.llm not in (None, "mock"):
        parser.error("--fast-test dùng mock LLM; bỏ --fast-test để gọi LLM thật.")
    pipeline = None
    try:
        cfg = RAGConfig()
        for argument, field in (("qdrant_mode", "qdrant_mode"), ("llm", "llm_provider"),
                                ("limit_docs", "sample_doc_limit"), ("limit_articles", "sample_article_limit")):
            value = getattr(args, argument)
            if value is not None:
                setattr(cfg, field, value)
        if args.fast_test:
            cfg.use_mock_embedding, cfg.llm_provider = True, "mock"
        elif args.real_embedding:
            cfg.use_mock_embedding = False
        cfg.validate()
        print(f"RAG Prototype | Embedding={'mock' if cfg.use_mock_embedding else 'BKAI thật'} | "
              f"LLM={cfg.llm_provider} | Qdrant={cfg.qdrant_mode}", flush=True)
        print(f"Nguồn dữ liệu: {cfg.corpus_path}", flush=True)
        pipeline = RAGPipeline(cfg)
        pipeline.ingest_sample()
        print("Ingestion:", json.dumps(pipeline.ingestion_summary, ensure_ascii=False), flush=True)
        exit_code = 0
        while True:
            if args.interactive:
                try:
                    question = input("\n[Bạn hỏi; exit để thoát]: ").strip()
                except (EOFError, KeyboardInterrupt):
                    break
                if question.lower() in {"exit", "quit", "q"}:
                    break
                if not question:
                    continue
            else:
                question = args.question
            result = pipeline.query(question)
            print_result(result)
            if args.output:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                # Summary không chứa keys/credentials hoặc toàn bộ cấu hình .env.
                artifact = {"ingestion": pipeline.ingestion_summary, "result": result}
                args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"Kết quả JSON: {args.output.resolve()}")
            if result["status"] == "ERROR":
                exit_code = 2
            if not args.interactive:
                break
        return exit_code
    except KeyboardInterrupt:
        print("Đã dừng chạy.", file=sys.stderr)
        return 130
    except (ValueError, FileNotFoundError) as error:
        print(f"[LỖI CẤU HÌNH/DỮ LIỆU] {error}", file=sys.stderr)
        return 2
    except Exception as error:
        # Không in exception SDK chứa HTTP body hoặc secret.
        print(f"[LỖI KHỞI TẠO/NẠP DỮ LIỆU] {type(error).__name__}. "
              "Kiểm tra file corpus, model/cache và Qdrant theo GUIDE.md.", file=sys.stderr)
        return 2
    finally:
        if pipeline:
            pipeline.close()


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
