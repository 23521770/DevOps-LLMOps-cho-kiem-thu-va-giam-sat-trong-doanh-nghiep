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
                  max_cases=8, expected_snapshot=None, candidate_report=None, min_free_gib=.001, require_agent_envelope=False)
    return SimpleNamespace(**(values | updates))


class FakeSampler:
    def __init__(self, *args): pass
    def start(self): pass
    def finish(self, envelope): return {"agent_2vcpu_4gib_envelope": envelope, "fixture": True}


@pytest.mark.parametrize("failure,expected", [(None,0),("smoke",1),("build",2),("copy-smoke",2),("start",2),("cleanup",2)])
def test_job_preserves_fail_error_and_cleanup(tmp_path, failure, expected):
    jobs = []
    class FakeDocker:
        def __init__(self, *args):
            self.steps, self.cleaned = [], False
            jobs.append(self)
        def run(self, name, *args, **kwargs):
            code = 1 if name == failure else 0
            self.steps.append({"name":name,"exit_code":code})
            return code
        def containers(self): return []
        def cleanup(self):
            self.cleaned = True
            return 1 if failure == "cleanup" else 0
    def capture(command, *args):
        if "inspect" in command and "{{.Size}}" in command: return "100"
        if "image" in command: return "sha256:fixture"
        return ""
    with patch.object(ci_job,"inspect_bundle",return_value={"snapshot_id":"s"}), \
         patch.object(ci_job,"verify_local_engine",return_value={"fixture":True}), \
         patch.object(ci_job,"agent_envelope",return_value=False), \
         patch.object(ci_job,"capture",side_effect=capture), \
         patch.object(ci_job,"Sampler",FakeSampler), patch.object(ci_job,"DockerJob",FakeDocker):
        assert ci_job.run(args(tmp_path)) == expected
    assert jobs[0].cleaned
    report = json.loads((tmp_path/"output/report.json").read_text())
    assert report["exit_code"] == expected
    assert report["paid"] is False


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
    result = subprocess.run([sys.executable,"-S","-m","rag_prototype.ci_job","--help"],capture_output=True,text=True)
    assert result.returncode == 0
    assert "--require-agent-envelope" in result.stdout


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
