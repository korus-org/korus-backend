"""파일 기능의 예외 클래스를 정의합니다."""


class FileError(Exception):
    """파일 업로드 및 조회 처리에서 발생하는 기본 예외입니다."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class InvalidFileError(FileError):
    """빈 파일이거나 허용되지 않는 파일 형식일 때 발생합니다."""


class FileTooLargeError(FileError):
    """허용된 최대 파일 크기를 초과했을 때 발생합니다."""


class FileStorageError(FileError):
    """파일 저장소 또는 데이터베이스 연동에 실패했을 때 발생합니다."""
