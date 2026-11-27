from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile

from app.access.guard import require_chief
from app.library.service import DocumentInUse, DocumentLibrary, DocumentNotFound, UploadRejected

router = APIRouter(prefix="/library", tags=["library"])


def _library(request: Request) -> DocumentLibrary:
    return request.app.state.library


@router.post("/documents", status_code=202, dependencies=[Depends(require_chief)])
def upload_document(
    request: Request,
    file: UploadFile,
    title: Annotated[str, Form()],
    engine_models: Annotated[list[str], Form()],
) -> dict[str, str]:
    try:
        document_id = _library(request).upload(file.file, title, engine_models)
    except UploadRejected as error:
        raise HTTPException(error.status_code, error.reason) from None
    return {"id": document_id, "status": "processing"}


@router.get("/uploads/{document_id}")
def upload_status(request: Request, document_id: str) -> dict[str, str | None]:
    outcome = _library(request).outcome(document_id)
    if outcome is None:
        raise HTTPException(404, "Загрузка не найдена")
    return {"id": outcome.document_id, "status": outcome.status, "reason": outcome.reason}


@router.get("/documents")
def list_documents(request: Request) -> list[dict]:
    return [
        {
            "id": d.id,
            "title": d.title,
            "engine_models": d.engine_models,
            "pages": _library(request).page_count(d.id),
            "status": d.status.value,
            "archived": d.archived,
            "is_starter": d.is_starter,
        }
        for d in _library(request).documents()
    ]


@router.post(
    "/documents/{document_id}/archive", status_code=204, dependencies=[Depends(require_chief)]
)
def archive_document(request: Request, document_id: str) -> None:
    try:
        _library(request).archive(document_id)
    except DocumentNotFound:
        raise HTTPException(404, "Документ не найден") from None


@router.post(
    "/documents/{document_id}/restore", status_code=204, dependencies=[Depends(require_chief)]
)
def restore_document(request: Request, document_id: str) -> None:
    try:
        _library(request).restore(document_id)
    except DocumentNotFound:
        raise HTTPException(404, "Документ не найден") from None


@router.delete("/documents/{document_id}", status_code=204, dependencies=[Depends(require_chief)])
def delete_document(request: Request, document_id: str) -> None:
    try:
        _library(request).delete(document_id)
    except DocumentNotFound:
        raise HTTPException(404, "Документ не найден") from None
    except DocumentInUse as error:
        raise HTTPException(409, error.reason) from None
