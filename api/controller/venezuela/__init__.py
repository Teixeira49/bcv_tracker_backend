"""Sub-routers del dominio Venezuela ensamblados bajo ``/venezuela`` (issue #181)."""

from fastapi import APIRouter

from api.controller.venezuela.history import router as history_router
from api.controller.venezuela.live import router as live_router
from api.controller.venezuela.sync import router as sync_router

# El prefijo de versión (`/api/v1`) lo aporta main.py al incluir el router de v1.
router = APIRouter()
router.include_router(live_router)
router.include_router(sync_router)
router.include_router(history_router)

__all__ = ["router"]
