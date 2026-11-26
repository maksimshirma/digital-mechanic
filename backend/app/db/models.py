import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Enum, ForeignKey, Integer, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime, utcnow

SESSION_ID_PREFIX = "DS-"


class SessionStatus(enum.StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"


class EndReason(enum.StrEnum):
    TICKET = "ticket"
    MANUAL = "manual"
    SUPERSEDED = "superseded"


class SessionSource(enum.StrEnum):
    LIVE = "live"
    IMPORT = "import"


class PhotoKind(enum.StrEnum):
    STAND = "stand"
    CHAT = "chat"


class SpendKind(enum.StrEnum):
    LLM = "llm"
    ML = "ml"
    PLATE = "plate"


class DocumentStatus(enum.StrEnum):
    PROCESSING = "processing"
    READY = "ready"


def _enum(enum_class: type[enum.StrEnum]) -> Enum:
    # Строка с CHECK, а не нативный enum СУБД: одинаково в SQLite и PostgreSQL
    return Enum(
        enum_class,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda members: [member.value for member in members],
    )


def format_session_id(number: int) -> str:
    return f"{SESSION_ID_PREFIX}{number:06d}"


class Subscriber(Base):
    __tablename__ = "subscribers"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    limit_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))


class SpendRecord(Base):
    """Платный вызов подписчика: расход периода — сумма записей, отдельного счётчика нет."""

    __tablename__ = "spend_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    subscriber_id: Mapped[str] = mapped_column(ForeignKey("subscribers.id"), index=True)
    kind: Mapped[SpendKind] = mapped_column(_enum(SpendKind))
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    # Распознавание госномера идёт до сессии
    session_id: Mapped[int | None] = mapped_column(ForeignKey("sessions.id"), default=None)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)


class DiagnosticSession(Base):
    __tablename__ = "sessions"

    # Номер; `DS-000001` — его представление, отдельно не хранится
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vehicle_id: Mapped[str] = mapped_column(String(32), index=True)
    subscriber_id: Mapped[str] = mapped_column(ForeignKey("subscribers.id"))
    status: Mapped[SessionStatus] = mapped_column(
        _enum(SessionStatus), default=SessionStatus.ACTIVE
    )
    end_reason: Mapped[EndReason | None] = mapped_column(_enum(EndReason), default=None)
    source: Mapped[SessionSource] = mapped_column(_enum(SessionSource), default=SessionSource.LIVE)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)

    @property
    def public_id(self) -> str:
        return format_session_id(self.id)


class Check(Base):
    __tablename__ = "checks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), index=True)
    # session_id из контракта ML (`S-0005`); выдаёт пост, не наш id сессии
    ml_session_id: Mapped[str] = mapped_column(String(32), index=True)
    ml_response: Mapped[dict] = mapped_column(JSON)
    # Главный сценарий колонкой — для поиска и валидности; полный результат движка — JSON
    scenario: Mapped[str | None] = mapped_column(String(8), default=None)
    scenario_result: Mapped[dict | None] = mapped_column(JSON, default=None)
    checked_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class JournalStep(Base):
    __tablename__ = "journal_steps"
    __table_args__ = (
        UniqueConstraint("session_id", "position", name="uq_journal_steps_session_id_position"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"))
    position: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict] = mapped_column(JSON)


class Draft(Base):
    __tablename__ = "drafts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Один черновик на сессию
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), unique=True)
    # Последняя валидная проверка на момент подготовки; новая валидная проверка удаляет черновик
    check_id: Mapped[int | None] = mapped_column(ForeignKey("checks.id"), default=None)
    fields: Mapped[dict] = mapped_column(JSON)
    first_confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)
    second_confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, default=None)


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[str] = mapped_column(String(64), unique=True)
    # Не больше одной заявки на сессию
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), unique=True)
    check_id: Mapped[int] = mapped_column(ForeignKey("checks.id"))
    anomaly_type: Mapped[str] = mapped_column(String(8))
    body: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Photo(Base):
    __tablename__ = "photos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), index=True)
    kind: Mapped[PhotoKind] = mapped_column(_enum(PhotoKind))
    path: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class StubProgress(Base):
    __tablename__ = "stub_progress"

    vehicle_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    last_check_played: Mapped[bool] = mapped_column(Boolean, default=False)


class AppFlag(Base):
    """Переключатели приложения, которые меняются на ходу (демо-режим)."""

    __tablename__ = "app_flags"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[bool] = mapped_column(Boolean, default=False)


class Document(Base):
    """Руководство в библиотеке. Упавшая индексация записи не оставляет."""

    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Название или обозначение: одно поле, по нему ищутся дубли
    title: Mapped[str] = mapped_column(String(256))
    # Путь к PDF от папки данных приложения (`manuals/…` или `uploads/documents/…`)
    file_path: Mapped[str] = mapped_column(String(512))
    engine_models: Mapped[list[str]] = mapped_column(JSON)
    file_hash: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[DocumentStatus] = mapped_column(
        _enum(DocumentStatus), default=DocumentStatus.PROCESSING
    )
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    is_starter: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DocumentCitation(Base):
    """Документ процитирован в сессии (ответ агента или заявка): по ней он не удаляется."""

    __tablename__ = "document_citations"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "session_id", name="uq_document_citations_document_id_session_id"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
