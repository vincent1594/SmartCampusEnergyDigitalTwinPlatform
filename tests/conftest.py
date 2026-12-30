"""一般 API 測試略過登入;登入本身由 test_auth.py 驗證 (其中會拿掉這個略過)。"""
import pytest

from webapi.auth import require_user
from webapi.main import app


@pytest.fixture(autouse=True)
def _logged_in():
    app.dependency_overrides[require_user] = lambda: "admin"
    yield
    app.dependency_overrides.clear()
