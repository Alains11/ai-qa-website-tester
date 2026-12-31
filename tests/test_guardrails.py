import pytest

from qa_agent.guardrails import GuardrailError, Guardrails


def test_allowlisted_host_passes() -> None:
    Guardrails(allowed_hosts=["localhost"]).check_url("http://localhost:3000/x")


def test_unlisted_host_blocked() -> None:
    with pytest.raises(GuardrailError):
        Guardrails(allowed_hosts=["localhost"]).check_url("https://evil.example.com")


def test_empty_allowlist_allows_any_host() -> None:
    assert Guardrails().host_allowed("https://staging.example.com")


def test_bad_scheme_blocked() -> None:
    with pytest.raises(GuardrailError):
        Guardrails().check_url("file:///etc/passwd")


def test_destructive_blocked_by_default() -> None:
    with pytest.raises(GuardrailError):
        Guardrails().check_action("click Delete account")


def test_destructive_allowed_when_opted_in() -> None:
    Guardrails(allow_destructive=True).check_action("click Checkout")


def test_safe_action_passes() -> None:
    Guardrails().check_action("click Learn more")


def test_step_cap_enforced() -> None:
    g = Guardrails(max_steps=2)
    assert g.consume_step() == 1
    assert g.consume_step() == 2
    with pytest.raises(GuardrailError):
        g.consume_step()
