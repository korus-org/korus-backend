"""외부 호출 없이 OCR 테스트에서 함께 쓰는 이미지 시그니처와 응답 예시입니다."""

JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 16
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
TIFF_LE_BYTES = b"II*\x00" + b"\x00" * 16
TIFF_BE_BYTES = b"MM\x00*" + b"\x00" * 16

SAMPLE_CLOVA_RESPONSE = {
    "version": "V2",
    "requestId": "test-req-1",
    "timestamp": 1700000000000,
    "images": [
        {
            "uid": "uid-1",
            "name": "sem-image",
            "inferResult": "SUCCESS",
            "message": "SUCCESS",
            "convertedImageInfo": {
                "width": 1280,
                "height": 960,
                "pageIndex": 0,
                "longImage": False,
            },
            "fields": [
                {
                    "inferText": "JEOL",
                    "inferConfidence": 0.99,
                    "lineBreak": False,
                    "boundingPoly": {
                        "vertices": [
                            {"x": 10, "y": 900},
                            {"x": 70, "y": 900},
                            {"x": 70, "y": 920},
                            {"x": 10, "y": 920},
                        ]
                    },
                },
                {
                    "inferText": "15.0kV",
                    "inferConfidence": 0.96,
                    "lineBreak": False,
                    "boundingPoly": {
                        "vertices": [
                            {"x": 80, "y": 900},
                            {"x": 150, "y": 900},
                            {"x": 150, "y": 920},
                            {"x": 80, "y": 920},
                        ]
                    },
                },
                {
                    "inferText": "10um",
                    "inferConfidence": 0.78,
                    "lineBreak": True,
                    "boundingPoly": {
                        "vertices": [
                            {"x": 160, "y": 900},
                            {"x": 220, "y": 900},
                            {"x": 220, "y": 920},
                            {"x": 160, "y": 920},
                        ]
                    },
                },
                {
                    "inferText": "WD10.2mm",
                    "inferConfidence": 0.91,
                    "lineBreak": True,
                    "boundingPoly": {
                        "vertices": [
                            {"x": 10, "y": 930},
                            {"x": 110, "y": 930},
                            {"x": 110, "y": 950},
                            {"x": 10, "y": 950},
                        ]
                    },
                },
            ],
        }
    ],
}

INVALID_CLOVA_RESPONSE = {
    "images": [
        {
            "inferResult": "SUCCESS",
            "fields": [
                {"inferText": "private-text", "inferConfidence": "private-confidence"}
            ],
        }
    ]
}
