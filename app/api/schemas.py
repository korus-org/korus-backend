"""여러 API가 함께 쓰는 응답의 데이터 모양을 적습니다."""

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    detail: str = Field(description="오류를 설명하는 한국어 문장")
