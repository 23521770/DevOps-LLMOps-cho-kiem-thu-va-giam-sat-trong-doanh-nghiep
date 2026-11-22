"""Runner thật với Docker CLI mô phỏng: không build/start model/AWS trong unit tests."""
import json
import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch
import pytest

from rag_prototype import ci_job
from rag_prototype.ci_docker import safe_environment, reuse_candidate
from rag_prototype.ci_metrics import memory_bytes


def args(tmp_path, **updates):
    values = dict(bundle=tmp_path/"bundle", output_dir=tmp_path/"output", project="rag-ci-fixture",
                  max_cases=8, expected_snapshot=None, candidate_report=None, min_free_gib=.001,
                  require_agent_envelope=False, handoff_image=None)
    return SimpleNamespace(**(values | updates))


class FakeSampler:
    def __init__(self, *args): pass
    def start(self): pass
    def finish(self, envelope): return {"agent_2vcpu_4gib_envelope": envelope, "fixture": True}


@pytest.mark.parametrize("mode,failure,expected", [
    ("build",None,0), ("build","smoke",1), ("build","build",2), ("build","copy-smoke",2),
    ("build","start",2), ("build","cleanup",2),
    ("export",None,0), ("export","verify-torch",2), ("export","ingest",2), ("export","export",2),
    ("export","short-corpus",2), ("reuse",None,0), ("reuse","smoke",1),
])
def test_job_preserves_fail_error_and_cleanup(tmp_path, mode, failure, expected):
    jobs = []
    image_id = "sha256:" + "a"*64
    class FakeDocker:
        def __init__(self, root, output, project, image, env):
            self.steps, self.cleaned = [], False
            self.output = output
            self.env = env
            jobs.append(self)
        def run(self, name, *args, **kwargs):
            code = 1 if name == failure else 0
            if name == "export" and not code:
                bundle = self.output/"runtime/kb-release-handoff"
                bundle.mkdir()
                (bundle/"kb-manifest.json").write_text(json.dumps({"documents": 404 if failure == "short-corpus" else 405}))
            self.steps.append({"name":name,"exit_code":code, "command": args[0],
                               "bundle_dir": self.env["RAG_CI_BUNDLE_DIR"]})
            return code
        def containers(self): return []
        def cleanup(self):
            self.cleaned = True
            return 1 if failure == "cleanup" else 0
    def capture(command, *args):
        if "inspect" in command and "{{.Size}}" in command: return "100"
        if "{{.Id}} {{.Os}}/{{.Architecture}}" in command: return image_id + " linux/amd64"
        if "image" in command: return image_id
        return ""
    override = "intentionally-wrong" if failure == "smoke" else None
    with patch.object(ci_job,"inspect_bundle",return_value={"snapshot_id":"s"}) as inspect, \
         patch.object(ci_job,"verify_local_engine",return_value={"fixture":True}), \
         patch.object(ci_job,"agent_envelope",return_value=False), \
         patch.object(ci_job,"capture",side_effect=capture), \
         patch.object(ci_job,"Sampler",FakeSampler), patch.object(ci_job,"DockerJob",FakeDocker):
        request = args(tmp_path, bundle=None if mode == "export" else tmp_path/"bundle",
                       handoff_image=image_id if mode != "build" else None, expected_snapshot=override)
        assert ci_job.run(request) == expected
    assert jobs[0].cleaned
    report = json.loads((tmp_path/"output/report.json").read_text())
    assert report["exit_code"] == expected
    assert report["paid"] is False
    steps = {step["name"]: step for step in report["steps"]}
    for name in ("smoke", "smoke-warm"):
        if name in steps:
            command = steps[name]["command"]
            assert command[command.index("--expected-snapshot") + 1] == (override or "s")
    if mode != "build":
        assert "build" not in steps
        assert report["handoff_image_ref"] == report["candidate_image_id"] == image_id
    if mode == "reuse":
        assert "start-source" not in steps
        assert "COMPOSE_PROFILES" not in jobs[0].env
        assert steps["start"]["bundle_dir"] == request.bundle.as_posix()
        inspect.assert_called_once_with(request.bundle)
    if mode == "export":
        assert jobs[0].env["COMPOSE_PROFILES"] == "kb-handoff"
        if failure:
            assert "start" not in steps
        else:
            assert list(steps)[2:9] == ["start-source", "wait-source", "ingest", "export", "inspect", "stop-source", "start"]
            assert "QDRANT_URL=http://qdrant-source:6333" in steps["ingest"]["command"]
            assert steps["ingest"]["command"][8:11] == ["kb-restore", "-m", "rag_prototype.run_prototype"]
            assert steps["start"]["bundle_dir"].endswith("/runtime/kb-release-handoff")
            assert report["bundle_path"] == "runtime/kb-release-handoff"


def test_handoff_rejects_mutable_image_before_creating_output(tmp_path):
    request = args(tmp_path, bundle=None, handoff_image="nt548-rag-runtime:latest")
    with pytest.raises(ValueError, match="registry digest"):
        ci_job.run(request)
    assert not request.output_dir.exists()


def test_preexisting_project_not_cleaned(tmp_path):
    with patch.object(ci_job,"inspect_bundle",return_value={}), \
         patch.object(ci_job,"verify_local_engine",return_value={}), \
         patch.object(ci_job,"agent_envelope",return_value=False), \
         patch.object(ci_job,"capture",return_value="existing"), \
         patch.object(ci_job.DockerJob,"cleanup") as cleanup:
        assert ci_job.run(args(tmp_path)) == 2
        cleanup.assert_not_called()


def test_safe_environment_excludes_model_tokens():
    with patch.dict(os.environ, {"AWS_BEARER_TOKEN_BEDROCK":"fixture", "OPENAI_API_KEY":"fixture", "LLM_PROVIDER":"bedrock"}):
        result = safe_environment()
        assert all(k not in result for k in ("AWS_BEARER_TOKEN_BEDROCK","OPENAI_API_KEY","LLM_PROVIDER"))


def test_host_runner_needs_only_standard_library():
    result = subprocess.run([sys.executable,"-S","-m","rag_prototype.ci_job","--help"],
                            capture_output=True, encoding="utf-8")
    assert result.returncode == 0
    assert "--require-agent-envelope" in result.stdout
    assert "--handoff-image" in result.stdout


def test_stats_units():
    assert memory_bytes("1.5GiB") == int(1.5*1024**3)
    assert memory_bytes("512MiB") == 512*1024**2


def test_reuse_candidate_requires_same_source_and_immutable_image(tmp_path):
    identity = "sha256:" + "a"*64
    path = tmp_path/"report.json"
    path.write_text(json.dumps({"status":"PASS","paid":False,"candidate_image_id":identity,"source_sha256":{"a":"b"}}))
    with patch("rag_prototype.ci_docker.capture",return_value=identity) as capture:
        assert reuse_candidate(path,{"a":"b"},{}) == identity
        with pytest.raises(ValueError):
            reuse_candidate(path,{"a":"changed"},{})
        assert capture.call_count == 1


def test_ci_environment_matches_runtime_schema():
    import yaml
    from rag_prototype.observability import ALLOWED_ENVIRONMENTS
    config = yaml.safe_load((ci_job.ROOT/"rag_prototype/compose.ci.yaml").read_text(encoding="utf-8"))
    env = config["services"]["rag-api"]["environment"]
    assert env["ENVIRONMENT"] in ALLOWED_ENVIRONMENTS
    assert env["LLM_PROVIDER"] == "mock"
    assert all(not service.get("ports") for service in config["services"].values())


def test_handoff_keeps_source_and_target_qdrant_separate():
    import yaml
    config = yaml.safe_load((ci_job.ROOT/"rag_prototype/compose.ci.yaml").read_text(encoding="utf-8"))
    source = config["services"]["qdrant-source"]
    target = config["services"]["qdrant"]
    assert source["image"] == target["image"]
    assert source["volumes"] != target["volumes"]
    assert source["profiles"] == ["kb-handoff"]
    assert "${RAG_CI_RUNTIME_DIR:?runner must set runtime}:/runtime" in config["services"]["kb-restore"]["volumes"]
