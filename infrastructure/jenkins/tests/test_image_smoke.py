"""Kiểm smoke fail-closed và artifact bằng CLI giả, không build/scan thật."""

import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest import mock


SOURCE = Path(__file__).resolve().parents[1] / "scripts/test-image-tools.py"
SPEC = importlib.util.spec_from_file_location("image_smoke", SOURCE)
SMOKE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SMOKE)


def tar_bytes(files):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w") as archive:
        for name, value in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(value)
            archive.addfile(entry, io.BytesIO(value))
    return stream.getvalue()


@unittest.skipUnless(os.name == "posix", "Chạy fixture trên Linux/WSL")
class ImageSmokeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="nt548-image-smoke-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ("buildctl", "trivy", "busybox"):
            binary = self.root / name
            binary.write_bytes(b"fixture binary")
            binary.chmod(0o755)
        self.args = argparse.Namespace(action="verify", workspace=str(self.root),
                                       **{name:str(self.root/name) for name in ("buildctl","trivy","busybox")})
        self.commands = []
        self.build_fail = False
        self.scan_error = False
        self.vulnerable = False
        self.wrong_marker = False
        self.wrong_image = False
        self.patch = mock.patch.object(SMOKE,"run_command",side_effect=self.fake_cli)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def fake_cli(self, command, log, timeout):
        self.commands.append(command)
        log.write_text("fixture only\n")
        if command[0] == self.args.buildctl:
            if self.build_fail:
                return 1
            context = Path(next(value.split("=",1)[1] for value in command if value.startswith("context=")))
            dockerfile = (context/"Dockerfile").read_text()
            run_command = json.loads(dockerfile.split("RUN ",1)[1])[-1]
            marker = run_command.split("printf '%s\\n' ",1)[1].split(" >",1)[0]
            if self.wrong_marker:
                marker = "stale-marker"
            layer = tar_bytes({"proof":marker.encode(),"build-uid":b"0\n"})
            config = json.dumps({"architecture":"amd64","os":"linux"}).encode()
            self.config_digest = "sha256:"+hashlib.sha256(config).hexdigest()
            manifest = [{"Config":"config.json","Layers":["layer.tar"]}]
            archive = next(value.split("dest=",1)[1] for value in command if value.startswith("type=docker,"))
            Path(archive).write_bytes(tar_bytes({"manifest.json":json.dumps(manifest).encode(),"config.json":config,"layer.tar":layer}))
            return 0
        if self.scan_error:
            return 2
        report_path = Path(command[command.index("--output")+1])
        report = {"SchemaVersion":2,"ArtifactType":"container_image","Metadata":{"ImageID":"wrong" if self.wrong_image else self.config_digest},"Results":[{"Vulnerabilities":[{"Severity":"HIGH"}]}] if self.vulnerable else []}
        report_path.write_text(json.dumps(report))
        return 1 if self.vulnerable else 0

    def test_plan_has_no_artifact_or_command(self):
        self.args.action = "plan"
        rc, result = SMOKE.execute(self.args)
        self.assertEqual(rc,0)
        self.assertEqual(result["status"],"PLAN")
        self.assertFalse(self.commands)
        self.assertFalse((self.root/"image-tool-smokes").exists())

    def test_root_execution_is_rejected(self):
        with mock.patch.object(SMOKE.os, "geteuid", return_value=0):
            with self.assertRaisesRegex(ValueError, "không chạy script bằng root"):
                SMOKE.execute(self.args)
        self.assertFalse(self.commands)

    def test_success_scans_same_archive_and_cleans_context(self):
        rc, result = SMOKE.execute(self.args)
        self.assertEqual(rc,0,result)
        self.assertTrue(result["run_marker_verified"])
        run_dir = Path(result["artifacts"])
        self.assertEqual(result["archive_sha256"],SMOKE.digest(run_dir/"image.tar"))
        self.assertEqual(self.commands[1][self.commands[1].index("--input")+1],str(run_dir/"image.tar"))
        self.assertFalse(list(run_dir.glob("context-*")))

    def test_builder_failure_never_scans(self):
        self.build_fail = True
        rc, result = SMOKE.execute(self.args)
        self.assertEqual(rc,2,result)
        self.assertEqual(len(self.commands),1)
        self.assertFalse(list(Path(result["artifacts"]).glob("context-*")))

    def test_missing_run_proof_never_scans(self):
        self.wrong_marker = True
        rc, result = SMOKE.execute(self.args)
        self.assertEqual(rc,2,result)
        self.assertEqual(len(self.commands),1)

    def test_vulnerability_blocks_smoke(self):
        self.vulnerable = True
        rc, result = SMOKE.execute(self.args)
        self.assertEqual(rc,1,result)
        self.assertEqual(result["high_critical"],1)

    def test_scanner_error_is_not_pass(self):
        self.scan_error = True
        rc, result = SMOKE.execute(self.args)
        self.assertEqual(rc,2,result)

    def test_report_for_wrong_image_is_not_pass(self):
        self.wrong_image = True
        rc, result = SMOKE.execute(self.args)
        self.assertEqual(rc,2,result)

    def test_repeated_runs_keep_separate_evidence(self):
        first_rc, first = SMOKE.execute(self.args)
        second_rc, second = SMOKE.execute(self.args)
        self.assertEqual((first_rc,second_rc),(0,0))
        self.assertNotEqual(first["artifacts"],second["artifacts"])
        self.assertTrue(Path(first["artifacts"]).is_dir())


if __name__ == "__main__":
    unittest.main()
