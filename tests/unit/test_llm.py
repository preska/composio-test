"""The Claude client's translation to and from the Messages API. No network."""

from types import SimpleNamespace

from helpdesk.gateway import tools
from helpdesk.llm import Claude, from_claude, to_claude_messages

THINK = {"type": "thinking", "thinking": "", "signature": "sig"}
USE = {"type": "tool_use", "id": "toolu_1", "name": "get_record", "input": {"employee_id": "E1010", "field": "title"}}


def test_raw_blocks_go_back_unchanged_and_results_pair_by_id():
    a = from_claude([THINK, USE])
    assert a["tool_calls"][0]["id"] == "toolu_1"
    system, msgs = to_claude_messages(
        [
            {"role": "system", "content": "S"},
            {"role": "user", "content": "hi"},
            a,
            {"role": "tool", "tool_call_id": "toolu_1", "content": "{}"},
        ]
    )
    assert system == "S"
    assert msgs[1]["content"] == [THINK, USE]  # thinking block kept, in order
    assert msgs[2]["content"][0] == {"type": "tool_result", "tool_use_id": "toolu_1", "content": "{}"}


def test_operator_messages_after_the_start_stay_system_messages():
    system, msgs = to_claude_messages(
        [{"role": "system", "content": "S"}, {"role": "user", "content": "hi"}, {"role": "system", "content": "D"}]
    )
    assert system == "S" and msgs[-1] == {"role": "system", "content": "D"}


def test_scripted_tool_calls_without_ids_get_matching_ids():
    _, msgs = to_claude_messages(
        [
            {"role": "user", "content": "hi"},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "get_record", "arguments": "{}"}}]},
            {"role": "tool", "content": "{}"},
        ]
    )
    assert msgs[2]["content"][0]["tool_use_id"] == msgs[1]["content"][0]["id"]


class FakeClient:
    def __init__(self):
        self.bodies = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **body):
        self.bodies.append(body)
        block = SimpleNamespace(to_dict=lambda mode: {"type": "text", "text": "ok"})
        usage = SimpleNamespace(input_tokens=10, cache_read_input_tokens=0, cache_creation_input_tokens=0, output_tokens=2)
        return SimpleNamespace(content=[block], usage=usage, stop_reason="end_turn", stop_details=None)


def test_withheld_tools_are_still_sent_with_tool_choice_none():
    fake = FakeClient()
    llm = Claude("claude-opus-5-5", client=fake)
    schemas = [tools.SCHEMAS["get_record"]]
    llm.chat([{"role": "user", "content": "hi"}], tools=schemas)
    r = llm.chat([{"role": "user", "content": "hi"}], tools=schemas, allow_tools=False)
    on, off = fake.bodies
    assert on["tools"] == off["tools"] and on["tools"][0]["strict"] is True
    assert on["tool_choice"] == {"type": "auto"} and off["tool_choice"] == {"type": "none"}
    assert off["fallbacks"] == "default" and "temperature" not in off
    assert r.message["content"] == "ok" and r.prompt_tokens == 10


def test_haiku_requests_send_no_fallbacks():
    fake = FakeClient()
    Claude("claude-haiku-5-5", client=fake).chat([{"role": "user", "content": "hi"}])
    assert "fallbacks" not in fake.bodies[0] and "betas" not in fake.bodies[0]


def test_check_reports_missing_credentials_as_a_configuration_error():
    import pytest

    from helpdesk.llm import ModelNotConfigured

    def no_auth(model):
        raise TypeError("Could not resolve authentication method")

    client = SimpleNamespace(models=SimpleNamespace(retrieve=no_auth))
    with pytest.raises(ModelNotConfigured):
        Claude("claude-haiku-5-5", client=client).check()


class DownClient:
    def __init__(self):
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **body):
        import anthropic
        import httpx

        raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://example.invalid"))


def test_an_unreachable_provider_passes_the_call_to_the_next_one():
    from helpdesk.llm import Provider

    backup = FakeClient()
    llm = Claude(providers=[Provider("anthropic", "claude-haiku-5-5"), Provider("bedrock", "bedrock-haiku-id", "us-west-2")])
    llm._clients = {0: DownClient(), 1: backup}
    r = llm.chat([{"role": "user", "content": "hi"}])
    assert r.message["content"] == "ok" and llm.served_by == {"bedrock": 1}
    assert backup.bodies[0]["model"] == "bedrock-haiku-id"  # each provider gets its own model ID


def test_all_providers_down_is_model_unavailable():
    import pytest

    from helpdesk.llm import ModelUnavailable, Provider

    llm = Claude(providers=[Provider("anthropic", "claude-haiku-5-5")])
    llm._clients = {0: DownClient()}
    with pytest.raises(ModelUnavailable):
        llm.chat([{"role": "user", "content": "hi"}])


def test_a_cloud_provider_without_its_sdk_extra_is_a_configuration_error(monkeypatch):
    import builtins

    import pytest

    from helpdesk.llm import ModelNotConfigured, Provider

    real = builtins.__import__

    def no_botocore(name, *a, **k):
        if name == "botocore":
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_botocore)
    with pytest.raises(ModelNotConfigured, match=r"anthropic\[bedrock\]"):
        Claude(providers=[Provider("bedrock", "id", "us-west-2")]).check()


def test_the_bedrock_model_id_picks_the_endpoint(monkeypatch):
    """anthropic.* goes to the Messages API; an inference profile goes to InvokeModel,
    which rejects the top-level cache_control field."""
    import sys

    import anthropic

    from helpdesk.llm import Provider

    monkeypatch.setitem(sys.modules, "botocore", object())
    for name in ("AnthropicBedrockMantle", "AnthropicBedrock"):
        monkeypatch.setattr(anthropic, name, lambda name=name, **kw: name)
    ids = {"anthropic.claude-haiku-5-5": "AnthropicBedrockMantle", "us.anthropic.claude-haiku-5-5": "AnthropicBedrock"}
    for model, client in ids.items():
        p = Provider("bedrock", model, "us-west-2")
        assert p.client(1.0) == client
        fake = FakeClient()
        llm = Claude(providers=[p])
        llm._clients = {0: fake}
        llm.chat([{"role": "user", "content": "hi"}])
        assert ("cache_control" in fake.bodies[0]) == (client == "AnthropicBedrockMantle")
