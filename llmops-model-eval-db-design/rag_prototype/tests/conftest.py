"""Cho phép kiểm thử package và CLI mà không cần cài package editable."""
import sys
from pathlib import Path
import pytest

PROTOTYPE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROTOTYPE_DIR.parent))
sys.path.insert(0, str(PROTOTYPE_DIR))


@pytest.fixture(autouse=True)
def isolate_serving_environment(monkeypatch):
    # Fixtures không được mở KB serving chỉ vì tests chạy trong container API.
    monkeypatch.delenv("KB_MANIFEST_PATH", raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "mock")
