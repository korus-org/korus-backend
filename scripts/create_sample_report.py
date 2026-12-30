"""Swagger에서 측정값 API를 시험할 빈 보고서를 로컬 DB에 만듭니다.

보고서 만들기 API(기능 12)가 생기기 전까지 씁니다.
    uv run python -m scripts.create_sample_report
"""

from app.db.session import close_engine, get_session_factory
from app.db.tables.reports import Report


def create_sample_report() -> int:
    with get_session_factory()() as session:
        report = Report()
        session.add(report)
        session.commit()
        return report.id


if __name__ == "__main__":
    print(f"report_id: {create_sample_report()}")
    close_engine()
