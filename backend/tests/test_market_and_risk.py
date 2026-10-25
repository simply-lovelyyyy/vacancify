"""Зарплаты по рынку и предупреждения о мошенничестве: от БД до ответа API."""

from datetime import UTC, datetime

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MergedVacancy
from app.domain.models import Vacancy
from app.ingest.store import VacancyStore
from app.search.salary import SalaryStats, salary_midpoint
from app.sources.cities import load_city_directory
from tests.factories import add_city, add_merged


@pytest.fixture
async def kazan_baristas(session: AsyncSession) -> dict[str, int]:
    kazan = await add_city(session, "kazan", "Казань")
    # 10 честных вакансий: 40, 45, … 85 тыс.
    for i in range(10):
        await add_merged(session, "Бариста", city=kazan, salary=(40_000 + i * 5_000, None))
    rich = await add_merged(session, "Бариста в спешелти", city=kazan, salary=(120_000, 140_000))
    scam = await add_merged(
        session, "Бариста", city=kazan, salary=(500_000, None), risk_flags=["prepayment"]
    )
    await session.commit()
    return {"rich": rich.id, "scam": scam.id}


async def test_search_returns_market_and_marks_above(
    client: AsyncClient, kazan_baristas: dict[str, int]
) -> None:
    r = await client.get("/api/vacancies", params={"city": "kazan", "q": "бариста", "per_page": 50})
    body = r.json()
    stats = body["salary_stats"]
    # подозрительные 500 тысяч в рынок не попали: 11 честных вакансий
    assert stats["count"] == 11
    assert stats["median"] == 65_000
    by_id = {c["id"]: c for c in body["items"]}
    assert by_id[kazan_baristas["rich"]]["above_market"] is True
    # у подозрительной — предупреждение, а не «выше рынка»
    assert by_id[kazan_baristas["scam"]]["above_market"] is False
    assert by_id[kazan_baristas["scam"]]["risk_flags"] == ["prepayment"]
    # выше max(p75 ≈ 77,5 тыс., медиана 65 тыс. × 1,2 = 78 тыс.): 80, 85 и 120–140 тысяч
    above = sorted(c["salary"]["from"] for c in body["items"] if c["above_market"])
    assert above == [80_000, 85_000, 120_000]


async def test_salary_filter_does_not_shift_market(
    client: AsyncClient, kazan_baristas: dict[str, int]
) -> None:
    r = await client.get("/api/vacancies", params={"city": "kazan", "salary_from": 80_000})
    assert r.json()["salary_stats"]["median"] == 65_000


async def test_small_sample_has_no_market(client: AsyncClient, session: AsyncSession) -> None:
    city = await add_city(session, "tver", "Тверь")
    for salary in (30_000, 40_000, 50_000):
        await add_merged(session, "Курьер", city=city, salary=(salary, None))
    await session.commit()
    r = await client.get("/api/vacancies", params={"city": "tver"})
    assert r.json()["salary_stats"] is None


async def test_detail_shows_similar_salaries(
    client: AsyncClient, kazan_baristas: dict[str, int]
) -> None:
    r = await client.get(f"/api/vacancies/{kazan_baristas['rich']}")
    detail = r.json()
    assert detail["market"]["count"] == 11 and detail["above_market"] is True


def test_above_market_needs_real_gap() -> None:
    flat = SalaryStats(count=90, p25=60_000, median=60_000, p75=60_000)
    assert not flat.is_above(60_001)  # все квартили равны — «выше рынка» не по 1 рублю
    assert flat.is_above(75_000)
    assert salary_midpoint(None, 80_000) == 80_000 and salary_midpoint(40_000, 60_000) == 50_000


async def test_store_flags_scam_and_card_inherits(session: AsyncSession) -> None:
    await add_city(session, "kazan", "Казань")
    await session.commit()
    store = VacancyStore(session, await load_city_directory(session))
    await store.save(
        [
            Vacancy(
                source="trudvsem",
                external_id="scam-1",
                source_url="https://example.test/1",
                title="Оператор на дому",
                city_slug="kazan",
                description="Перед стартом необходимо оплатить обучение 2500 рублей",
                published_at=datetime.now(UTC),
            )
        ]
    )
    card = await session.scalar(select(MergedVacancy))
    assert card is not None and card.risk_flags == ["prepayment"]
