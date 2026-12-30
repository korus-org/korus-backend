from datetime import date

from app.core.clock import KST, now, today


def test_now_uses_kst_timezone() -> None:
    current = now()

    assert current.tzinfo == KST


def test_today_returns_kst_date() -> None:
    assert isinstance(today(), date)
    assert today() == now().date()
