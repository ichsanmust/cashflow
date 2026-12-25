import json

import httpx
import httpx2
import pytest

from cashflow.ai.llm import AnthropicClient, LLMClient, LLMError

KEY = "sk-secret-123"


def _client(handler):
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return LLMClient("https://llm.test/v1/chat/completions", KEY, http=http)


async def test_chat_sends_openai_request_and_parses_result():
    seen = {}

    def handler(req: httpx.Request):
        seen["auth"] = req.headers["authorization"]
        seen["body"] = req.read().decode()
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}],
                                         "usage": {"prompt_tokens": 5, "completion_tokens": 2}})

    res = await _client(handler).chat("m1", "sys", "usr")
    assert res.text == "hi" and res.prompt_tokens == 5 and res.completion_tokens == 2
    assert seen["auth"] == f"Bearer {KEY}"
    assert '"temperature":0.2' in seen["body"].replace(" ", "")
    assert KEY not in seen["body"]


async def test_chat_error_does_not_leak_key():
    def handler(req):
        return httpx.Response(500, text="boom")

    with pytest.raises(LLMError) as ei:
        await _client(handler).chat("m", "s", "u")
    assert KEY not in str(ei.value)


async def test_chat_bad_shape_raises():
    with pytest.raises(LLMError):
        await _client(lambda r: httpx.Response(200, json={"nope": 1})).chat("m", "s", "u")


async def test_openai_payload_without_and_with_images():
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]})
    await _client(handler).chat("m", "s", "u")
    await _client(handler).chat("m", "s", "u", [b"a", b"b"])
    system = {"role": "system", "content": "s"}
    assert seen[0] == {"model": "m", "temperature": 0.2, "messages": [system, {"role": "user", "content": "u"}]}
    assert seen[1]["messages"] == [system, {"role": "user", "content": [
        {"type": "text", "text": "u"},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,YQ=="}},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,Yg=="}}]}]


# ---- Anthropic ------------------------------------------------------------------------------
def _msg(content, stop="end_turn"):
    return httpx2.Response(200, json={
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-x", "content": content,
        "stop_reason": stop, "stop_sequence": None,
        "usage": {"input_tokens": 5, "output_tokens": 7, "cache_read_input_tokens": 2, "cache_creation_input_tokens": 0}})


def _claude(handler):
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return AnthropicClient("https://api.anthropic.com", KEY, http=http)


async def test_anthropic_request_and_result():
    seen = {}

    def handler(req):
        seen.update(url=str(req.url), key=req.headers["authorization"], body=json.loads(req.content))
        return _msg([{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": "hi"}])
    res = await _claude(handler).chat("claude-x", "sys", "usr")
    assert (res.text, res.prompt_tokens, res.completion_tokens) == ("hi", 7, 7)
    assert seen["url"] == "https://api.anthropic.com/v1/messages" and seen["key"] == f"Bearer {KEY}"
    body = seen["body"]
    assert body.pop("max_tokens") >= 4000
    assert body == {"model": "claude-x", "system": "sys", "messages": [{"role": "user", "content": "usr"}]}


async def test_anthropic_images_come_before_text():
    seen = {}

    def handler(req):
        seen.update(json.loads(req.content))
        return _msg([{"type": "text", "text": "hi"}])
    await _claude(handler).chat("m", "s", "u", [b"a"])
    assert seen["messages"] == [{"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "YQ=="}},
        {"type": "text", "text": "u"}]}]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
async def test_anthropic_incomplete_answer_is_an_error(stop):
    with pytest.raises(LLMError, match=stop):
        await _claude(lambda r: _msg([{"type": "text", "text": '{"action": "LONG"}'}], stop)).chat("m", "s", "u")


async def test_anthropic_errors_do_not_leak_key_and_are_not_retried():
    calls = []

    def bad(req):
        calls.append(1)
        return httpx2.Response(500, json={"type": "error", "error": {"type": "api_error", "message": f"boom {KEY}"}})
    with pytest.raises(LLMError) as ei:
        await _claude(bad).chat("m", "s", "u")
    assert str(ei.value) == "AI HTTP 500" and ei.value.detail == "boom ***" and len(calls) == 1

    def down(req):
        raise httpx2.ConnectError(f"no {KEY}")
    with pytest.raises(LLMError) as ei:
        await _claude(down).chat("m", "s", "u")
    assert KEY not in str(ei.value) + ei.value.detail


@pytest.mark.parametrize("resp", [
    dict(text="<html>login</html>", headers={"content-type": "text/html"}),
    dict(text="{rusak", headers={"content-type": "application/json"}),
    dict(json={"content": [{"type": "text", "text": "x"}], "stop_reason": "end_turn"}),
    dict(json={"content": None, "stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}})])
async def test_malformed_anthropic_answers_become_llm_error(resp):
    with pytest.raises(LLMError):
        await _claude(lambda r: httpx2.Response(200, **resp)).chat("m", "s", "u")


@pytest.mark.parametrize("cls", [LLMClient, AnthropicClient])
async def test_unusable_url_becomes_llm_error(cls):
    with pytest.raises(LLMError):
        await cls("https://\u2603.com", KEY).chat("m", "s", "u")


@pytest.mark.parametrize("thinking,extra", [("auto", None), ("off", False), ("on", True)])
async def test_openai_thinking_switch(thinking, extra):
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "x"}}]})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        await LLMClient("https://llm.test/x", KEY, http=http, thinking=thinking).chat("m", "s", "u")
    assert seen[0].get("chat_template_kwargs") == (None if extra is None else {"enable_thinking": extra})


@pytest.mark.parametrize("thinking,extra", [("auto", None), ("off", "disabled"), ("on", "adaptive")])
async def test_anthropic_thinking_switch(thinking, extra):
    seen = []

    def handler(req):
        seen.append(json.loads(req.content))
        return _msg([{"type": "text", "text": "x"}])
    client = _claude(handler)
    client.thinking = thinking
    await client.chat("m", "s", "u")
    assert seen[0].get("thinking") == (None if extra is None else {"type": extra})
