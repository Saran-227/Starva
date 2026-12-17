"""Live integration tests with local Ollama instance (skipped if Ollama is offline)."""

import pytest
from starva.brain import OllamaBrain
from starva.config import load_config


@pytest.fixture
def live_brain():
    config = load_config()
    brain = OllamaBrain(
        base_url=config.ollama.base_url,
        model=config.ollama.model,
        request_timeout=30,
        connect_timeout=3,
    )
    if not brain.is_running():
        pytest.skip("Local Ollama instance is not running.")
    return brain


def test_live_ollama_status(live_brain):
    assert live_brain.is_running() is True
    models = live_brain.list_models()
    assert isinstance(models, list)
    assert len(models) > 0


def test_live_ollama_chat_short(live_brain):
    if not live_brain.model_exists():
        pytest.skip(f"Model {live_brain.model} not found in local Ollama.")
    response = live_brain.chat(
        messages=[{"role": "user", "content": "Reply with only the word 'PONG'"}],
        stream=False,
    )
    assert isinstance(response, str)
    assert len(response.strip()) > 0

