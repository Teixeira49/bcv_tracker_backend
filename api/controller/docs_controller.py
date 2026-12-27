from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response
from pathlib import Path

from api.openapi.swagger_theme import get_custom_swagger_html
from api.openapi.redoc_theme import get_custom_redoc_html

router = APIRouter()

@router.get("/docs", include_in_schema=False)
async def custom_swagger_ui_html(request: Request):
    """Sirve la UI de Swagger personalizada (tema oscuro) de la API."""
    # Accedemos a la instancia de FastAPI a través de request.app
    return get_custom_swagger_html(request.app)

@router.get("/redoc", include_in_schema=False)
async def custom_redoc_ui_html(request: Request):
    """Sirve la UI de ReDoc personalizada de la API."""
    return get_custom_redoc_html(request.app)

STATIC_DIR = Path(__file__).parent.parent / "static"


def _static_asset_response(filename: str, media_type: str) -> FileResponse | Response:
    """Sirve un asset estático desde ``api/static``, o 204 si no existe."""
    file_path = STATIC_DIR / filename
    return (
        FileResponse(
            file_path,
            media_type=media_type,
            headers={"Cache-Control": "public, max-age=86400"},
        )
        if file_path.exists()
        else Response(status_code=204)
    )


@router.get("/favicon.ico", include_in_schema=False)
async def favicon():
    """Devuelve el favicon multi-resolución (.ico), o 204 si no existe el archivo."""
    return _static_asset_response("favicon.ico", "image/x-icon")


@router.get("/favicon.png", include_in_schema=False)
async def favicon_png():
    """Devuelve el favicon PNG de alta resolución (192x192), o 204 si no existe."""
    return _static_asset_response("favicon.png", "image/png")


@router.get("/apple-touch-icon.png", include_in_schema=False)
async def apple_touch_icon():
    """Devuelve el icono PNG para iOS/macOS (180x180), o 204 si no existe."""
    return _static_asset_response("apple-touch-icon.png", "image/png")


@router.get("/logo_center.svg", include_in_schema=False)
async def logo_center():
    """Devuelve el logo SVG usado por la documentación, o 204 si no existe."""
    return _static_asset_response("logo_center.svg", "image/svg+xml")
