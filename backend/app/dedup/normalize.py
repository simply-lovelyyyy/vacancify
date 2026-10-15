"""Нормализация названий работодателей и вакансий — основа склейки дублей.

Название вакансии раскладывается на:
- грейд (junior / middle / senior / lead) — разные грейды никогда не склеиваются;
- содержательные токены: без шума («срочно», «вакансия», города), без предлогов,
  с лёгким стеммингом окончаний, чтобы «менеджер по продажам» == «менеджер продаж».
"""

import re
from dataclasses import dataclass

# Организационно-правовые формы и «обёртки» вокруг названия компании
_LEGAL_FORMS = (
    "общество с ограниченной ответственностью|публичное акционерное общество|"
    "закрытое акционерное общество|открытое акционерное общество|акционерное общество|"
    "индивидуальный предприниматель|группа компаний|"
    "ооо|оао|зао|пао|ао|ип|нко|ано|фгуп|гуп|муп|гбуз|гауз|гбу|мбу|мбоу|фгбу|гк|"
    "llc|ltd|inc|gmbh"
)
_LEGAL_RE = re.compile(rf"(?<![\w])({_LEGAL_FORMS})(?![\w])\.?")
_QUOTES_RE = re.compile(r"[\"'«»“”„`]")
_NON_WORD_RE = re.compile(r"[^\w\s+#]")
_SPACES_RE = re.compile(r"\s+")

GRADES: dict[str, str] = {
    "junior": "junior", "джуниор": "junior", "младший": "junior", "младшая": "junior",
    "стажер": "intern", "intern": "intern", "trainee": "intern",
    "middle": "middle", "мидл": "middle",
    "senior": "senior", "сеньор": "senior", "старший": "senior", "старшая": "senior",
    "lead": "lead", "лид": "lead", "ведущий": "lead", "ведущая": "lead", "главный": "lead",
    "head": "head", "руководитель": "head", "начальник": "head",
}  # fmt: skip

# Слова, которые источники добавляют к названию, но смысла вакансии не меняют
NOISE_WORDS = frozenset(
    {
        "вакансия", "требуется", "требуются", "срочно", "работа", "в", "во", "на", "по", "и",
        "с", "со", "для", "г", "город", "м", "ж", "без", "опыта", "удаленно", "удаленка",
        "remote", "гибрид", "подработка", "вахта", "вахтой", "вахтовым", "методом",
        "full", "time", "part", "офис",
    }
)  # fmt: skip
# «без опыта», «удалённо», «вахта» и т. п. — признаки, которые и так есть в фильтрах;
# выкидываем их из названия, чтобы «Курьер (вахта)» и «Курьер» сравнивались по сути.
# Предлоги «на», «по» тоже шум: значимое слово после них («курьер на авто») остаётся.

_ENDINGS = (
    "ами", "ями", "ого", "его", "ому", "ему", "ыми", "ими", "ая", "яя", "ое", "ее", "ые", "ие",
    "ый", "ий", "ой", "ам", "ям", "ах", "ях", "ов", "ев", "ей", "ом", "ем", "у", "ю", "а", "я",
    "ы", "и", "е", "о", "ь",
)  # fmt: skip


def _base(value: str) -> str:
    return value.lower().replace("ё", "е")


def normalize_employer(name: str | None) -> str:
    if not name:
        return ""
    text = _QUOTES_RE.sub(" ", _base(name))
    text = _LEGAL_RE.sub(" ", text)
    text = _NON_WORD_RE.sub(" ", text)
    return _SPACES_RE.sub(" ", text).strip()


def normalize_title(title: str) -> str:
    text = _base(title)
    text = re.sub(r"[()\[\]/]", " ", text)
    text = _NON_WORD_RE.sub(" ", text)  # «C++», «C#» сохраняются
    return _SPACES_RE.sub(" ", text).strip()


def stem(token: str) -> str:
    """Очень лёгкий стемминг: отрезаем одно окончание, если корень останется ≥ 4 букв."""
    if not re.fullmatch(r"[а-я]+", token):
        return token
    for ending in _ENDINGS:
        if token.endswith(ending) and len(token) - len(ending) >= 4:
            return token[: -len(ending)]
    return token


@dataclass(frozen=True)
class TitleFeatures:
    tokens: tuple[str, ...]  # содержательные, стеммированные, отсортированные
    grades: frozenset[str]

    @property
    def text(self) -> str:
        return " ".join(self.tokens)


def _context_noise(*values: str | None) -> frozenset[str]:
    words = {w for v in values if v for w in normalize_title(normalize_employer(v)).split()}
    return frozenset(words | {stem(w) for w in words})


def title_features(
    title: str, *, employer: str | None = None, city: str | None = None
) -> TitleFeatures:
    """Работодатель и город в заголовке («Пекарь (Пятёрочка)», «Кассир, г. Казань») — шум:
    другая площадка их обычно не пишет."""
    noise = _context_noise(employer, city)
    tokens: list[str] = []
    grades: set[str] = set()
    for raw in normalize_title(title).split():
        if raw in GRADES:
            grades.add(GRADES[raw])
            continue
        stemmed = stem(raw)
        if raw in NOISE_WORDS or raw.isdigit() or raw in noise or stemmed in noise:
            continue
        tokens.append(stemmed)
    return TitleFeatures(tokens=tuple(sorted(tokens)), grades=frozenset(grades))


def fingerprint(employer: str | None, title: str, city_slug: str | None) -> str:
    return f"{normalize_employer(employer)}|{normalize_title(title)}|{city_slug or ''}"
