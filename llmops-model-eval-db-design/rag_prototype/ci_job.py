"""Job CI local: preflight/build/tests/restore/start/HTTP/restart/report/cleanup; không gọi model có phí."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import time
import uuid

from .ci_docker import DockerJob, capture, inspect_bundle, safe_environment, verify_local_engine, reuse_candidate
from .ci_metrics import Sampler, agent_envelope

ROOT = Path(__file__).resolve().parent.parent
IMMUTABLE_IMAGE = re.compile(r"(?:[a-z0-9][a-z0-9./:_-]*@)?sha256:[a-f0-9]{64}")


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n", encoding="utf-8")


def rebuild_bundle(job, runtime):
    """Ingest trên Qdrant nguồn, sau đó chuyển qua Qdrant đích của job."""
    if job.run("start-source", ["up", "-d", "qdrant-source"], timeout=300):
        raise ValueError("Không khởi động được Qdrant nguồn")
    # Dùng mount /runtime ghi được của kb-restore. rag-api chỉ đọc manifest.
    command = ["run", "--rm", "--no-deps", "-T", "--entrypoint", "python",
               "-e", "QDRANT_URL=http://qdrant-source:6333", "kb-restore"]
    manifest = "/runtime/kb-ingested.json"
    bundle = runtime/"kb-release-handoff"
    container_bundle = "/runtime/" + bundle.name
    expected_documents = 405
    steps = [
        ("wait-source", ["-c", "from rag_prototype.config import RAGConfig; "
          "from rag_prototype.kb_transfer import Transfer; print(Transfer(RAGConfig()).version())"], 90),
        ("ingest", ["-m", "rag_prototype.run_prototype", "--action", "ingest", "--real-embedding",
                    "--llm", "mock", "--qdrant-mode", "docker", "--limit-docs", str(expected_documents), "--limit-articles", "0",
                    "--manifest", manifest], 14400),
        ("export", ["-m", "rag_prototype.kb_transfer", "export", "--manifest", manifest, "--bundle", container_bundle], 1800),
        ("inspect", ["-m", "rag_prototype.kb_transfer", "inspect", "--bundle", container_bundle], 300),
    ]
    for name, args, timeout in steps:
        if job.run(name, [*command, *args], timeout=timeout):
            raise ValueError(f"Bước {name} thất bại; xem log cùng report")
    manifest_data = json.loads((bundle/"kb-manifest.json").read_text(encoding="utf-8"))
    if manifest_data.get("documents") != expected_documents:
        raise ValueError(f"Bundle bàn giao cần đủ {expected_documents} văn bản; kiểm corpus trong image")
    if job.run("stop-source", ["stop", "qdrant-source"], timeout=120):
        raise ValueError("Không dừng được Qdrant nguồn trước restore")
    return bundle


def run(args):
    if not re.fullmatch(r"rag-ci-[a-z0-9][a-z0-9-]{3,40}", args.project):
        raise ValueError("Project phải có tiền tố rag-ci- và chỉ chữ thường/số/dấu gạch")
    output = args.output_dir.resolve()
    bundle = args.bundle.resolve() if args.bundle else None
    handoff_image = args.handoff_image
    if output.exists() or (bundle and (output == bundle or output in bundle.parents or bundle in output.parents)):
        raise ValueError("Output phải mới và độc lập bundle")
    if handoff_image and (not IMMUTABLE_IMAGE.fullmatch(handoff_image) or args.candidate_report):
        raise ValueError("Handoff cần image ID hoặc registry digest; không dùng candidate report")
    output.mkdir(parents=True)
    runtime = output/"runtime"
    runtime.mkdir()
    image = "nt548-rag-ci:" + args.project
    env = safe_environment()
    env.update({"RAG_CI_IMAGE": image, "RAG_CI_PROJECT": args.project,
                "RAG_CI_BUNDLE_DIR": (bundle or runtime).as_posix(), "RAG_CI_RUNTIME_DIR": runtime.as_posix()})
    if handoff_image and not bundle:
        env["COMPOSE_PROFILES"] = "kb-handoff"
    job = DockerJob(ROOT, output, args.project, image, env)
    report = {"schema_version": "rag-ci-job-v1", "created_at": datetime.now(timezone.utc).isoformat(),
              "project": args.project, "paid": False, "status": "PREFLIGHT", "steps": job.steps,
              "candidate_image": handoff_image or image, "agent_acceptance": "NOT_VERIFIED", "cleanup_started": False}
    if handoff_image:
        report["handoff_image_ref"] = handoff_image
    sampler, owned = None, False
    code = 2
    try:
        if bundle:
            report["bundle"] = inspect_bundle(bundle)
        try:
            engine = verify_local_engine(env)
        except RuntimeError as error:
            raise ValueError("Docker preflight thất bại; kiểm docker info và docker compose version") from error
        report["engine"] = engine
        envelope = agent_envelope(engine)
        if args.require_agent_envelope and not envelope:
            raise ValueError("Chưa đúng envelope agent local Linux 2 vCPU/4 GiB; không dùng laptop thay nghiệm thu")
        if shutil.disk_usage(output).free < args.min_free_gib*1024**3:
            raise ValueError("Thiếu disk trống trước job")
        # Chặn cả container và volume project đã có; tuyệt đối không cleanup tài nguyên người khác.
        for kind in ("ps", "volume", "network"):
            command = ["ps", "-aq"] if kind == "ps" else [kind, "ls", "-q"]
            if capture([*command, "--filter", "label=com.docker.compose.project="+args.project], env):
                raise ValueError("Project/volume đã tồn tại; dùng project mới, không tự xóa")
        if handoff_image:
            try:
                identity = capture(["image", "inspect", handoff_image, "--format", "{{.Id}} {{.Os}}/{{.Architecture}}"], env)
            except RuntimeError as error:
                raise ValueError("Image bàn giao chưa đọc được trên Docker local; kiểm image ID hoặc digest") from error
            image, separator, platform = identity.partition(" ")
            if not separator or platform != "linux/amd64" or not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
                raise ValueError("Image bàn giao cần ID SHA-256 hợp lệ và platform linux/amd64")
            job.image = env["RAG_CI_IMAGE"] = report["candidate_image"] = image
        else:
            files = sorted((ROOT/"rag_prototype").glob("*.py")) + sorted((ROOT/"rag_prototype/fixtures").glob("*.json"))
            files += sorted((ROOT/"rag_prototype/tests").glob("*.py"))
            files += [ROOT/"rag_prototype/Dockerfile", ROOT/"rag_prototype/requirements.cpu.lock", ROOT/"rag_prototype/compose.ci.yaml"]
            source_hashes = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
            report["source_sha256"] = source_hashes
        if args.candidate_report:
            image = reuse_candidate(args.candidate_report, report["source_sha256"], env)
            job.image = env["RAG_CI_IMAGE"] = report["candidate_image"] = image
            report["build_reused_from_report"] = str(args.candidate_report.resolve())
        sampler = Sampler(args.project, env, output)
        sampler.start()
        owned = True
        report["status"] = "RUNNING"
        save(output/"report.json", report)
        build = ["build", "--label", "nt548.ci.project="+args.project, "-t", image,
                 "-f", str(ROOT/"rag_prototype/Dockerfile"), str(ROOT)]
        if not (args.candidate_report or handoff_image) and job.run("build", build, timeout=1200, compose=False):
            raise RuntimeError("Build image thất bại")
        report["candidate_image_id"] = capture(["image", "inspect", image, "--format", "{{.Id}}"], env)
        report["candidate_image_logical_bytes"] = int(capture(["image", "inspect", image, "--format", "{{.Size}}"], env))
        if handoff_image and job.run("verify-torch", ["run", "--rm", "--network", "none", "--entrypoint", "python", image,
                                     "-c", "import torch; print(torch.__version__); "
                                     "raise SystemExit(torch.__version__ != '2.10.0+cpu')"], timeout=90, compose=False):
            raise ValueError("Image bàn giao cần Torch 2.10.0+cpu; xem verify-torch.log")
        if job.run("tests", ["run", "--rm", "--network", "none", "-e", "USE_MOCK_EMBEDDING=true", "-e", "USE_PYVI=false",
                              "--mount", "type=bind,src="+output.as_posix()+",dst=/reports",
                              "--entrypoint", "python", image, "-m", "pytest", "rag_prototype/tests", "-q",
                              "--junitxml=/reports/tests.xml"], compose=False):
            raise RuntimeError("Tests trong image thất bại")
        if handoff_image and not bundle:
            bundle = rebuild_bundle(job, runtime)
            report["bundle"] = inspect_bundle(bundle)
            report["bundle_path"] = bundle.relative_to(output).as_posix()
            env["RAG_CI_BUNDLE_DIR"] = bundle.as_posix()
        if job.run("start", ["up", "-d", "--wait", "--wait-timeout", "600", "rag-api"], timeout=700):
            raise RuntimeError("Restore/start API thất bại")
        expected_snapshot = args.expected_snapshot or report["bundle"]["snapshot_id"]
        common = ["exec", "-T", "rag-api", "python", "-m", "rag_prototype.smoke_runtime", "--manifest", "/runtime/kb-full.json",
                  "--api-url", "http://127.0.0.1:8000", "--max-cases", str(args.max_cases),
                  "--expected-snapshot", expected_snapshot]
        code = job.run("smoke", [*common, "--output", "/tmp/ci-smoke.json"], timeout=400)
        if job.run("copy-smoke", ["cp", "rag-api:/tmp/ci-smoke.json", str(output/"smoke.json")]):
            raise RuntimeError("Không lấy được smoke artifact")
        if code not in {0, 1}:
            raise RuntimeError("HTTP smoke lỗi thực thi")
        if code == 0:
            if job.run("restart", ["restart", "rag-api"], timeout=120):
                raise RuntimeError("Restart thất bại")
            if job.run("wait-warm", ["up", "-d", "--wait", "--wait-timeout", "600", "rag-api"], timeout=700):
                raise RuntimeError("API chưa ready sau restart")
            code = job.run("smoke-warm", [*common, "--output", "/tmp/ci-smoke-warm.json"], timeout=400)
            if job.run("copy-smoke-warm", ["cp", "rag-api:/tmp/ci-smoke-warm.json", str(output/"smoke-warm.json")]):
                raise RuntimeError("Không lấy được warm artifact")
            if code not in {0, 1}:
                raise RuntimeError("HTTP smoke sau restart lỗi thực thi")
        report["status"] = "PASS" if code == 0 else "FAIL"
    except KeyboardInterrupt:
        report["status"], report["error_type"], code = "ERROR", "KeyboardInterrupt", 130
    except Exception as error:
        report["status"], report["error_type"] = "ERROR", type(error).__name__
        if isinstance(error, ValueError):
            report["error_message"] = str(error)
        code = 2
    finally:
        if owned:
            try:
                job.run("service-logs", ["logs", "--no-color", "--tail", "100"], timeout=30)
                ids = job.containers()
                report["container_oom_killed"] = [capture(["inspect", i, "--format", "{{.State.OOMKilled}}"], env) for i in ids]
                if "true" in report["container_oom_killed"]:
                    report["status"], code = "ERROR", 2
            except Exception as error:
                report["artifact_error_type"] = type(error).__name__
                report["status"], code = "ERROR", 2
            report["cleanup_started"] = True
            try:
                report["cleanup_exit_code"] = job.cleanup()
                if report["cleanup_exit_code"]:
                    report["status"], code = "ERROR", 2
            except Exception as error:
                report["cleanup_error_type"] = type(error).__name__
                report["status"], code = "ERROR", 2
        if sampler:
            report["resources"] = sampler.finish(agent_envelope(report["engine"]))
        report["exit_code"] = code
        save(output/"report.json", report)
    print(json.dumps({"status": report["status"], "exit_code": code, "report": str(output/"report.json")}, ensure_ascii=False))
    return code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, help="Bundle đã xuất; thêm --handoff-image để kiểm lại trên đúng image")
    parser.add_argument("--handoff-image", help="Image Torch 2.10.0+cpu đã có local; tạo bundle mới nếu thiếu --bundle")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--project", default="rag-ci-"+uuid.uuid4().hex[:10])
    parser.add_argument("--max-cases", type=int, choices=range(1, 9), default=8)
    parser.add_argument("--expected-snapshot", help="Đặt sai có chủ đích để kiểm job FAIL; không sửa KB")
    parser.add_argument("--candidate-report", type=Path, help="Dùng lại image immutable từ report PASS cùng source, không build lại")
    parser.add_argument("--min-free-gib", type=float, default=6)
    parser.add_argument("--require-agent-envelope", action="store_true")
    args = parser.parse_args(argv)
    if not (args.bundle or args.handoff_image):
        parser.error("Cần --bundle hoặc --handoff-image")
    try:
        if not 0 < args.min_free_gib < 1000:
            raise ValueError("Disk minimum phải hữu hạn, dương")
        return run(args)
    except (OSError, ValueError) as error:
        print(f"CI preflight dừng ({type(error).__name__}): kiểm project/bundle/output/toolchain", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
