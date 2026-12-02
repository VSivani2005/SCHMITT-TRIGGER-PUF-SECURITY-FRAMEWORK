"""Dashboard smoke test (streamlit.testing): every tab renders without an
exception, interactive actions run, and the shipped results cannot be written.

    python -m pytest -q tests/test_dashboard.py
"""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "dashboard", "app_expert.py")
GUIDED = os.path.join(ROOT, "dashboard", "app.py")
pytest.importorskip("streamlit")


def _results_snapshot():
    out = {}
    for dp, _, fs in os.walk(os.path.join(ROOT, "results")):
        for f in fs:
            p = os.path.join(dp, f)
            out[p] = (os.path.getsize(p), os.path.getmtime(p))
    return out


def test_dashboard_renders_and_never_writes_results(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("PUF_TWIN_DASHBOARD_DIR", str(tmp_path))
    before = _results_snapshot()
    at = AppTest.from_file(APP, default_timeout=300).run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.tabs) == 7
    at.button(key="sec_run").click().run()                 # interactive oracle attack
    assert not at.exception, [e.value for e in at.exception]
    at.button(key="tw_save").click().run()                 # interactive save goes to the dashboard folder
    assert not at.exception
    assert any(f.endswith("_twin_device.json") for f in os.listdir(tmp_path))
    assert _results_snapshot() == before


def test_safe_write_refuses_results(tmp_path):
    spec = importlib.util.spec_from_file_location("dash_app", APP)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)                            # main() only runs under streamlit
    with pytest.raises(PermissionError):
        mod.safe_write(os.path.join(mod.RESULTS, "numbers.json"), {})
    with pytest.raises(PermissionError):
        mod.safe_write(os.path.join(mod.RESULTS, "sub", "x.json"), {})
    assert os.path.exists(mod.safe_write(str(tmp_path / "ok.json"), {"a": 1}))


def test_guided_dashboard_renders_and_never_writes_results(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("PUF_TWIN_DASHBOARD_DIR", str(tmp_path))
    before = _results_snapshot()
    at = AppTest.from_file(GUIDED, default_timeout=300).run()
    assert not at.exception, [e.value for e in at.exception]
    assert len(at.tabs) == 5
    assert len(at.metric) >= 5
    at.selectbox(key="sec_cm").select("header policy").run()
    at.button(key="sec_run").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert any("not recovered" in s.value for s in at.success)
    at.slider(key="wi_T").set_value(5).run()
    assert not at.exception
    assert _results_snapshot() == before


def test_guided_safe_write_refuses_results(tmp_path):
    spec = importlib.util.spec_from_file_location("dash_guided", GUIDED)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with pytest.raises(PermissionError):
        mod.safe_write(os.path.join(mod.RESULTS, "numbers.json"), {})
