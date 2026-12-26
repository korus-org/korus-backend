import re

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings


class CorsSettings(BaseSettings):
    """프론트엔드 화면이 API를 부를 수 있게 허용하는 CORS 환경변수 설정입니다."""

    cors_allow_origins: str = Field(
        default="http://localhost:5173",
        description="API를 부를 수 있는 화면 주소 (여러 개는 쉼표로 구분)",
    )

    # 브라우저가 보내는 주소와 글자까지 같아야 통과하므로, 잘못 적으면 앱을 켤 때 바로 알립니다.
    # 로그인 쿠키를 허용하기 때문에 *를 쓰면 아무 사이트나 로그인한 사람의 데이터를 읽을 수 있습니다.
    @field_validator("cors_allow_origins")
    @classmethod
    def check_cors_allow_origins(cls, value: str) -> str:
        for origin in value.split(","):
            if not re.fullmatch(r"https?://[^/*\s]+", origin.strip()):
                raise ValueError(
                    "http://localhost:5173처럼 적습니다. *와 주소 끝의 /는 쓸 수 없습니다."
                )
        return value

    @property
    def cors_allow_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_allow_origins.split(",")]
