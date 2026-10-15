"""Любая комбинация фильтров валидна: AND между группами, OR внутри мультивыбора."""

from dataclasses import dataclass, field
from itertools import combinations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import CityScope, Experience, Schedule, Sort, WorkFormat
from app.domain.models import SearchCriteria
from app.search.query import UnknownCityError, search
from tests.factories import add_city, add_merged


@dataclass(frozen=True)
class Spec:
    title: str
    city: str | None
    description: str = ""
    salary: tuple[int | None, int | None] | None = None
    experience: str | None = None
    schedule: tuple[str, ...] = ()
    work_format: tuple[str, ...] = ()
    age_days: float = 0
    extra: dict[str, object] = field(default_factory=dict)


DATASET = [
    Spec(
        "Python-разработчик",
        "kazan",
        "Пишем бэкенд на FastAPI",
        (150_000, 250_000),
        "1-3",
        ("full_day",),
        ("remote",),
        1,
    ),
    Spec("Бариста", "kazan", "Готовим кофе", (45_000, None), "none", ("shift",), ("office",), 0.5),
    Spec(
        "Монтажник на вахту",
        "kazan",
        "Вахта 30/30, проживание",
        (120_000, 140_000),
        "none",
        ("rotation",),
        ("rotation",),
        3,
    ),
    Spec(
        "Курьер",
        "kazan",
        "Подработка по вечерам",
        None,
        "none",
        ("side_job", "flexible"),
        ("office",),
        1.5,
    ),
    Spec("Аналитик данных", "kazan", "SQL, Python", None, "3-6", ("full_day",), ("hybrid",), 10),
    Spec(
        "Стажёр-маркетолог", "kazan", "", (30_000, 40_000), "none", ("part_time",), ("hybrid",), 40
    ),
    Spec(
        "Frontend-разработчик",
        "moscow",
        "React, TypeScript",
        (200_000, None),
        "3-6",
        ("full_day",),
        ("remote",),
        1,
    ),
    Spec(
        "Продавец-консультант", "moscow", "", (60_000, 70_000), "none", ("shift",), ("office",), 2
    ),
    Spec(
        "Вахтовик-сварщик",
        "surgut",
        "Вахта",
        (180_000, None),
        "1-3",
        ("rotation",),
        ("rotation",),
        5,
    ),
    Spec(
        "Remote QA",
        None,
        "Тестирование, удалённо",
        (90_000, 120_000),
        "1-3",
        ("flexible",),
        ("remote",),
        4,
    ),
]


@pytest.fixture
async def dataset(session: AsyncSession) -> list[Spec]:
    cities = {
        "kazan": await add_city(session, "kazan", "Казань"),
        "moscow": await add_city(session, "moscow", "Москва"),
        "surgut": await add_city(session, "surgut", "Сургут"),
    }
    await add_merged(session, "Закрытая вакансия", city=cities["kazan"], is_active=False)
    for s in DATASET:
        await add_merged(
            session,
            s.title,
            city=cities[s.city] if s.city else None,
            description=s.description,
            salary=s.salary,
            experience=s.experience,
            schedule=list(s.schedule),
            work_format=list(s.work_format),
            age_days=s.age_days,
        )
    return DATASET


def expected(specs: list[Spec], c: SearchCriteria) -> set[str]:
    """Эталонная реализация фильтров на Python."""
    result = set()
    for s in specs:
        remote = "remote" in s.work_format
        if c.city == CityScope.REMOTE:
            city_ok = remote
        elif c.city == CityScope.COUNTRY:
            city_ok = s.city is not None or (remote and WorkFormat.REMOTE in c.work_format)
        else:
            city_ok = s.city == c.city or (remote and WorkFormat.REMOTE in c.work_format)
        checks = [
            city_ok,
            not c.experience
            or s.experience in c.experience
            or (s.experience == "none" and Experience.LT_1 in c.experience),
            not c.schedule or bool(set(s.schedule) & c.schedule),
            not c.work_format or bool(set(s.work_format) & c.work_format),
        ]
        if c.salary_from is not None:
            upper = (s.salary[1] or s.salary[0]) if s.salary else None
            checks.append(
                (upper is not None and upper >= c.salary_from)
                or (upper is None and c.with_unknown_salary)
            )
        if c.published_within_days is not None:
            checks.append(s.age_days <= c.published_within_days)
        if all(checks):
            result.add(s.title)
    return result


async def titles(session: AsyncSession, c: SearchCriteria) -> set[str]:
    page = await search(session, c.model_copy(update={"per_page": 100}))
    assert page.total == len(page.items)
    return {m.title for m in page.items}


# Быстрые чипы главного экрана
CHIPS: list[tuple[str, object]] = [
    ("work_format", WorkFormat.REMOTE),
    ("experience", Experience.NONE),
    ("schedule", Schedule.ROTATION),
    ("work_format", WorkFormat.HYBRID),
    ("schedule", Schedule.SIDE_JOB),
    ("schedule", Schedule.SHIFT),
]


def chip_combinations() -> list[tuple[int, ...]]:
    idx = range(len(CHIPS))
    return [combo for r in range(len(CHIPS) + 1) for combo in combinations(idx, r)]


@pytest.mark.parametrize("city", ["kazan", "moscow", CityScope.COUNTRY, CityScope.REMOTE])
async def test_every_chip_combination_matches_reference(
    session: AsyncSession, dataset: list[Spec], city: str
) -> None:
    for combo in chip_combinations():
        groups: dict[str, set[object]] = {
            "experience": set(),
            "schedule": set(),
            "work_format": set(),
        }
        for i in combo:
            group, value = CHIPS[i]
            groups[group].add(value)
        criteria = SearchCriteria(city=city, **{k: frozenset(v) for k, v in groups.items()})
        assert await titles(session, criteria) == expected(dataset, criteria), (city, combo)


async def test_no_filters_returns_fresh_city_vacancies(
    session: AsyncSession, dataset: list[Spec]
) -> None:
    page = await search(session, SearchCriteria(city="kazan"))
    got = [m.title for m in page.items]
    want = [s.title for s in sorted(dataset, key=lambda s: s.age_days) if s.city == "kazan"]
    assert got == want  # закрытая вакансия не попала, порядок — по свежести


async def test_only_rotation_is_enough(session: AsyncSession, dataset: list[Spec]) -> None:
    c = SearchCriteria(city=CityScope.COUNTRY, schedule=frozenset({Schedule.ROTATION}))
    assert await titles(session, c) == {"Монтажник на вахту", "Вахтовик-сварщик"}


async def test_text_search_uses_russian_morphology(
    session: AsyncSession, dataset: list[Spec]
) -> None:
    # «разработчики» → «разработчик», и поиск идёт и по описанию
    c = SearchCriteria(city=CityScope.COUNTRY, q="разработчики")
    assert await titles(session, c) == {"Python-разработчик", "Frontend-разработчик"}
    assert await titles(session, SearchCriteria(city="kazan", q="python")) == {
        "Python-разработчик",
        "Аналитик данных",
    }


@pytest.mark.parametrize("q", ['"', "-", "a OR", "'; DROP TABLE vacancy; --", "   ", "🙂"])
async def test_weird_queries_do_not_break(
    session: AsyncSession, dataset: list[Spec], q: str
) -> None:
    await search(session, SearchCriteria(city="kazan", q=q))


@pytest.mark.parametrize("with_unknown", [True, False])
async def test_salary_from(session: AsyncSession, dataset: list[Spec], with_unknown: bool) -> None:
    c = SearchCriteria(city="kazan", salary_from=100_000, with_unknown_salary=with_unknown)
    got = await titles(session, c)
    assert got == expected(dataset, c)
    assert ("Курьер" in got) is with_unknown


async def test_published_within(session: AsyncSession, dataset: list[Spec]) -> None:
    c = SearchCriteria(city="kazan", published_within_days=2)
    assert await titles(session, c) == {"Python-разработчик", "Бариста", "Курьер"}


async def test_sort_by_salary_keeps_unknown_last(
    session: AsyncSession, dataset: list[Spec]
) -> None:
    page = await search(session, SearchCriteria(city="kazan", sort=Sort.SALARY))
    got = [m.title for m in page.items]
    assert got[:2] == ["Python-разработчик", "Монтажник на вахту"]
    assert set(got[-2:]) == {"Курьер", "Аналитик данных"}  # без зарплаты — в конце, но есть


async def test_relevance_without_query_falls_back_to_fresh(
    session: AsyncSession, dataset: list[Spec]
) -> None:
    fresh = await search(session, SearchCriteria(city="kazan"))
    relevance = await search(session, SearchCriteria(city="kazan", sort=Sort.RELEVANCE))
    assert [m.id for m in fresh.items] == [m.id for m in relevance.items]


async def test_relevance_prefers_title_match(session: AsyncSession, dataset: list[Spec]) -> None:
    page = await search(session, SearchCriteria(city="kazan", q="вахта", sort=Sort.RELEVANCE))
    assert page.items[0].title == "Монтажник на вахту"


async def test_pagination(session: AsyncSession, dataset: list[Spec]) -> None:
    first = await search(session, SearchCriteria(city="kazan", per_page=4))
    second = await search(session, SearchCriteria(city="kazan", per_page=4, page=2))
    beyond = await search(session, SearchCriteria(city="kazan", per_page=4, page=99))
    assert first.total == second.total == beyond.total == 6
    assert len(first.items) == 4 and len(second.items) == 2 and beyond.items == []
    assert not {m.id for m in first.items} & {m.id for m in second.items}


async def test_unknown_city(session: AsyncSession, dataset: list[Spec]) -> None:
    with pytest.raises(UnknownCityError):
        await search(session, SearchCriteria(city="atlantis"))


async def test_country_scope_includes_vacancies_from_towns_outside_directory(
    session: AsyncSession, dataset: list[Spec]
) -> None:
    town = await add_merged(session, "Сварщик в Чистополе", city=None)
    town.country = "RU"
    await session.flush()
    assert "Сварщик в Чистополе" in await titles(session, SearchCriteria(city=CityScope.COUNTRY))
    assert "Сварщик в Чистополе" not in await titles(session, SearchCriteria(city="kazan"))
    other = SearchCriteria(city=CityScope.COUNTRY, country="KZ")
    assert "Сварщик в Чистополе" not in await titles(session, other)


async def test_relocation_filter(session: AsyncSession, dataset: list[Spec]) -> None:
    berlin = await add_city(session, "berlin", "Берлин", country="DE")
    reloc = await add_merged(session, "Backend Engineer", city=berlin)
    reloc.relocation = True
    await add_merged(session, "Frontend Engineer", city=berlin)
    await session.flush()
    assert await titles(session, SearchCriteria(city="berlin", relocation=True)) == {
        "Backend Engineer"
    }
    assert len(await titles(session, SearchCriteria(city="berlin"))) == 2
