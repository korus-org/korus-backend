"""로그인·회원가입·인증 처리 중 발생하는 예외입니다."""


class AuthError(Exception):
    """인증 기능의 기본 예외입니다."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


class AuthConfigError(AuthError):
    """JWT 서명 키 등 필수 인증 설정이 누락되었거나 올바르지 않을 때 발생합니다."""


class AuthDatabaseError(AuthError):
    """인증 관련 DB 읽기·쓰기에 실패했을 때 발생합니다."""


class DuplicateUsernameError(AuthError):
    """이미 사용 중인 로그인 아이디로 가입을 시도했을 때 발생합니다."""


class InvalidCredentialsError(AuthError):
    """아이디·비밀번호가 틀리거나 잠긴·비활성 계정으로 로그인할 때 발생합니다."""


class InvalidTokenError(AuthError):
    """액세스 토큰이 없거나 만료·위조되었거나 계정이 비활성 상태일 때 발생합니다."""
