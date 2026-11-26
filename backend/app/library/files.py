from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from app.library.service import DocumentLibrary

router = APIRouter(tags=["files"])


def _library(request: Request) -> DocumentLibrary:
    return request.app.state.library


@router.get("/documents/{document_id}/file")
def document_file(request: Request, document_id: str) -> FileResponse:
    """PDF для просмотра в браузере; страницу открывает `#page=N` в ссылке. Архивные тоже."""
    path = _library(request).document_file(document_id)
    if path is None:
        raise HTTPException(404, "Документ не найден")
    return FileResponse(
        path, media_type="application/pdf", headers={"Content-Disposition": "inline"}
    )


@router.get("/figures/{figure_id}")
def figure_file(request: Request, figure_id: str) -> FileResponse:
    path = _library(request).figure_file(figure_id)
    if path is None:
        raise HTTPException(404, "Рисунок не найден")
    return FileResponse(path, media_type="image/png")
