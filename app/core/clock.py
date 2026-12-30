"""기준 날짜와 한국 시간대(KST)를 제공합니다."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")


def now() -> datetime:
    """현재 한국 시각(KST)을 반환합니다."""
    return datetime.now(KST)


def today() -> date:
    """현재 한국 기준 날짜(KST)를 반환합니다."""
    return now().date()
