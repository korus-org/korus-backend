"""공용 파일 업로드의 확장자와 매직바이트 형식을 검증합니다."""

import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from app.features.files.exceptions import InvalidFileError

HEADER_READ_BYTES = 16
ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
OLE2_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

ALLOWED_EXTENSIONS: dict[str, tuple[str, str]] = {
    ".jpg": ("jpg", "image/jpeg"),
    ".jpeg": ("jpg", "image/jpeg"),
    ".png": ("png", "image/png"),
    ".webp": ("webp", "image/webp"),
    ".tiff": ("tiff", "image/tiff"),
    ".tif": ("tiff", "image/tiff"),
    ".pdf": ("pdf", "application/pdf"),
    ".hwp": ("hwp", "application/x-hwp"),
    ".hwpx": ("hwpx", "application/hwp+zip"),
    ".xlsx": (
        "xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ),
    ".docx": (
        "docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
}


@dataclass(frozen=True)
class CheckedFileFormat:
    """검증이 완료된 파일의 정규화 확장자와 MIME 타입입니다."""

    extension: str
    content_type: str


def _is_matching_binary_header(extension: str, header: bytes) -> bool:
    if extension == "jpg":
        return header.startswith(b"\xff\xd8\xff")
    if extension == "png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if extension == "webp":
        return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    if extension == "tiff":
        return header.startswith((b"II*\x00", b"MM\x00*"))
    if extension == "pdf":
        return header.startswith(b"%PDF-")
    if extension == "hwp":
        return header.startswith(OLE2_SIGNATURE)
    if extension in {"hwpx", "xlsx", "docx"}:
        return header.startswith(ZIP_SIGNATURES)
    return False


def _is_matching_zip_document(extension: str, file_obj: BinaryIO) -> bool:
    """ZIP 기반 문서(hwpx·xlsx·docx)의 내부 구조가 확장자와 일치하는지 확인합니다."""
    file_obj.seek(0)
    try:
        with zipfile.ZipFile(file_obj) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile:
        return False
    finally:
        file_obj.seek(0)

    if extension == "hwpx":
        return "version.xml" in names or any(
            name.startswith("Contents/") for name in names
        )
    if extension == "xlsx":
        return "[Content_Types].xml" in names and any(
            name.startswith("xl/") for name in names
        )
    if extension == "docx":
        return "[Content_Types].xml" in names and any(
            name.startswith("word/") for name in names
        )
    return False


def check_file_format(
    filename: str | None,
    file_obj: BinaryIO,
) -> CheckedFileFormat:
    """확장자와 파일 매직바이트를 함께 검사해 허용된 형식인지 확인합니다."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise InvalidFileError(
            code="unsupported_file_type",
            message="허용되지 않는 파일 형식입니다.",
        )

    extension, content_type = ALLOWED_EXTENSIONS[suffix]

    file_obj.seek(0)
    header = file_obj.read(HEADER_READ_BYTES)
    file_obj.seek(0)

    if not header:
        raise InvalidFileError(
            code="empty_file",
            message="빈 파일은 업로드할 수 없습니다.",
        )

    if not _is_matching_binary_header(extension, header):
        raise InvalidFileError(
            code="invalid_file_signature",
            message="허용되지 않는 파일 형식입니다.",
        )

    if extension in {"hwpx", "xlsx", "docx"} and not _is_matching_zip_document(
        extension,
        file_obj,
    ):
        raise InvalidFileError(
            code="invalid_file_signature",
            message="허용되지 않는 파일 형식입니다.",
        )

    return CheckedFileFormat(extension=extension, content_type=content_type)
