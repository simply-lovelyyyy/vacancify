"""Склейка на реальных примерах.

Сторона «trudvsem» — настоящие вакансии из фикстуры «Работы России».
Сторона «hh» — та же вакансия в оформлении hh.ru: сниппет вместо полного текста, другое
написание заголовка и компании. Сделана вручную по схеме hh (живой выдачи hh у нас нет).
"""

from datetime import timedelta

import pytest

from app.dedup.matcher import (
    MatchConfig,
    PostingView,
    compare,
    compare_with_group,
    description_tokens,
)
from app.dedup.normalize import normalize_employer, title_features
from app.domain.models import Vacancy
from app.ingest.currency import to_rub_monthly
from app.sources.trudvsem import TrudvsemAdapter
from tests.sources_helpers import fixture, make_adapter

_RAW = {
    v["vacancy"]["job-name"]: v["vacancy"]
    for v in fixture("trudvsem/region_search.json")["results"]["vacancies"]
}
REAL = {title: make_adapter(TrudvsemAdapter).normalize(raw) for title, raw in _RAW.items()}


def view(v: Vacancy) -> PostingView:
    tokens, length = description_tokens(v.description)
    return PostingView(
        source=v.source,
        employer_key=normalize_employer(v.employer),
        employer_inn=v.employer_inn,
        city_key=v.city_slug or f"raw:{v.city}",
        title=title_features(v.title, employer=v.employer, city=v.city),
        published_at=v.published_at,
        description_tokens=tokens,
        description_len=length,
        salary_rub=(
            to_rub_monthly(v.salary_from, v.salary_currency, v.salary_period),
            to_rub_monthly(v.salary_to, v.salary_currency, v.salary_period),
        ),
    )


def twin(base: Vacancy, **changes: object) -> Vacancy:
    """Та же вакансия «на другой площадке»."""
    defaults: dict[str, object] = {
        "source": "hh",
        "external_id": "hh-" + base.external_id,
        "source_url": "https://hh.ru/vacancy/1",
        "employer_inn": None,  # hh не отдаёт ИНН
        "published_at": base.published_at + timedelta(days=2),
    }
    return base.model_copy(update={**defaults, **changes})


# --- одна и та же вакансия, разное оформление → склеиваем ------------------------------------


def test_same_vacancy_with_hh_snippet_and_quoted_employer() -> None:
    baker = REAL["Пекарь"]
    hh = twin(
        baker,
        title="Пекарь (Пятёрочка)",
        employer="ООО «Пятёрочка»",
        description=(
            "Выпечка хлебобулочных изделий из полуфабрикатов по готовым программам на "
            "современном оборудовании. Упаковка, маркировка, выкладка. Желание работать с "
            "хлебобулочными продуктами, остальному научим! Опыт работы не требуется."
        ),
        salary_from=52000,
        salary_to=None,
    )
    result = compare(view(baker), view(hh))
    assert result.is_match, result


def test_hyphen_city_suffix_and_formatting_differences() -> None:
    cashier = REAL["Продавец-кассир"]
    hh = twin(
        cashier,
        title="Продавец кассир (г. Казань)",
        employer="ТАБЫШ, ООО",
        description=(
            "<ul><li>Работа на кассе и в торговом зале</li>"
            "<li>Выкладка товара, замена ценников</li></ul>"
        ),
        salary_from=60000,
        salary_to=65000,
    )
    # hh-описание короче порога — сравниваем по заголовку, город из названия выкинут как шум
    result = compare(view(cashier), view(hh), MatchConfig())
    assert result.is_match, result


def test_word_order_and_grade_synonyms() -> None:
    junior = REAL["Младший программист"]
    hh = twin(junior, title="Junior программист", description=junior.description)
    assert compare(view(junior), view(hh)).is_match


def test_case_and_inflection_in_long_titles() -> None:
    real = REAL["Уборщик производственных и служебных помещений"]
    hh = twin(real, title="Уборщик служебных и производственных помещений")
    assert compare(view(real), view(hh)).is_match


# --- похожие, но разные вакансии одной компании → не склеиваем --------------------------------


def _hh(title: str, **changes: object) -> Vacancy:
    return twin(REAL["Пекарь"], title=title, **changes)


def test_courier_on_foot_vs_courier_by_car() -> None:
    a = twin(REAL["Пекарь"], title="Курьер пеший", description=None, source="trudvsem")
    b = _hh("Курьер на авто", description=None)
    result = compare(view(a), view(b))
    assert not result.is_match and result.reason == "title"


def test_junior_vs_senior() -> None:
    a = twin(REAL["Младший программист"], source="trudvsem")
    b = twin(REAL["Младший программист"], title="Старший программист")
    assert compare(view(a), view(b)).reason == "grade"


def test_doctor_vs_deputy_chief_doctor_same_hospital() -> None:
    a, b = (
        REAL["Врач-кардиолог"],
        twin(REAL["Заместитель главного врача по поликлинической работе"]),
    )
    assert not compare(view(a), view(b)).is_match


def test_same_title_different_description() -> None:
    base = REAL["Пекарь"]
    call_center = twin(
        base,
        source="trudvsem",
        title="Оператор",
        description="Входящие звонки клиентов, консультации по ассортименту и заказам, "
        "работа в CRM, оформление доставки. Гарнитура и обучение.",
    )
    production = twin(
        base,
        title="Оператор",
        description="Обслуживание тестомесильной машины и печей на производстве, "
        "контроль температуры, санитарная обработка линии.",
    )
    result = compare(view(call_center), view(production))
    assert not result.is_match and result.reason == "description"


def test_same_title_salary_far_apart() -> None:
    a = twin(
        REAL["Пекарь"],
        source="trudvsem",
        title="Менеджер",
        description=None,
        salary_from=40_000,
        salary_to=45_000,
    )
    b = _hh("Менеджер", description=None, salary_from=120_000, salary_to=150_000)
    assert compare(view(a), view(b)).reason == "salary"


def test_same_title_other_city() -> None:
    a = REAL["Продавец-кассир"]
    b = twin(a, city_slug="moscow", city="Москва")
    assert compare(view(a), view(b)).reason == "city"


def test_same_name_different_inn() -> None:
    a = REAL["Пекарь"]
    b = twin(a, employer_inn="1234567890")
    assert compare(view(a), view(b)).reason == "inn_conflict"


def test_same_source_is_never_merged() -> None:
    a = REAL["Пекарь"]
    b = twin(a, source="trudvsem")
    assert compare(view(a), view(b)).reason == "same_source"


def test_date_veto_is_optional() -> None:
    a = REAL["Пекарь"]
    b = twin(a, published_at=a.published_at + timedelta(days=200))
    assert compare(view(a), view(b)).is_match  # по умолчанию даты не мешают
    assert compare(view(a), view(b), MatchConfig(max_days_apart=60)).reason == "dates"


# --- группы ---------------------------------------------------------------------------------


def test_group_requires_match_with_every_member() -> None:
    # a без зарплаты, b — 50–55k, c — 90–95k: c похож на a, но не на b → в группу {a, b} не идёт
    a = twin(
        REAL["Пекарь"],
        source="trudvsem",
        title="Курьер",
        description=None,
        salary_from=None,
        salary_to=None,
    )
    b = _hh("Курьер", description=None, salary_from=50_000, salary_to=55_000)
    c = twin(
        REAL["Пекарь"],
        source="superjob",
        title="Курьер",
        description=None,
        salary_from=90_000,
        salary_to=95_000,
    )
    assert compare(view(a), view(b)).is_match and compare(view(a), view(c)).is_match
    assert compare_with_group(view(c), [view(a), view(b)]).reason == "salary"


@pytest.mark.parametrize("threshold", [95, 99])
def test_threshold_is_configurable(threshold: float) -> None:
    real = REAL["Уборщик производственных и служебных помещений"]
    hh = twin(real, title="Уборщица служебных помещений")
    loose = compare(view(real), view(hh), MatchConfig(title_min=60, score_min=60))
    strict = compare(view(real), view(hh), MatchConfig(title_min=threshold, score_min=threshold))
    assert loose.is_match and not strict.is_match
