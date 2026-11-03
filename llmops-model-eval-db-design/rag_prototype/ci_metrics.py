"""Số đo lấy mẫu của job; phân biệt container/local laptop với agent nghiệm thu."""
import json
import os
from pathlib import Path
import platform
import re
import shutil
import threading
import time
from .ci_docker import capture


def memory_bytes(text):
    match = re.fullmatch(r"([\d.]+)\s*(B|kB|KB|MB|GB|KiB|MiB|GiB)", text.strip())
    if not match:
        raise ValueError("Docker memory unit không được hỗ trợ")
    units = {"B": 1, "kB": 1000, "KB": 1000, "MB": 1000**2, "GB": 1000**3,
             "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3}
    return int(float(match[1])*units[match[2]])


def host_memory():
    if platform.system() != "Linux":
        return None
    data = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        data[key] = int(value.strip().split()[0])*1024
    return {"total_bytes": data["MemTotal"], "used_bytes": data["MemTotal"]-data["MemAvailable"]}


def agent_envelope(engine):
    host = host_memory()
    return bool(host and host["total_bytes"] <= 4*1024**3 and (os.cpu_count() or 999) <= 2
                and engine["MemTotal"] <= 4*1024**3 and engine["NCPU"] <= 2)


class Sampler:
    def __init__(self, project, env, workspace, interval=2):
        self.project, self.env, self.workspace, self.interval = project, env, Path(workspace), interval
        self.stop_event, self.samples, self.errors = threading.Event(), [], []
        self.disk_before = shutil.disk_usage(self.workspace).free
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def start(self):
        self.thread.start()

    def _loop(self):
        while not self.stop_event.is_set():
            sample = {"elapsed_monotonic": time.monotonic(), "workspace_free_bytes": shutil.disk_usage(self.workspace).free,
                      "host_memory": host_memory(), "containers_memory_bytes": 0}
            try:
                ids = capture(["ps", "-q", "--filter", "label=com.docker.compose.project=" + self.project], self.env).split()
                if ids:
                    rows = capture(["stats", "--no-stream", "--format", "{{json .}}", *ids], self.env)
                    sample["containers"] = [json.loads(line) for line in rows.splitlines()]
                    sample["containers_memory_bytes"] = sum(memory_bytes(row["MemUsage"].split("/")[0]) for row in sample["containers"])
            except Exception as error:
                self.errors.append(type(error).__name__)
            self.samples.append(sample)
            self.stop_event.wait(self.interval)

    def finish(self, envelope):
        self.stop_event.set()
        self.thread.join(timeout=65)
        return {"sample_interval_seconds": self.interval, "samples": self.samples, "sampling_errors": self.errors,
                "observed_container_peak_bytes": max((s["containers_memory_bytes"] for s in self.samples), default=0),
                "workspace_disk_increase_peak_bytes": max((self.disk_before-s["workspace_free_bytes"] for s in self.samples), default=0),
                "host_observed_peak_bytes": max((s["host_memory"]["used_bytes"] for s in self.samples if s["host_memory"]), default=None),
                "agent_2vcpu_4gib_envelope": envelope,
                "acceptance": "REQUIRES_AGENT_REVIEW" if envelope else "LOCAL_ONLY_NOT_AGENT_ACCEPTANCE",
                "disk_note": "Workspace filesystem only. Docker VM/build-cache disk may be on another filesystem; not a whole-job disk proof.",
                "peak_note": "Sampled peak, not continuous absolute peak; compare OOM events and external agent metrics."}
