"""보고서 기능에서 발생하는 예외입니다."""


class ReportError(Exception):
    """보고서 처리 중 발생하는 기본 예외입니다."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class InvalidReadingError(ReportError):
    """확정 측정값의 입력이 규칙에 어긋날 때 발생합니다."""


class ReadingFileNotFoundError(ReportError):
    """측정값의 근거 사진이 저장된 파일 목록에 없을 때 발생합니다."""


class ReportDatabaseError(ReportError):
    """보고서 데이터를 DB에서 읽거나 쓰지 못할 때 발생합니다."""
