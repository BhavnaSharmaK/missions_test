from __future__ import annotations

import pytest

from app.agent.google import __main__ as google_main


class FakeGoogleAgentService:
    def __init__(self, response: str = "fake response", *, should_raise: bool = False) -> None:
        self.queries: list[str] = []
        self.response = response
        self.should_raise = should_raise

    async def run(self, query: str) -> str:
        self.queries.append(query)
        if self.should_raise:
            raise RuntimeError("agent failed")
        return self.response


def test_main_uses_default_smoke_query(capsys: pytest.CaptureFixture[str]) -> None:
    service = FakeGoogleAgentService()
    teardown_calls = 0

    def teardown() -> None:
        nonlocal teardown_calls
        teardown_calls += 1

    google_main.main([], service_factory=lambda: service, teardown_fn=teardown)

    assert service.queries == [google_main.DEFAULT_QUERY]
    assert capsys.readouterr().out == "fake response\n"
    assert teardown_calls == 1


def test_main_uses_positional_query(capsys: pytest.CaptureFixture[str]) -> None:
    service = FakeGoogleAgentService("timeout answer")

    google_main.main(["My API times out"], service_factory=lambda: service, teardown_fn=lambda: None)

    assert service.queries == ["My API times out"]
    assert capsys.readouterr().out == "timeout answer\n"


def test_main_tears_down_when_agent_run_raises() -> None:
    service = FakeGoogleAgentService(should_raise=True)
    teardown_calls = 0

    def teardown() -> None:
        nonlocal teardown_calls
        teardown_calls += 1

    with pytest.raises(RuntimeError, match="agent failed"):
        google_main.main(["fail"], service_factory=lambda: service, teardown_fn=teardown)

    assert service.queries == ["fail"]
    assert teardown_calls == 1
