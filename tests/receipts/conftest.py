"""小票测试的公共设置。"""
import pytest

import app.ai.client as ai_client


@pytest.fixture(autouse=True)
def no_package_options(monkeypatch):
    """按价格反推规格默认问不到(不真调 API), 保留识别时估的; 要测它的用例自己替换。"""
    async def unavailable(message):
        raise ai_client.AiError("not mocked")
    monkeypatch.setattr(ai_client, "generate_package_options_raw", unavailable)
