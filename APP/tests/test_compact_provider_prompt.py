

from ai_provider.service import AIProviderService


def test_provider_payload_caps_local_and_cloud_tokens():
    base = {"model": "model", "max_output_tokens": 16384, "thinking_mode": "disabled"}
    local = AIProviderService._request_payload("prompt", {**base, "provider_id": "local"})
    cloud = AIProviderService._request_payload("prompt", {**base, "provider_id": "custom"})
    assert local["max_tokens"] == 6144
    assert local["chat_template_kwargs"] == {"enable_thinking": False}
    assert cloud["max_tokens"] == 8192
    assert "chat_template_kwargs" not in cloud
