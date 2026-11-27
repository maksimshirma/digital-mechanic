import hashlib
import logging
import queue
import re
import shutil
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import pymupdf
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config.manuals import ManualsConfig
from app.db.models import Document, DocumentCitation, DocumentStatus
from app.rag.embeddings import Embedder
from app.rag.pages import NoTextLayerError
from app.rag.parsing import PARSE_VERSION
from app.rag.starter import DataDirs, index_pdf, stage_manual, starter_document_id
from app.rag.store import IndexStore

log = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 150 * 1024 * 1024
PDF_SIGNATURE = b"%PDF-"
READ_CHUNK = 1024 * 1024
DOCUMENTS_SUBDIR = "documents"  # data/uploads/documents/: рядом лежат фото сессий


class DocumentNotFound(Exception):
    pass


class DocumentInUse(Exception):
    """Документ нельзя удалить: на него есть ссылки или он стартовый."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class UploadRejected(Exception):
    """Загрузка отклонена при приёме; запись и файл не созданы."""

    def __init__(self, reason: str, status_code: int = 422) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status_code = status_code


@dataclass(frozen=True)
class UploadOutcome:
    document_id: str
    status: str  # processing / ready / failed
    reason: str | None = None


_FIGURE_ID = re.compile(r"([\w-]+)~([\w-]+)")


def _normalize_title(title: str) -> str:
    return " ".join(title.split()).casefold()


class DocumentLibrary:
    """Библиотека руководств: загрузка, фоновая индексация по одной, жизненный цикл документа."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        store: IndexStore,
        embedder: Embedder,
        dirs: DataDirs,
        fleet_models: set[str],
        max_bytes: int = MAX_UPLOAD_BYTES,
    ) -> None:
        self._session_factory = session_factory
        self._store = store
        self._embedder = embedder
        self._dirs = dirs
        self._fleet_models = fleet_models
        self._max_bytes = max_bytes
        self._lock = threading.Lock()
        self._queue: queue.Queue[Callable[[], None] | None] = queue.Queue()
        self._outcomes: dict[str, UploadOutcome] = {}
        self._worker: threading.Thread | None = None

    # --- жизненный цикл фонового воркера -------------------------------------------------

    def start(self) -> None:
        if self._worker is None:
            self._worker = threading.Thread(target=self._work, name="indexing", daemon=True)
            self._worker.start()

    def stop(self) -> None:
        if self._worker is not None:
            self._queue.put(None)
            self._worker.join(timeout=5)
            self._worker = None

    def wait_idle(self) -> None:
        """Ждёт, пока очередь индексации опустеет (для тестов и остановки)."""
        self._queue.join()

    # --- приём загрузки ------------------------------------------------------------------

    def upload(self, stream: BinaryIO, title: str, engine_models: list[str]) -> str:
        title = " ".join(title.split())
        if not title:
            raise UploadRejected("Укажите название или обозначение документа")
        if not engine_models:
            raise UploadRejected("Выберите хотя бы одну модель двигателя")
        unknown = [m for m in engine_models if m not in self._fleet_models]
        if unknown:
            raise UploadRejected(f"Модели нет в парке: {', '.join(unknown)}")

        document_id = uuid.uuid4().hex
        directory = self._dirs.uploads / DOCUMENTS_SUBDIR
        directory.mkdir(parents=True, exist_ok=True)
        partial = directory / f"{document_id}.pdf.part"
        digest = self._save(stream, partial)
        try:
            with self._lock:
                self._reject_duplicate(title, digest)
                target = directory / f"{document_id}.pdf"
                partial.replace(target)
                with self._session_factory() as db:
                    db.add(
                        Document(
                            id=document_id,
                            title=title,
                            file_path=str(target.relative_to(self._dirs.root)),
                            engine_models=list(dict.fromkeys(engine_models)),
                            file_hash=digest,
                            status=DocumentStatus.PROCESSING,
                        )
                    )
                    db.commit()
        finally:
            partial.unlink(missing_ok=True)
        self._outcomes[document_id] = UploadOutcome(document_id, "processing")
        self._queue.put(lambda: self._index(document_id))
        return document_id

    def _save(self, stream: BinaryIO, target: Path) -> str:
        digest = hashlib.sha256()
        size = 0
        try:
            with target.open("wb") as out:
                while chunk := stream.read(READ_CHUNK):
                    if size == 0 and not chunk.startswith(PDF_SIGNATURE):
                        raise UploadRejected("Принимаются только PDF-файлы")
                    size += len(chunk)
                    if size > self._max_bytes:
                        limit_mb = self._max_bytes // (1024 * 1024)
                        raise UploadRejected(f"Файл больше {limit_mb} МБ", 413)
                    digest.update(chunk)
                    out.write(chunk)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        if size == 0:
            target.unlink(missing_ok=True)
            raise UploadRejected("Принимаются только PDF-файлы")
        return digest.hexdigest()

    def _reject_duplicate(self, title: str, digest: str) -> None:
        with self._session_factory() as db:
            live = db.scalars(select(Document).where(Document.archived.is_(False))).all()
        for existing in live:
            if _normalize_title(existing.title) == _normalize_title(title):
                raise UploadRejected(f"Документ «{existing.title}» уже есть в библиотеке", 409)
            if existing.file_hash == digest:
                raise UploadRejected(f"Этот файл уже загружен как «{existing.title}»", 409)

    # --- фоновая индексация --------------------------------------------------------------

    def _work(self) -> None:
        while True:
            job = self._queue.get()
            try:
                if job is None:
                    return
                try:
                    job()
                except Exception:
                    log.exception("фоновая задача библиотеки упала")
            finally:
                self._queue.task_done()

    def _index(self, document_id: str) -> None:
        with self._session_factory() as db:
            document = db.get(Document, document_id)
            path = self._dirs.root / document.file_path
            models = tuple(document.engine_models)
            title = document.title
        try:
            index_pdf(path, document_id, models, self._store, self._embedder, self._dirs, title)
        except NoTextLayerError as error:
            self._fail(document_id, str(error))
        except Exception:
            log.exception("индексация документа не удалась: %s", document_id)
            self._fail(document_id, "Не удалось разобрать PDF")
        else:
            with self._session_factory() as db:
                db.get(Document, document_id).status = DocumentStatus.READY
                db.commit()
            self._outcomes[document_id] = UploadOutcome(document_id, "ready")

    def _fail(self, document_id: str, reason: str) -> None:
        """Упавшая индексация не оставляет ни записи, ни файла; причина остаётся в памяти."""
        self.discard_files(document_id)
        with self._session_factory() as db:
            document = db.get(Document, document_id)
            if document is not None:
                db.delete(document)
                db.commit()
        self._outcomes[document_id] = UploadOutcome(document_id, "failed", reason)

    def discard_files(self, document_id: str) -> None:
        """Удаляет PDF, рисунки и фрагменты документа из индекса."""
        (self._dirs.uploads / DOCUMENTS_SUBDIR / f"{document_id}.pdf").unlink(missing_ok=True)
        shutil.rmtree(self._dirs.figures / document_id, ignore_errors=True)
        self._store.remove_document(document_id)

    # --- стартовые документы -------------------------------------------------------------

    def start_starter(self, manuals: ManualsConfig, source_dir: Path) -> None:
        """Ставит в очередь сборку стартовых руководств: записи в библиотеке и индекс."""
        self._queue.put(lambda: self._build_starter(manuals, source_dir))

    def _build_starter(self, manuals: ManualsConfig, source_dir: Path) -> None:
        for entry in manuals.manuals:
            document_id = starter_document_id(entry.file)
            path = stage_manual(entry, source_dir, self._dirs)
            if path is None:
                continue
            with self._session_factory() as db:
                document = db.get(Document, document_id)
                if document is None:
                    db.add(
                        Document(
                            id=document_id,
                            title=entry.title,
                            file_path=str(path.relative_to(self._dirs.root)),
                            engine_models=list(entry.engine_models),
                            file_hash=hashlib.sha256(path.read_bytes()).hexdigest(),
                            status=DocumentStatus.PROCESSING,
                            is_starter=True,
                        )
                    )
                    db.commit()
            if not self._is_current(document_id):
                try:
                    index_pdf(
                        path,
                        document_id,
                        tuple(entry.engine_models),
                        self._store,
                        self._embedder,
                        self._dirs,
                        entry.title,
                    )
                except Exception:
                    log.exception("стартовое руководство не проиндексировано: %s", entry.file)
                    continue  # запись остаётся «обрабатывается», следующий старт достроит
            with self._session_factory() as db:
                db.get(Document, document_id).status = DocumentStatus.READY
                db.commit()

    def _is_current(self, document_id: str) -> bool:
        """Документ в индексе разобран текущей версией разбора."""
        return (
            self._store.has_document(document_id)
            and self._store.document_version(document_id) == PARSE_VERSION
        )

    def start_reindex(self) -> None:
        """Ставит в очередь пересборку загруженных документов, разобранных старой версией разбора.

        Пока документ ждёт пересборки, он остаётся готовым и находится прежними фрагментами.
        Ошибка пересборки оставляет прежние фрагменты: следующий старт попробует снова.
        """
        self._queue.put(self._reindex_outdated)

    def _reindex_outdated(self) -> None:
        with self._session_factory() as db:
            outdated = [
                (d.id, self._dirs.root / d.file_path, tuple(d.engine_models), d.title)
                for d in db.scalars(
                    select(Document).where(
                        Document.status == DocumentStatus.READY, Document.is_starter.is_(False)
                    )
                )
                if not self._is_current(d.id)
            ]
        for document_id, path, models, title in outdated:
            if not path.is_file():
                continue
            try:
                index_pdf(path, document_id, models, self._store, self._embedder, self._dirs, title)
            except Exception:
                log.exception("пересборка документа не удалась: %s", document_id)

    # --- архив, удаление, очистка ---------------------------------------------------------

    def archive(self, document_id: str) -> None:
        """Документ сразу исчезает из поиска; PDF и ссылки остаются."""
        with self._session_factory() as db:
            document = db.get(Document, document_id)
            if document is None:
                raise DocumentNotFound(document_id)
            document.archived = True
            db.commit()
        self._store.set_archived(document_id, True)

    def restore(self, document_id: str) -> None:
        """Документ из архива снова виден поиску агента."""
        with self._session_factory() as db:
            document = db.get(Document, document_id)
            if document is None:
                raise DocumentNotFound(document_id)
            document.archived = False
            db.commit()
        self._store.set_archived(document_id, False)

    def delete(self, document_id: str) -> None:
        """Полное удаление: запись, PDF, индекс. Только без ссылок и не для стартовых."""
        with self._session_factory() as db:
            document = db.get(Document, document_id)
            if document is None:
                raise DocumentNotFound(document_id)
            if document.is_starter:
                raise DocumentInUse("Стартовый документ можно только отправить в архив")
            cited = db.scalar(
                select(DocumentCitation.id).where(DocumentCitation.document_id == document_id)
            )
            if cited is not None:
                raise DocumentInUse("На документ есть ссылки, его можно только отправить в архив")
            file_path = self._dirs.root / document.file_path
            db.delete(document)
            db.commit()
        file_path.unlink(missing_ok=True)
        shutil.rmtree(self._dirs.figures / document_id, ignore_errors=True)
        self._store.remove_document(document_id)

    def purge_interrupted(self) -> int:
        """При старте: загруженные документы в статусе «обрабатывается» удаляются с файлами.

        Автоперезапуска нет: прерванную загрузку не восстановить, механик загружает заново.
        Стартовые документы не трогаем: их достраивает `start_starter`.
        """
        with self._session_factory() as db:
            stuck = db.scalars(
                select(Document).where(
                    Document.status == DocumentStatus.PROCESSING, Document.is_starter.is_(False)
                )
            ).all()
            ids = [d.id for d in stuck]
            for document in stuck:
                db.delete(document)
            db.commit()
        for document_id in ids:
            self.discard_files(document_id)
        return len(ids)

    # --- чтение --------------------------------------------------------------------------

    def outcome(self, document_id: str) -> UploadOutcome | None:
        return self._outcomes.get(document_id)

    def document_file(self, document_id: str) -> Path | None:
        """PDF документа, в том числе архивного; None, если записи или файла нет."""
        with self._session_factory() as db:
            document = db.get(Document, document_id)
            path = self._dirs.root / document.file_path if document else None
        return path if path is not None and path.is_file() else None

    def page_count(self, document_id: str) -> int | None:
        """Число страниц PDF; None, если файла нет или он не читается."""
        path = self.document_file(document_id)
        if path is None:
            return None
        try:
            with pymupdf.open(path) as pdf:
                return pdf.page_count
        except (pymupdf.FileDataError, RuntimeError):
            return None

    def figure_file(self, figure_id: str) -> Path | None:
        match = _FIGURE_ID.fullmatch(figure_id)
        if match is None:
            return None
        path = self._dirs.figures / match.group(1) / f"{match.group(2)}.png"
        return path if path.is_file() else None

    def searchable_documents(self, engine_model: str) -> dict[str, str]:
        """Готовые неархивные документы двигателя: id -> название; поиск ищет только в них."""
        with self._session_factory() as db:
            documents = db.scalars(
                select(Document).where(
                    Document.status == DocumentStatus.READY, Document.archived.is_(False)
                )
            ).all()
            return {d.id: d.title for d in documents if engine_model in d.engine_models}

    def documents(self) -> list[Document]:
        with self._session_factory() as db:
            documents = db.scalars(select(Document).order_by(Document.created_at)).all()
            db.expunge_all()
        return list(documents)
