import io
import zipfile

import pytest

from app.features.files.exceptions import InvalidFileError
from app.features.files.format import check_file_format


def _make_zip(entries: dict[str, bytes]) -> io.BytesIO:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    buffer.seek(0)
    return buffer


@pytest.mark.parametrize(
    ("filename", "payload", "expected_ext", "expected_mime"),
    [
        ("sample.jpg", b"\xff\xd8\xff\xe0" + b"0" * 16, "jpg", "image/jpeg"),
        ("sample.JPEG", b"\xff\xd8\xff\xe1" + b"0" * 16, "jpg", "image/jpeg"),
        ("sample.png", b"\x89PNG\r\n\x1a\n" + b"0" * 16, "png", "image/png"),
        ("sample.webp", b"RIFF\x24\x00\x00\x00WEBPVP8 ", "webp", "image/webp"),
        ("sample.tiff", b"II*\x00\x08\x00\x00\x00", "tiff", "image/tiff"),
        ("sample.tif", b"MM\x00*\x00\x00\x00\x08", "tiff", "image/tiff"),
        ("report.pdf", b"%PDF-1.7\n1 0 obj", "pdf", "application/pdf"),
        (
            "form.hwp",
            b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 8,
            "hwp",
            "application/x-hwp",
        ),
    ],
)
def test_check_file_format_accepts_valid_binary_headers(
    filename: str,
    payload: bytes,
    expected_ext: str,
    expected_mime: str,
) -> None:
    checked = check_file_format(filename, io.BytesIO(payload))

    assert checked.extension == expected_ext
    assert checked.content_type == expected_mime


def test_check_file_format_accepts_valid_zip_documents() -> None:
    hwpx = _make_zip({"version.xml": b"<hv/>", "Contents/header.xml": b"<hh/>"})
    xlsx = _make_zip({"[Content_Types].xml": b"<t/>", "xl/workbook.xml": b"<wb/>"})
    docx = _make_zip({"[Content_Types].xml": b"<t/>", "word/document.xml": b"<doc/>"})

    assert check_file_format("doc.hwpx", hwpx).content_type == "application/hwp+zip"
    assert (
        check_file_format("sheet.xlsx", xlsx).content_type
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert (
        check_file_format("draft.docx", docx).content_type
        == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )


def test_check_file_format_rejects_empty_file() -> None:
    with pytest.raises(InvalidFileError) as exc_info:
        check_file_format("empty.png", io.BytesIO(b""))

    assert exc_info.value.code == "empty_file"


def test_check_file_format_rejects_unsupported_extension() -> None:
    with pytest.raises(InvalidFileError) as exc_info:
        check_file_format("script.exe", io.BytesIO(b"MZ\x90\x00"))

    assert exc_info.value.code == "unsupported_file_type"


def test_check_file_format_rejects_spoofed_magic_bytes() -> None:
    with pytest.raises(InvalidFileError) as exc_info:
        check_file_format("fake.jpg", io.BytesIO(b"not-a-real-jpeg"))

    assert exc_info.value.code == "invalid_file_signature"


def test_check_file_format_rejects_plain_zip_renamed_to_docx() -> None:
    plain_zip = _make_zip({"hello.txt": b"world"})

    with pytest.raises(InvalidFileError) as exc_info:
        check_file_format("fake.docx", plain_zip)

    assert exc_info.value.code == "invalid_file_signature"
