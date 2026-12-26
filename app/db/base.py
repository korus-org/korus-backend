from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """모든 DB 표 모델이 상속하는 SQLAlchemy 기본 클래스입니다."""
