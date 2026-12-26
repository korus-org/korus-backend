from fastapi import APIRouter

from app.features.admin.router import router as admin_router
from app.features.approvals.router import router as approvals_router
from app.features.auth.router import router as auth_router
from app.features.chat.router import router as chat_router
from app.features.documents.router import router as documents_router
from app.features.files.router import router as files_router
from app.features.records.router import router as records_router
from app.features.regulations.router import router as regulations_router
from app.features.reports.router import router as reports_router
from app.features.revisions.router import router as revisions_router
from app.features.scores.router import router as scores_router
from app.features.tasks.router import router as tasks_router

# 기능 폴더를 새로 만들면 그 폴더의 router를 여기에 등록합니다.
router = APIRouter(prefix="/api/v1")
router.include_router(admin_router)
router.include_router(approvals_router)
router.include_router(auth_router)
router.include_router(chat_router)
router.include_router(documents_router)
router.include_router(files_router)
router.include_router(records_router)
router.include_router(regulations_router)
router.include_router(reports_router)
router.include_router(revisions_router)
router.include_router(scores_router)
router.include_router(tasks_router)
