import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_comma_separated_origins_become_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "CORS_ALLOW_ORIGINS", "http://localhost:5173, https://app.example.com"
    )

    assert Settings(_env_file=None).cors_allow_origin_list == [
        "http://localhost:5173",
        "https://app.example.com",
    ]


@pytest.mark.parametrize(
    "value", ["", "*", "https://*.example.com", "app.example.com", "https://a.com/"]
)
def test_wrong_origin_stops_app_start(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("CORS_ALLOW_ORIGINS", value)

    with pytest.raises(ValidationError, match="http://localhost:5173처럼"):
        Settings(_env_file=None)
