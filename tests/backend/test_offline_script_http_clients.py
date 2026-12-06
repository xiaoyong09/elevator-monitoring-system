import argparse


def test_deployment_preflight_uses_no_proxy_opener(monkeypatch):
    calls = []

    def fake_proxy_handler(config):
        calls.append(("proxy", config))
        return ("proxy", config)

    def fake_build_opener(handler):
        calls.append(("opener", handler))
        return object()

    monkeypatch.setattr("scripts.deployment_preflight.ProxyHandler", fake_proxy_handler)
    monkeypatch.setattr("scripts.deployment_preflight.build_opener", fake_build_opener)

    from scripts.deployment_preflight import DeploymentPreflightRunner

    args = argparse.Namespace(
        base_url="http://127.0.0.1:8000",
        timeout=1.0,
        report_json="",
    )
    runner = DeploymentPreflightRunner(args)

    assert calls == [("proxy", {}), ("opener", ("proxy", {}))]
    assert runner.opener is not None


def test_pilot_smoke_uses_no_proxy_opener(monkeypatch):
    calls = []

    def fake_proxy_handler(config):
        calls.append(("proxy", config))
        return ("proxy", config)

    def fake_build_opener(handler):
        calls.append(("opener", handler))
        return object()

    monkeypatch.setattr("scripts.pilot_smoke.ProxyHandler", fake_proxy_handler)
    monkeypatch.setattr("scripts.pilot_smoke.build_opener", fake_build_opener)

    from scripts.pilot_smoke import PilotSmokeRunner

    args = argparse.Namespace(
        base_url="http://127.0.0.1:8000",
        timeout=1.0,
        operator_token="",
    )
    runner = PilotSmokeRunner(args)

    assert calls == [("proxy", {}), ("opener", ("proxy", {}))]
    assert runner.opener is not None
