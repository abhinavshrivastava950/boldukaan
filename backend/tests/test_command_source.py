from types import SimpleNamespace

import pytest


@pytest.mark.parametrize("source", ["flow", "share", "offline", "link"])
def test_command_route_passes_new_sources(source, monkeypatch, tmp_path):
    monkeypatch.setenv("BOLDUKAAN_DB", str(tmp_path / "source-test.db"))
    from app import main

    received = []

    def handle(text, actual_source, request_id, language, *, pending_id=None):
        received.append((text, actual_source, request_id, language, pending_id))
        return {"ok": True}

    # Since stage 4 the route receives the selected shop (multi-shop) as a dependency.
    command = main.Command(text="kitna hua", source=source, id="example-id", language="hi-IN", pending_id="review-id")
    assert main.command(command, SimpleNamespace(handle=handle)) == {"ok": True}
    assert received == [("kitna hua", source, "example-id", "hi-IN", "review-id")]

