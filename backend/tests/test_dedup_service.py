"""Склейка в БД: объявления разных площадок → одна карточка со ссылками на каждую."""

from datetime import timedelta

from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MergedVacancy
from app.db.models import Vacancy as Row
from app.dedup.rebuild import rebuild
from app.domain.models import Vacancy
from app.ingest.store import VacancyStore
from app.sources.cities import load_city_directory
from app.sources.trudvsem import TrudvsemAdapter
from tests.factories import add_city
from tests.sources_helpers import fixture, make_adapter

_RAW = {v["vacancy"]["job-name"]: v["vacancy"]
        for v in fixture("trudvsem/region_search.json")["results"]["vacancies"]}  # fmt: skip
BAKER = make_adapter(TrudvsemAdapter).normalize(_RAW["Пекарь"])
HH_BAKER = BAKER.model_copy(update={
    "source": "hh", "external_id": "77001", "source_url": "https://hh.ru/vacancy/77001",
    "title": "Пекарь (Пятёрочка)", "employer": "Пятёрочка", "employer_inn": None,
    "description": "Выпечка хлебобулочных изделий из полуфабрикатов по готовым программам на "
                   "современном оборудовании. Упаковка, маркировка, выкладка. Желание работать "
                   "с хлебобулочными продуктами, остальному научим!",
    "salary_from": 55000, "salary_to": 65000,
    "published_at": BAKER.published_at + timedelta(days=3),
})  # fmt: skip


async def _save(session: AsyncSession, *vacancies: Vacancy) -> None:
    cities = await load_city_directory(session)
    await VacancyStore(session, cities).save(vacancies)


async def _cards(session: AsyncSession) -> list[MergedVacancy]:
    session.expire_all()
    return list(await session.scalars(select(MergedVacancy).order_by(MergedVacancy.id)))


async def test_cross_source_duplicate_becomes_one_card(
    session: AsyncSession, client: AsyncClient
) -> None:
    await add_city(session, "kazan", "Казань")
    await _save(session, BAKER)
    await _save(session, HH_BAKER)

    [card] = await _cards(session)
    assert card.source_count == 2
    assert card.title == "Пекарь (Пятёрочка)"  # hh приоритетнее по формулировкам
    assert card.description == BAKER.description  # самое полное описание
    assert (card.salary_from, card.salary_to) == (55000, 65000)  # первая по приоритету с зарплатой
    assert card.published_at == HH_BAKER.published_at  # свежесть — по последней публикации

    r = await client.get(f"/api/vacancies/{card.id}")
    assert [(s["label"], s["url"]) for s in r.json()["sources"]] == [
        ("Работа России", BAKER.source_url),
        ("hh.ru", "https://hh.ru/vacancy/77001"),
    ]
    r = await client.get("/api/vacancies", params={"city": "kazan", "q": "пекарь"})
    assert r.json()["total"] == 1


async def test_third_source_and_company_site_join(session: AsyncSession) -> None:
    await add_city(session, "kazan", "Казань")
    site = BAKER.model_copy(update={
        "source": "company_site", "external_id": "site-1", "is_company_site": True,
        "source_url": "https://5ka.example.test/careers/baker", "employer_inn": None,
    })  # fmt: skip
    await _save(session, BAKER, HH_BAKER, site)
    [card] = await _cards(session)
    assert card.source_count == 3 and card.has_company_site


async def test_different_vacancies_stay_apart(session: AsyncSession) -> None:
    await add_city(session, "kazan", "Казань")
    foot = BAKER.model_copy(
        update={"title": "Курьер пеший", "external_id": "c1", "description": None}
    )
    car = HH_BAKER.model_copy(
        update={"title": "Курьер на авто", "external_id": "c2", "description": None}
    )
    same_source = BAKER.model_copy(update={"external_id": "another-store"})
    await _save(session, BAKER, foot, car, same_source)
    assert len(await _cards(session)) == 4


async def test_changed_posting_is_detached(session: AsyncSession) -> None:
    await add_city(session, "kazan", "Казань")
    await _save(session, BAKER, HH_BAKER)
    assert len(await _cards(session)) == 1

    # на hh вакансию переписали в другую — карточка должна разделиться
    await _save(
        session,
        HH_BAKER.model_copy(
            update={"title": "Директор магазина", "salary_from": 120000, "salary_to": 150000}
        ),
    )
    cards = await _cards(session)
    assert sorted((c.title, c.source_count) for c in cards) == [
        ("Директор магазина", 1),
        ("Пекарь", 1),
    ]
    assert (
        await session.scalar(select(func.count()).select_from(Row).where(Row.merged_id.is_(None)))
        == 0
    )


async def test_reingest_keeps_group_and_rebuild_reproduces_it(session: AsyncSession) -> None:
    await add_city(session, "kazan", "Казань")
    await _save(session, BAKER, HH_BAKER)
    await _save(session, BAKER, HH_BAKER)
    [card] = await _cards(session)
    assert card.source_count == 2

    await session.commit()
    postings, cards = await rebuild()
    assert (postings, cards) == (2, 1)


async def test_real_chain_stores_are_not_merged(session: AsyncSession) -> None:
    """Реальные данные 2026-10-15: «Продавец-кассир» Пятёрочки в Казани — одинаковые название
    и зарплата на SuperJob и «Работе России», но это РАЗНЫЕ магазины (разные адреса)."""
    from app.sources.superjob import SuperJobAdapter
    from tests.sources_helpers import make_settings

    await add_city(session, "kazan", "Казань")
    await session.commit()
    cities = await load_city_directory(session)
    trud_raw = fixture("trudvsem/pyaterochka_cashier.json")["results"]["vacancies"][0]["vacancy"]
    trud = make_adapter(TrudvsemAdapter, cities=cities).normalize(trud_raw)
    sj_raw = next(
        o
        for o in fixture("superjob/kazan_live.json")["objects"]
        if o["profession"] == "Продавец-кассир"
    )
    sj = make_adapter(
        SuperJobAdapter, cities=cities, settings=make_settings(superjob_app_key="x")
    ).normalize(sj_raw)
    assert trud.address and sj.address and trud.title == sj.title

    await _save(session, trud, sj)
    assert len(await _cards(session)) == 2


async def test_real_cross_source_duplicate_merges(session: AsyncSession) -> None:
    """Реальная пара 2026-10-16: «Врач травматолог-ортопед», Ортека, ул. Декабристов, 53/4 —
    на SuperJob и «Работе России». У «Работы России» вакансия привязана к ИНН другой записи
    работодателя, у SuperJob ИНН нет: кандидаты ищутся и по названию работодателя."""
    from datetime import datetime

    await add_city(session, "kazan", "Казань")
    await session.commit()
    postings = []
    for p in fixture("dedup/orteka_pair.json")["postings"]:
        postings.append(Vacancy(**{**p, "published_at": datetime.fromisoformat(p["published_at"])}))
    # «чужой» работодатель с тем же ИНН уже есть в базе — как в живых данных
    await _save(session, BAKER)
    for p in postings:
        await _save(session, p)

    cards = [c for c in await _cards(session) if c.title == "Врач травматолог-ортопед"]
    assert len(cards) == 1 and cards[0].source_count == 2
