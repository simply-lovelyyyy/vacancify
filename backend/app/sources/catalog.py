"""Человекочитаемые названия источников для UI («Открыть на hh.ru»).

Реестр адаптеров появится на этапе 2; этот словарь — его минимальная часть,
нужная API уже сейчас.
"""

COMPANY_SITE = "company_site"

SOURCE_LABELS: dict[str, str] = {
    "hh": "hh.ru",
    "trudvsem": "Работа России",
    "superjob": "SuperJob",
    "jooble": "Jooble",
    "remoteok": "Remote OK",
    "indeed": "Indeed",
    "linkedin": "LinkedIn",  # так просят называть в условиях их API
    COMPANY_SITE: "Сайт компании",
}


def source_label(code: str) -> str:
    return SOURCE_LABELS.get(code, code)
