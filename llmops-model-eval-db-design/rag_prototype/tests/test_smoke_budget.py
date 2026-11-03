"""Budget ledger chặn cộng dồn và giữ reservation khi request không rõ kết quả."""
import json

import pytest

from rag_prototype.smoke_runtime import reserve, ledger_lock


def test_cumulative_reservations_survive_restart_and_reject_over_budget(tmp_path):
    path = tmp_path / "ledger.json"
    assert reserve(path, 0.4, 1, {"case": "first"}) == 0.4
    assert reserve(path, 0.4, 1, {"case": "second"}) == 0.8
    before = path.read_bytes()
    with pytest.raises(ValueError):
        reserve(path, 0.3, 1, {})
    assert path.read_bytes() == before


@pytest.mark.parametrize("value", [0, -1, 5.01, float("inf"), float("nan")])
def test_budget_above_authorization_or_invalid_is_rejected(tmp_path, value):
    with pytest.raises(ValueError):
        reserve(tmp_path / "ledger.json", 0.1, value, {})


def test_unknown_or_corrupt_ledger_is_not_reset(tmp_path):
    path = tmp_path / "ledger.json"
    path.write_text(json.dumps({"reservations": [], "schema_version": 999}))
    with pytest.raises(ValueError):
        reserve(path, 0.1, 1, {})
    assert json.loads(path.read_text())["schema_version"] == 999


def test_lock_rejects_concurrent_run_and_keeps_cost_on_provider_error(tmp_path):
    path = tmp_path / "ledger.json"
    with pytest.raises(RuntimeError):
        with ledger_lock(path):
            reserve(path, 0.1, 1, {})
            with pytest.raises(FileExistsError):
                with ledger_lock(path):
                    pass
            raise RuntimeError("provider timeout")
    assert json.loads(path.read_text())["reservations"][0]["upper_bound_usd"] == 0.1
    assert not path.with_suffix(".json.lock").exists()


def test_http_smoke_refuses_paid_server_before_query():
    from unittest.mock import Mock, patch
    from rag_prototype.smoke_runtime import check_api
    response = Mock()
    response.json.return_value = {"model_version": "haiku", "snapshot_id": "kb"}
    with patch("requests.Session") as session:
        http = session.return_value.__enter__.return_value
        http.get.return_value = response
        with pytest.raises(ValueError, match="mock"):
            check_api("http://127.0.0.1:8000", {"snapshot_id": "kb"})
        http.post.assert_not_called()
