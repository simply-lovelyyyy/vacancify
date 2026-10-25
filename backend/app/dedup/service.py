"""Склейка объявлений в карточки MergedVacancy (инкрементально, при каждом сохранении).

- Кандидаты ищутся только среди карточек того же работодателя в том же городе (блокировка).
- В карточке не больше одного объявления от каждого источника.
- Если объявление изменилось и больше не похоже на свою группу — оно отделяется.
- Поля карточки пересобираются из всех её объявлений (см. build_card).
"""

from collections.abc import Sequence

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.db.models import Employer, MergedVacancy, Vacancy
from app.dedup.matcher import (
    MatchConfig,
    MatchResult,
    PostingView,
    address_key,
    compare_with_group,
    description_tokens,
)
from app.dedup.normalize import normalize_employer, normalize_title, title_features
from app.sources.catalog import COMPANY_SITE

# Чьи название и формулировки показывать в карточке, если источников несколько
SOURCE_PRIORITY = [
    COMPANY_SITE,
    "hh",
    "superjob",
    "trudvsem",
    "linkedin",
    "indeed",
    "jooble",
    "remoteok",
]
SNIPPET_LEN = 280


def _priority(source: str) -> int:
    return SOURCE_PRIORITY.index(source) if source in SOURCE_PRIORITY else len(SOURCE_PRIORITY)


def make_snippet(description: str | None) -> str | None:
    if not description:
        return None
    text = " ".join(description.split())
    if len(text) <= SNIPPET_LEN:
        return text
    cut = text[:SNIPPET_LEN].rsplit(" ", 1)[0]
    return cut.rstrip(",.;:—-") + "…"


def city_key(posting: Vacancy) -> str:
    if posting.city_id is not None:
        return f"id:{posting.city_id}"
    return f"raw:{normalize_title(posting.city_raw or '')}|{posting.country or ''}"


def to_view(posting: Vacancy) -> PostingView:
    tokens, length = description_tokens(posting.description)
    return PostingView(
        id=posting.id,
        source=posting.source,
        employer_key=normalize_employer(posting.employer_name),
        employer_inn=posting.employer_inn,
        city_key=city_key(posting),
        title=title_features(
            posting.title,
            employer=posting.employer_name,
            city=posting.city.name if posting.city else posting.city_raw,
        ),
        published_at=posting.published_at,
        description_tokens=tokens,
        description_len=length,
        salary_rub=(posting.salary_rub_from, posting.salary_rub_to),
        address=address_key(posting.address),
    )


def build_card(merged: MergedVacancy, postings: Sequence[Vacancy]) -> None:
    """Собрать поля карточки из объявлений группы."""
    ordered = sorted(postings, key=lambda p: (_priority(p.source), p.published_at))
    lead = ordered[0]
    with_salary = next(
        (p for p in ordered if p.salary_from is not None or p.salary_to is not None), None
    )
    longest = max(ordered, key=lambda p: len(p.description or ""))

    merged.title = lead.title
    merged.normalized_title = normalize_title(lead.title)
    merged.employer_id = lead.employer_id
    merged.employer_name = lead.employer_name
    merged.city_id = lead.city_id
    merged.country = lead.country
    merged.description = longest.description
    merged.snippet = make_snippet(lead.description or longest.description)
    merged.published_at = max(p.published_at for p in ordered)  # «свежесть» — последняя публикация
    merged.is_active = any(p.is_active for p in ordered)
    merged.has_company_site = any(p.is_company_site for p in ordered)
    merged.source_count = len(ordered)
    for f in ("salary_from", "salary_to", "salary_currency", "salary_gross", "salary_period",
              "salary_rub_from", "salary_rub_to"):  # fmt: skip
        setattr(merged, f, getattr(with_salary, f) if with_salary else None)
    merged.experience = next((p.experience for p in ordered if p.experience), None)
    merged.relocation = any(p.relocation for p in ordered)
    # подозрение хоть в одном источнике — предупреждаем и на карточке
    merged.risk_flags = sorted({f for p in ordered for f in p.risk_flags})
    # Признаки объединяем: если хоть один источник говорит «удалёнка», карточка найдётся по ней
    merged.schedule = sorted({s for p in ordered for s in p.schedule})
    merged.work_format = sorted({w for p in ordered for w in p.work_format})
    merged.employment = sorted({e for p in ordered for e in p.employment})


def match_config_from_settings() -> MatchConfig:
    s = get_settings()
    return MatchConfig(
        title_min=s.dedup_title_min,
        score_min=s.dedup_score_min,
        description_min=s.dedup_description_min,
        salary_tolerance=s.dedup_salary_tolerance,
    )


class Deduplicator:
    def __init__(self, session: AsyncSession, config: MatchConfig | None = None) -> None:
        self.session = session
        self.config = config or match_config_from_settings()

    async def _group(self, merged_id: int) -> MergedVacancy | None:
        return await self.session.scalar(
            select(MergedVacancy)
            .where(MergedVacancy.id == merged_id)
            .options(selectinload(MergedVacancy.postings))
            .execution_options(populate_existing=True)
        )

    async def _candidates(self, posting: Vacancy) -> list[MergedVacancy]:
        if posting.employer_id is None:
            return []  # без работодателя блокировать не по чему — отдельная карточка
        city_cond = (
            MergedVacancy.city_id == posting.city_id
            if posting.city_id is not None
            else MergedVacancy.city_id.is_(None)
        )
        # Тот же работодатель — по id или по нормализованному названию: источники по-разному
        # привязывают ИНН (реальный случай: «Ортека» у «Работы России» с ИНН другой записи,
        # у SuperJob без ИНН), и одна компания может оказаться под двумя employer_id.
        # Безопасность не страдает: compare() всё равно сверяет названия и запрещает разные ИНН.
        same_name = select(Employer.id).where(
            or_(
                Employer.normalized_name == normalize_employer(posting.employer_name),
                # название могло осесть алиасом у записи, найденной по ИНН
                Employer.aliases.contains([posting.employer_name or ""]),
            )
        )
        rows = await self.session.scalars(
            select(MergedVacancy)
            .where(
                or_(
                    MergedVacancy.employer_id == posting.employer_id,
                    MergedVacancy.employer_id.in_(same_name),
                ),
                MergedVacancy.is_active.is_(
                    True
                ),  # со скрытыми устаревшими карточками не склеиваем
                city_cond,
                MergedVacancy.id != (posting.merged_id or 0),
            )
            .options(selectinload(MergedVacancy.postings))
        )
        return list(rows)

    async def assign(self, posting: Vacancy) -> MatchResult | None:
        """Положить объявление в подходящую карточку (или создать свою). Возвращает лучший матч."""
        view = to_view(posting)
        old_id = posting.merged_id

        if old_id is not None:
            group = await self._group(old_id)
            others = [p for p in (group.postings if group else []) if p.id != posting.id]
            if group is not None and (
                not others
                or compare_with_group(view, [to_view(p) for p in others], self.config).is_match
            ):
                build_card(group, [*others, posting])
                await self.session.flush()
                return None
            posting.merged_id = None  # перестало быть похожим на свою группу — отделяем

        best: tuple[MatchResult, MergedVacancy] | None = None
        for candidate in await self._candidates(posting):
            members = [p for p in candidate.postings if p.id != posting.id]
            if not members or any(p.source == posting.source for p in members):
                continue
            result = compare_with_group(view, [to_view(p) for p in members], self.config)
            if result.is_match and (best is None or result.score > best[0].score):
                best = (result, candidate)

        if best is not None:
            target = best[1]
            members = [p for p in target.postings if p.id != posting.id]
        else:
            target = MergedVacancy(source_count=1)
            self.session.add(target)
            members = []
        build_card(target, [*members, posting])
        await self.session.flush()
        posting.merged_id = target.id
        await self.session.flush()

        if old_id is not None and old_id != target.id:
            await self._refresh_or_drop(old_id)
        return best[0] if best else None

    async def _refresh_or_drop(self, merged_id: int) -> None:
        group = await self._group(merged_id)
        if group is None:
            return
        if group.postings:
            build_card(group, group.postings)
        else:
            await self.session.delete(group)
        await self.session.flush()
