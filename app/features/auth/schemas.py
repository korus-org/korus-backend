"""로그인과 회원가입 요청·응답의 데이터 모양을 Pydantic 모델로 적습니다."""

from pydantic import BaseModel, Field, field_validator


class RoleSummaryResponse(BaseModel):
    """사용자 응답에 포함되는 업무 직위 요약 정보입니다."""

    id: int = Field(description="직위 고유 번호")
    code: str = Field(description="직위 영문 코드 (예: technical_manager)")
    name: str = Field(description="화면 표시용 직위명 (예: 기술책임자(정))")


class UserResponse(BaseModel):
    """로그인·회원가입·내 정보 조회에서 반환하는 직원 계정 정보입니다."""

    id: int = Field(description="직원 고유 번호")
    username: str = Field(description="로그인 아이디")
    name: str = Field(description="직원 이름")
    is_admin: bool = Field(description="시스템 관리자 권한 여부")
    role: RoleSummaryResponse | None = Field(
        description="배정된 업무 직위 (가입 직후 미배정 상태이면 null)"
    )


class SignupRequest(BaseModel):
    """신규 직원 회원가입 요청입니다."""

    username: str = Field(
        min_length=3,
        max_length=64,
        pattern=r"^[a-z0-9][a-z0-9._-]{2,63}$",
        description="로그인 아이디 (영문 소문자·숫자로 시작, 3~64자의 영문 소문자·숫자·._-)",
    )
    password: str = Field(
        min_length=8,
        max_length=128,
        description="비밀번호 (8~128자)",
    )
    name: str = Field(
        min_length=1,
        max_length=100,
        description="직원 이름 (앞뒤 공백 제거 후 1~100자)",
    )

    @field_validator("name")
    @classmethod
    def check_name_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("직원 이름은 공백일 수 없습니다.")
        return cleaned


class LoginRequest(BaseModel):
    """아이디·비밀번호 로그인 요청입니다."""

    username: str = Field(
        min_length=1,
        max_length=64,
        description="로그인 아이디",
    )
    password: str = Field(
        min_length=1,
        max_length=128,
        description="비밀번호",
    )


class LogoutResponse(BaseModel):
    """로그아웃 응답입니다."""

    status: str = Field(default="ok", description="로그아웃 처리 결과 (ok)")
