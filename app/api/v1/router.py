from fastapi import APIRouter

# 기능별 라우터를 만들어 이 라우터에 include_router로 등록합니다.
router = APIRouter(prefix="/api/v1")
