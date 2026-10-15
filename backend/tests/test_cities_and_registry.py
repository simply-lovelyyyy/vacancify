import pytest

from app.db.models import City
from app.dedup.normalize import fingerprint, normalize_employer, normalize_title
from app.ingest.currency import to_rub_monthly
from app.ingest.sync_city_codes import match_hh_areas
from app.sources.registry import build_sources
from tests.sources_helpers import CITIES, make_settings


@pytest.mark.parametrize(
    ("text", "slug"),
    [
        ("Татарстан республика, г Казань, Щапова улица, 26", "kazan"),
        ("РТ, г.Казань, ул.Галактионова, д.88", "kazan"),
        ("город Москва, ул Тверская", "moscow"),
        ("Москва, Казанская улица, 5", None),  # «Казанская» — не город
        ("Татарстан республика, Чистопольский район, г Чистополь", None),
        ("г. Москва; ул. Ленина", "moscow"),
        ("", None),
    ],
)
def test_city_from_address(text: str, slug: str | None) -> None:
    city = CITIES.find_in_text(text)
    assert (city.slug if city else None) == slug


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('ООО "Ромашка"', "ромашка"),
        ("«Ромашка», ООО", "ромашка"),
        ("Общество с ограниченной ответственностью «Ромашка»", "ромашка"),
        ("ПАО Сбербанк", "сбербанк"),
        ("Яндекс", "яндекс"),
        ("АО «Аокомпания»", "аокомпания"),  # «АО» внутри слова не трогаем
        (None, ""),
    ],
)
def test_normalize_employer(raw: str | None, expected: str) -> None:
    assert normalize_employer(raw) == expected


def test_normalize_title_and_fingerprint() -> None:
    assert normalize_title("Разработчик C++ (Senior)") == "разработчик c++ senior"
    assert fingerprint('ООО "Ромашка"', "Бариста!", "kazan") == "ромашка|бариста|kazan"


def test_rub_monthly_conversion() -> None:
    assert to_rub_monthly(100_000, "RUB", None) == 100_000
    assert to_rub_monthly(1000, "USD", "month") == round(1000 / 0.011912)
    assert to_rub_monthly(400, "RUB", "hour") is None  # почасовую с месячной не сравниваем
    assert to_rub_monthly(100, "XXX", None) is None
    assert to_rub_monthly(120_000, "USD", "year") == round(10_000 / 0.011912)


def test_match_hh_areas_handles_namesakes() -> None:
    tree = {
        "id": "113",
        "name": "Россия",
        "areas": [
            {
                "id": "1624",
                "name": "Республика Татарстан",
                "areas": [{"id": "88", "name": "Казань"}],
            },
            {"id": "1000", "name": "Другая область", "areas": [{"id": "999", "name": "Казань"}]},
            {"id": "1", "name": "Москва", "areas": []},
        ],
    }
    cities = [
        City(slug="kazan", name="Казань", region="Республика Татарстан"),
        City(slug="moscow", name="Москва", region="Москва"),
        City(slug="atlantis", name="Атлантида", region=None),
    ]
    assert match_hh_areas(tree, cities) == {"kazan": "88", "moscow": "1"}


def test_production_config_keeps_hh_disabled() -> None:
    from app.core.config import BACKEND_DIR

    sources = build_sources(make_settings(sources_config=BACKEND_DIR / "sources.yaml"), CITIES)
    status = {a.name: (a.status, a.detail) for a in sources.availability}
    assert status["hh"][0] == "disabled" and "15.12.2025" in (status["hh"][1] or "")
    assert [a.name for a in sources.adapters] == ["trudvsem", "remoteok", "company_site"]


def test_registry_reports_why_sources_are_off() -> None:
    sources = build_sources(make_settings(hh_app_token=""), CITIES)
    status = {a.name: a.status for a in sources.availability}
    assert status["hh"] == "not_configured"
    assert status["trudvsem"] == "active"
    assert status["linkedin"] == "disabled"
    assert [a.name for a in sources.adapters] == ["trudvsem", "remoteok", "company_site"]

    with_token = build_sources(make_settings(), CITIES, only={"hh"})
    assert [a.name for a in with_token.adapters] == ["hh"]
    # trudvsem — официальный API с явным исключением robots, hh — обычная проверка
    assert with_token.adapters[0].client.policy.respect_robots is True
    assert sources.adapters[0].client.policy.respect_robots is False
