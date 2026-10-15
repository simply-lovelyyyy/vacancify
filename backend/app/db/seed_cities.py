"""Справочник городов (идемпотентно): `uv run python -m app.db.seed_cities`.

Население — округлённые оценки, нужны только для порядка в подсказках.
Коды городов у источников (hh area id и т. п.) заполняются на этапе 2 из их API,
а не вручную.
"""

import asyncio

from sqlalchemy.dialects.postgresql import insert

from app.db.models import City
from app.db.session import dispose_engine, get_sessionmaker

# slug, название, name_en, регион, население (тыс.), код региона (КЛАДР, 2 цифры)
CITIES: list[tuple[str, str, str, str, int, str]] = [
    ("moscow", "Москва", "Moscow", "Москва", 13_100, "77"),
    ("spb", "Санкт-Петербург", "Saint Petersburg", "Санкт-Петербург", 5_600, "78"),
    ("novosibirsk", "Новосибирск", "Novosibirsk", "Новосибирская область", 1_630, "54"),
    ("ekaterinburg", "Екатеринбург", "Yekaterinburg", "Свердловская область", 1_540, "66"),
    ("kazan", "Казань", "Kazan", "Республика Татарстан", 1_320, "16"),
    ("krasnoyarsk", "Красноярск", "Krasnoyarsk", "Красноярский край", 1_200, "24"),
    ("nizhny-novgorod", "Нижний Новгород", "Nizhny Novgorod", "Нижегородская область", 1_200, "52"),
    ("chelyabinsk", "Челябинск", "Chelyabinsk", "Челябинская область", 1_180, "74"),
    ("ufa", "Уфа", "Ufa", "Республика Башкортостан", 1_160, "02"),
    ("samara", "Самара", "Samara", "Самарская область", 1_160, "63"),
    ("krasnodar", "Краснодар", "Krasnodar", "Краснодарский край", 1_150, "23"),
    ("rostov-on-don", "Ростов-на-Дону", "Rostov-on-Don", "Ростовская область", 1_140, "61"),
    ("omsk", "Омск", "Omsk", "Омская область", 1_100, "55"),
    ("voronezh", "Воронеж", "Voronezh", "Воронежская область", 1_050, "36"),
    ("perm", "Пермь", "Perm", "Пермский край", 1_030, "59"),
    ("volgograd", "Волгоград", "Volgograd", "Волгоградская область", 1_020, "34"),
    ("saratov", "Саратов", "Saratov", "Саратовская область", 890, "64"),
    ("tyumen", "Тюмень", "Tyumen", "Тюменская область", 850, "72"),
    ("tolyatti", "Тольятти", "Tolyatti", "Самарская область", 680, "63"),
    ("irkutsk", "Иркутск", "Irkutsk", "Иркутская область", 610, "38"),
    ("vladivostok", "Владивосток", "Vladivostok", "Приморский край", 600, "25"),
    ("kaliningrad", "Калининград", "Kaliningrad", "Калининградская область", 490, "39"),
    ("sochi", "Сочи", "Sochi", "Краснодарский край", 450, "23"),
    ("surgut", "Сургут", "Surgut", "Ханты-Мансийский АО — Югра", 410, "86"),
]


async def seed() -> int:
    rows = [
        {
            "slug": slug,
            "name": name,
            "name_en": name_en,
            "region": region,
            "country": "RU",
            "population": population * 1000,
            "external_ids": {"trudvsem": f"{kladr}00000000000"},
        }
        for slug, name, name_en, region, population, kladr in CITIES
    ]
    stmt = insert(City).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=[City.slug],
        set_={
            "name": stmt.excluded.name,
            "name_en": stmt.excluded.name_en,
            "region": stmt.excluded.region,
            "population": stmt.excluded.population,
            # сохраняем коды, которые проставил sync_city_codes
            "external_ids": City.external_ids.op("||")(stmt.excluded.external_ids),
        },
    )
    async with get_sessionmaker()() as session:
        await session.execute(stmt)
        await session.commit()
    return len(rows)


async def _main() -> None:
    print(f"cities: {await seed()}")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(_main())
