class OcrError(Exception):
    """OCR 처리 과정에서 발생하는 기본 예외입니다."""

    code: str = "ocr_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code


class OcrConfigError(OcrError):
    """CLOVA OCR 접속 설정이 비어 있거나 올바르지 않을 때 발생합니다."""

    code = "ocr_config_error"


class OcrInvalidFileError(OcrError):
    """지원하지 않는 이미지 형식이거나 빈 파일일 때 발생합니다."""

    code = "invalid_file"


class OcrFileTooLargeError(OcrError):
    """이미지 크기가 허용 제한을 초과했을 때 발생합니다."""

    code = "file_too_large"


class OcrTimeoutError(OcrError):
    """CLOVA OCR 응답 시간이 초과되었을 때 발생합니다."""

    code = "ocr_timeout"


class OcrUpstreamError(OcrError):
    """CLOVA OCR 서버 오류 또는 응답 해석 실패 시 발생합니다."""

    code = "ocr_upstream_error"
