"""Kiểm playbook 69 (kubelet kéo image ECR) bằng Ansible thật, modules giả; không chạm AWS hay EC2."""

import copy
import unittest

from ecr_image_pull_fixture import BASE_ARGS, BIN, CONFIG, ENV, ENV_DEFAULT, EcrImagePullFixture, REGISTRY, SECRET


WORKERS = ("worker-1", "worker-2")
FLAGS = [
    "--image-credential-provider-config=/etc/kubernetes/credential-providers/ecr.yaml",
    "--image-credential-provider-bin-dir=/usr/local/libexec/kubelet/credential-providers",
]


class EcrImagePullTests(EcrImagePullFixture):
    def test_default_plan_reports_changes_and_writes_nothing(self):
        result = self.run_play()
        self.assert_no_ecr_mutation()
        self.assertNotIn("get_url", [call["module"] for call in self.state["calls"]])
        self.assertEqual(result.stdout.count("WOULD_INSTALL"), 2)
        self.assertIn("Instance profile: OK", result.stdout)
        self.assertEqual(result.stdout.count("Restart kubelet khi Apply: có"), 2)
        self.assertEqual(result.stdout.count("changed=0"), 3)

    def test_apply_restarts_each_worker_once_then_rerun_has_no_changes(self):
        self.apply()
        for host in WORKERS:
            node = self.state["nodes"][host]
            self.assertEqual(node["files"][BIN], "VERIFIED_PROVIDER")
            self.assertEqual(node["modes"][BIN], "0755")
            self.assertEqual(node["restarts"], 1)
            self.assertEqual(node["running_args"], BASE_ARGS + FLAGS)
        control_plane = self.state["nodes"]["control-plane"]
        self.assertEqual(control_plane["files"][ENV], ENV_DEFAULT)
        self.assertEqual(control_plane["restarts"], 0)
        restarts = [call["host"] for call in self.state["calls"] if call["module"] == "systemd_service"]
        self.assertEqual(restarts, ["worker-2", "worker-1"])
        before = copy.deepcopy(self.state["nodes"])
        self.state["calls"] = []
        result = self.apply()
        self.assertEqual(before, self.state["nodes"])
        self.assertFalse(any(call["changed"] for call in self.state["calls"]))
        self.assertNotIn("get_url", [call["module"] for call in self.state["calls"]])
        self.assertEqual(result.stdout.count("changed=0"), 3)

    def test_rendered_config_only_matches_team_repository(self):
        self.apply()
        files = self.state["nodes"]["worker-1"]["files"]
        self.assertEqual(self.yaml.safe_load(files[CONFIG]), {
            "apiVersion": "kubelet.config.k8s.io/v1",
            "kind": "CredentialProviderConfig",
            "providers": [{
                "name": "ecr-credential-provider",
                "matchImages": [f"{REGISTRY}/nt548-g5-rag-api"],
                "defaultCacheDuration": "12h",
                "apiVersion": "credentialprovider.kubelet.k8s.io/v1",
            }],
        })
        flags_line = [line for line in files[ENV].splitlines() if not line.startswith("#")]
        self.assertEqual(flags_line, [f'KUBELET_EXTRA_ARGS="{" ".join(FLAGS)}"'])

    def test_verify_passes_after_apply_without_printing_token(self):
        self.apply()
        self.state["calls"] = []
        result = self.run_play("-v", "-e", "ecr_image_pull_action=verify")
        self.assertFalse(any(call["changed"] for call in self.state["calls"]))
        self.assertEqual(result.stdout.count("ĐẠT:"), 2)
        self.assertNotIn(SECRET, result.stdout + result.stderr)

    def test_verify_fails_on_stale_kubelet_or_denied_provider_without_leaking(self):
        self.apply()
        original = copy.deepcopy(self.state)
        for failure in ("stale_args", "provider_denied", "binary_missing", "kubelet_down"):
            with self.subTest(failure=failure):
                self.state = copy.deepcopy(original)
                node = self.state["nodes"]["worker-1"]
                if failure == "stale_args":
                    node["running_args"] = list(BASE_ARGS)
                elif failure == "binary_missing":
                    del node["files"][BIN]
                elif failure == "kubelet_down":
                    node["kubelet_down"] = True
                else:
                    node["provider_denied"] = True
                result = self.run_play("-v", "-e", "ecr_image_pull_action=verify", success=False)
                self.assertNotIn(SECRET, result.stdout + result.stderr)
                if failure == "provider_denied":
                    self.assertIn("ecr:GetAuthorizationToken", result.stdout)

    def test_missing_identity_or_metadata_stops_apply_before_any_write(self):
        original = copy.deepcopy(self.state)
        for failure in ("no_profile", "wrong_profile", "imds_down"):
            with self.subTest(failure=failure):
                self.state = copy.deepcopy(original)
                node = self.state["nodes"]["worker-1"]
                if failure == "imds_down":
                    node["imds_down"] = True
                else:
                    node["profile"] = None if failure == "no_profile" else node["profile"].replace("worker-ecr-pull", "admin")
                result = self.apply(success=False)
                self.assert_no_ecr_mutation()
                self.assertIn("enable_worker_ecr_pull", result.stdout)

    def test_unmanaged_kubelet_file_or_symlink_stops_all_writes(self):
        original = copy.deepcopy(self.state)
        for failure in ("unmanaged_env", "unmanaged_config", "symlink"):
            with self.subTest(failure=failure):
                self.state = copy.deepcopy(original)
                node = self.state["nodes"]["worker-2"]
                if failure == "unmanaged_env":
                    node["files"][ENV] = 'KUBELET_EXTRA_ARGS="--v=2"\n'
                elif failure == "unmanaged_config":
                    node["files"][CONFIG] = "apiVersion: kubelet.config.k8s.io/v1\n"
                else:
                    node["files"][ENV] = ""
                    node["symlinks"] = [ENV]
                kept = copy.deepcopy(node["files"])
                self.apply(success=False)
                self.assertFalse(any(call["changed"] for call in self.state["calls"]))
                self.assertEqual(self.state["nodes"]["worker-2"]["files"], kept)

    def test_download_failure_leaves_kubelet_untouched(self):
        self.state["nodes"]["worker-2"]["download_fail"] = True
        self.apply(success=False)
        for node in self.state["nodes"].values():
            self.assertEqual(node["files"][ENV], ENV_DEFAULT)
            self.assertEqual(node["restarts"], 0)
        self.assertNotIn("worker-1", [call["host"] for call in self.state["calls"] if call["module"] == "get_url"])

    def test_invalid_inputs_and_check_mode_are_rejected(self):
        for extra in (("-e", "ecr_image_pull_action=destroy"), ("--check",),
                      ("-e", "ecr_account_id=REPLACE_WITH_12_DIGIT_ACCOUNT_ID"), ("-e", "ecr_account_id=000000000000")):
            with self.subTest(extra=extra):
                self.state["calls"] = []
                self.run_play(*extra, success=False)
                self.assert_no_ecr_mutation()

    def test_crash_looping_kubelet_on_worker_2_stops_rollout_before_worker_1(self):
        # systemd vẫn báo active và Node vẫn Ready, nhưng NRestarts tăng trong khoảng theo dõi.
        self.state["nodes"]["worker-2"]["crash_loop"] = True
        result = self.apply(success=False)
        self.assertIn("kubelet không ổn định", result.stdout)
        worker_1 = self.state["nodes"]["worker-1"]
        self.assertEqual(worker_1["files"][ENV], ENV_DEFAULT)
        self.assertNotIn(BIN, worker_1["files"])
        self.assertEqual(worker_1["restarts"], 0)

    def test_interrupted_apply_restarts_kubelet_on_rerun(self):
        self.apply()
        # Mô phỏng lần chạy bị ngắt sau khi ghi file nhưng trước khi restart kubelet.
        self.state["nodes"]["worker-1"]["running_args"] = list(BASE_ARGS)
        self.state["calls"] = []
        result = self.run_play()
        self.assertIn("Restart kubelet khi Apply: có", result.stdout)
        self.apply()
        restarted = [call["host"] for call in self.state["calls"] if call["module"] == "systemd_service"]
        self.assertEqual(restarted, ["worker-1"])
        self.assertEqual(self.state["nodes"]["worker-1"]["running_args"], BASE_ARGS + FLAGS)

    def test_rollback_removes_managed_files_and_restarts_once(self):
        self.apply()
        self.run_play("-e", "ecr_image_pull_action=rollback")
        for host in WORKERS:
            node = self.state["nodes"][host]
            for path in (BIN, CONFIG):
                self.assertNotIn(path, node["files"])
            self.assertEqual(node["files"][ENV], ENV_DEFAULT)
            self.assertEqual(node["restarts"], 2)
            self.assertEqual(node["running_args"], BASE_ARGS)
        self.state["calls"] = []
        self.run_play("-e", "ecr_image_pull_action=rollback")
        self.assertFalse(any(call["changed"] for call in self.state["calls"]))


if __name__ == "__main__":
    unittest.main()
