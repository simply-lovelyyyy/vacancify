from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

StrArray = ARRAY(String(32))

# Полнотекстовый документ карточки: заголовок важнее компании, компания важнее описания.
# Конфигурация зашита в выражение, потому что generated column требует IMMUTABLE.
FTS_CONFIG = "russian"
SEARCH_TSV_EXPR = (
    f"setweight(to_tsvector('{FTS_CONFIG}'::regconfig, coalesce(title, '')), 'A') || "
    f"setweight(to_tsvector('{FTS_CONFIG}'::regconfig, coalesce(employer_name, '')), 'B') || "
    f"setweight(to_tsvector('{FTS_CONFIG}'::regconfig, coalesce(description, '')), 'C')"
)


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class City(Base):
    __tablename__ = "city"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    name_en: Mapped[str | None] = mapped_column(String(128))
    region: Mapped[str | None] = mapped_column(String(128))
    country: Mapped[str] = mapped_column(String(2), default="RU")
    population: Mapped[int | None] = mapped_column(Integer)
    # Коды города у источников: {"hh": "1", "trudvsem": "7700000000000", ...}
    external_ids: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)


class Employer(TimestampMixin, Base):
    __tablename__ = "employer"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(512))
    normalized_name: Mapped[str] = mapped_column(String(512), index=True)
    aliases: Mapped[list[str]] = mapped_column(ARRAY(String(512)), default=list)
    inn: Mapped[str | None] = mapped_column(String(12), unique=True)
    site_url: Mapped[str | None] = mapped_column(String(1024))
    careers_url: Mapped[str | None] = mapped_column(String(1024))
    ats_type: Mapped[str | None] = mapped_column(String(32))
    logo_url: Mapped[str | None] = mapped_column(String(1024))


class SalaryColumns:
    salary_from: Mapped[int | None] = mapped_column(Integer)
    salary_to: Mapped[int | None] = mapped_column(Integer)
    salary_currency: Mapped[str | None] = mapped_column(String(3))
    salary_gross: Mapped[bool | None] = mapped_column(Boolean)
    salary_period: Mapped[str | None] = mapped_column(String(16))
    # Приведено к рублям в месяц — для фильтра «зарплата от» и сортировки.
    # Для почасовой/посменной оплаты не заполняется: честно сравнить нельзя.
    salary_rub_from: Mapped[int | None] = mapped_column(Integer)
    salary_rub_to: Mapped[int | None] = mapped_column(Integer)


class FacetColumns:
    experience: Mapped[str | None] = mapped_column(String(8))
    relocation: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    schedule: Mapped[list[str]] = mapped_column(StrArray, default=list, server_default="{}")
    work_format: Mapped[list[str]] = mapped_column(StrArray, default=list, server_default="{}")
    employment: Mapped[list[str]] = mapped_column(StrArray, default=list, server_default="{}")
    # признаки мошенничества (app/quality/scam.py); пусто — объявление выглядит нормально
    risk_flags: Mapped[list[str]] = mapped_column(StrArray, default=list, server_default="{}")


class MergedVacancy(TimestampMixin, SalaryColumns, FacetColumns, Base):
    """Карточка, которую видит пользователь. Поиск идёт только по этой таблице."""

    __tablename__ = "merged_vacancy"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    title: Mapped[str] = mapped_column(String(512))
    normalized_title: Mapped[str] = mapped_column(String(512))
    employer_id: Mapped[int | None] = mapped_column(ForeignKey("employer.id"))
    employer_name: Mapped[str | None] = mapped_column(String(512))
    city_id: Mapped[int | None] = mapped_column(ForeignKey("city.id"))
    country: Mapped[str | None] = mapped_column(String(2))
    description: Mapped[str | None] = mapped_column(Text)
    snippet: Mapped[str | None] = mapped_column(String(600))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    has_company_site: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    source_count: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    search_tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed(SEARCH_TSV_EXPR, persisted=True), deferred=True
    )

    city: Mapped[City | None] = relationship(lazy="joined")
    postings: Mapped[list["Vacancy"]] = relationship(
        back_populates="merged", lazy="selectin", order_by="Vacancy.published_at"
    )

    __table_args__ = (
        Index("ix_merged_city_published", "city_id", "published_at"),
        Index("ix_merged_published", "published_at"),
        Index("ix_merged_country_published", "country", "published_at"),
        Index("ix_merged_salary", "salary_rub_from"),
        Index("ix_merged_schedule", "schedule", postgresql_using="gin"),
        Index("ix_merged_work_format", "work_format", postgresql_using="gin"),
        Index("ix_merged_employment", "employment", postgresql_using="gin"),
        Index("ix_merged_search_tsv", "search_tsv", postgresql_using="gin"),
        # Trigram-индекс для подсказок создаётся в миграции, если доступен pg_trgm.
    )


class Vacancy(TimestampMixin, SalaryColumns, FacetColumns, Base):
    """Одно объявление одного источника (то, что вернул адаптер после normalize)."""

    __tablename__ = "vacancy"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(String(128))
    source_url: Mapped[str] = mapped_column(String(2048))
    merged_id: Mapped[int | None] = mapped_column(
        ForeignKey("merged_vacancy.id", ondelete="SET NULL"), index=True
    )

    title: Mapped[str] = mapped_column(String(512))
    employer_id: Mapped[int | None] = mapped_column(ForeignKey("employer.id"))
    employer_name: Mapped[str | None] = mapped_column(String(512))
    employer_inn: Mapped[str | None] = mapped_column(String(12))
    city_id: Mapped[int | None] = mapped_column(ForeignKey("city.id"))
    city_raw: Mapped[str | None] = mapped_column(String(256))
    country: Mapped[str | None] = mapped_column(String(2))
    address: Mapped[str | None] = mapped_column(String(512))
    description: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    is_company_site: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Ключ блокировки для дедупликации: norm(employer)|norm(title)|city
    fingerprint: Mapped[str | None] = mapped_column(String(1024), index=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    merged: Mapped[MergedVacancy | None] = relationship(back_populates="postings")
    city: Mapped[City | None] = relationship(lazy="joined")

    __table_args__ = (UniqueConstraint("source", "external_id", name="uq_vacancy_source_ext"),)


class SourceRun(Base):
    """Журнал обращений к источникам: из него метрики и статус «источник не отвечает»."""

    __tablename__ = "source_run"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    trigger: Mapped[str] = mapped_column(String(16))  # periodic | on_demand | manual
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(16))  # ok | error | timeout | skipped
    fetched_count: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    criteria: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    __table_args__ = (Index("ix_source_run_source_started", "source", "started_at"),)


class SearchRefresh(Base):
    """Когда последний раз обновляли данные под конкретные критерии (сбор «по требованию»)."""

    __tablename__ = "search_refresh"

    # sha256 нормализованных критериев (см. app/search/refresh.py)
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    criteria: Mapped[dict[str, Any]] = mapped_column(JSONB)
    refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hits: Mapped[int] = mapped_column(Integer, default=0)
    last_hit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SavedSearch(Base):
    """Поиск, на который подписались в Telegram. Без привязки к человеку: одна запись на
    одинаковые критерии, а кто подписан — в TgSubscription."""

    __tablename__ = "saved_search"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # параметр deep-link t.me/<бот>?start=<token>: A-Z, a-z, 0-9, _ и -, до 64 символов
    token: Mapped[str] = mapped_column(String(32), unique=True)
    criteria_key: Mapped[str] = mapped_column(String(64), unique=True)  # см. jobs/refresh.py
    criteria: Mapped[dict[str, Any]] = mapped_column(JSONB)  # SearchCriteria.model_dump
    query: Mapped[str] = mapped_column(String(2048))  # query-строка ссылки на сайт
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TgSubscription(Base):
    """Подписка чата Telegram на поиск. Храним только id чата — ни имени, ни username.
    Удаляется по /stop, кнопке «Отписаться» или когда бот заблокирован."""

    __tablename__ = "tg_subscription"
    __table_args__ = (UniqueConstraint("chat_id", "saved_search_id", name="uq_tg_sub"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    saved_search_id: Mapped[int] = mapped_column(
        ForeignKey("saved_search.id", ondelete="CASCADE"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # присылаем карточки, появившиеся после этого момента
    last_checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    saved_search: Mapped[SavedSearch] = relationship(lazy="joined")


class VacancyTranslation(Base):
    """Перевод и выжимка карточки (app/translate). Один на текст: описание изменилось —
    text_hash другой, переводим заново. После dedup.rebuild карточки пересоздаются, и их
    переводы удаляются вместе с ними (ondelete=CASCADE)."""

    __tablename__ = "vacancy_translation"
    __table_args__ = (UniqueConstraint("merged_id", "text_hash", name="uq_translation_text"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    merged_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("merged_vacancy.id", ondelete="CASCADE"), index=True
    )
    text_hash: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)  # translate.service.Translation
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
