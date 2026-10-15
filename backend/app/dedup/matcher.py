"""Сравнение двух объявлений: одна это вакансия или нет.

Порядок проверок — от дешёвых «жёстких» запретов к fuzzy-сравнению:
1. разные источники (внутри одного источника не склеиваем: одинаковые объявления
   там обычно означают разные точки — 10 магазинов одной сети);
2. ИНН не противоречат, работодатель и город совпадают (блокировка);
3. грейды совместимы (junior ≠ senior);
4. заголовки близки (token_sort_ratio по очищенным токенам, порог настраивается);
5. зарплаты пересекаются с допуском (даты — только если задан max_days_apart);
6. если у обоих есть описания — они тоже похожи; итоговый балл = смесь заголовка и описания.
"""

import re
from dataclasses import dataclass, field
from datetime import datetime

from rapidfuzz import fuzz

from app.dedup.normalize import TitleFeatures, stem

_WORD_RE = re.compile(r"[\w+#]+")


@dataclass(frozen=True)
class MatchConfig:
    title_min: float = 88  # минимальная похожесть заголовков, 0–100
    score_min: float = 85  # итоговый порог склейки
    description_min: float = 45  # описания ниже — точно разные вакансии
    description_min_len: int = 80  # короче — описание не учитываем
    description_weight: float = 0.4
    salary_tolerance: float = 0.15  # вилки должны пересекаться с допуском ±15 %
    # Запрет по датам выключен: «Работа России» отдаёт дату создания вакансии, а SuperJob —
    # дату переопубликации, и долгоживущие вакансии расходятся на месяцы (реальный случай:
    # Пятёрочка, «Продавец-кассир», 2026-10-15). Старые объявления и так выпадают из склейки —
    # кандидаты только активные карточки, а неактивными они становятся через stale_after_days.
    max_days_apart: int | None = None


DEFAULT_CONFIG = MatchConfig()


# Номер дома: после «д», «дом», «зд», «здание», «вл» — или отдельным числом сразу после улицы
# («Восстания улица, 86»). Корпуса, подъезды, порядковые номера улиц («2-я») — не дом.
_MARKED_HOUSE = re.compile(
    r"(?:^|[\s,.])(?:д|дом|зд|здание|вл|владение)\.?\s*(\d{1,4}[а-яa-z]?(?:/\d{1,4})?)\b", re.I
)
_BARE_HOUSE = re.compile(r",\s*(\d{1,4}[а-яa-z]?(?:/\d{1,4})?)\s*(?=,|$)", re.I)
_STREET_MARKERS = (
    r"ул|улица|пр|пр-т|просп|проспект|пер|переулок|ш|шоссе|б-р|бульвар|наб|набережная|"
    r"пл|площадь|тракт|проезд|мкр|микрорайон"
)
_STREET = re.compile(
    rf"(?:^|,)\s*(?:(?:{_STREET_MARKERS})\.?\s+([^,]+)|([^,]+?)\s+(?:{_STREET_MARKERS})\.?)\s*(?=,|$)",
    re.I,
)
_STREET_NOISE = re.compile(r"\b\d+-?[а-я]{0,2}\b|\b(?:им|имени|академика|архитектора)\b\.?", re.I)


@dataclass(frozen=True)
class AddressKey:
    houses: frozenset[str]
    streets: frozenset[str]


def address_key(address: str | None) -> AddressKey:
    """Ключ адреса рабочего места: номера домов и названия улиц (нормализованные)."""
    if not address:
        return AddressKey(frozenset(), frozenset())
    text = address.lower().replace("ё", "е")
    houses = {m.replace(" ", "") for m in _MARKED_HOUSE.findall(text)}
    if not houses:
        houses = {m.replace(" ", "") for m in _BARE_HOUSE.findall(text)}
    streets = set()
    for marked, reversed_ in _STREET.findall(text):
        name = _STREET_NOISE.sub(" ", marked or reversed_)
        words = [w for w in re.split(r"[\s\-.]+", name) if len(w) >= 3]
        if words:
            streets.add(stem(max(words, key=len)))  # самое длинное слово — само название
    return AddressKey(frozenset(houses), frozenset(streets))


def addresses_compatible(a: AddressKey, b: AddressKey) -> bool:
    """Адреса известны у обоих → совпадают и номер дома, и улица (если её удалось выделить)."""
    if a.houses and b.houses and not (a.houses & b.houses):
        return False
    return not (a.streets and b.streets and not (a.streets & b.streets))


@dataclass(frozen=True)
class PostingView:
    """Всё, что нужно матчеру об объявлении, без привязки к БД."""

    source: str
    employer_key: str
    city_key: str
    title: TitleFeatures
    published_at: datetime
    employer_inn: str | None = None
    description_tokens: frozenset[str] = field(default_factory=frozenset)
    description_len: int = 0
    salary_rub: tuple[int | None, int | None] = (None, None)
    address: AddressKey = field(default_factory=lambda: AddressKey(frozenset(), frozenset()))
    id: int | None = None


@dataclass(frozen=True)
class MatchResult:
    is_match: bool
    score: float
    reason: str  # почему нет (или «ok») — для отладки и тестов

    @classmethod
    def no(cls, reason: str, score: float = 0) -> "MatchResult":
        return cls(False, score, reason)


def description_tokens(text: str | None, limit: int = 3000) -> tuple[frozenset[str], int]:
    if not text:
        return frozenset(), 0
    text = text[:limit].lower().replace("ё", "е")
    tokens = frozenset(stem(t) for t in _WORD_RE.findall(text) if len(t) > 2)
    return tokens, len(text)


def _salary_compatible(
    a: tuple[int | None, int | None], b: tuple[int | None, int | None], tol: float
) -> bool:
    def bounds(s: tuple[int | None, int | None]) -> tuple[int, int] | None:
        lo, hi = s
        if lo is None and hi is None:
            return None
        lo = lo if lo is not None else hi
        hi = hi if hi is not None else lo
        assert lo is not None and hi is not None
        return min(lo, hi), max(lo, hi)

    ra, rb = bounds(a), bounds(b)
    if ra is None or rb is None:
        return True  # у кого-то зарплата не указана — не повод разделять
    return ra[0] * (1 - tol) <= rb[1] * (1 + tol) and rb[0] * (1 - tol) <= ra[1] * (1 + tol)


def _title_score(a: TitleFeatures, b: TitleFeatures) -> float:
    if not a.tokens or not b.tokens:
        return 100.0 if a.tokens == b.tokens and a.grades == b.grades else 0.0
    return float(fuzz.token_sort_ratio(a.text, b.text))


def _description_score(a: frozenset[str], b: frozenset[str]) -> float:
    """Доля общих слов от меньшего описания (сниппет hh — подмножество полного текста)."""
    if not a or not b:
        return 0.0
    return 100.0 * len(a & b) / min(len(a), len(b))


def compare(a: PostingView, b: PostingView, cfg: MatchConfig = DEFAULT_CONFIG) -> MatchResult:
    if a.source == b.source:
        return MatchResult.no("same_source")
    if a.employer_inn and b.employer_inn and a.employer_inn != b.employer_inn:
        return MatchResult.no("inn_conflict")
    if not a.employer_key or a.employer_key != b.employer_key:
        return MatchResult.no("employer")
    if a.city_key != b.city_key:
        return MatchResult.no("city")
    if a.title.grades and b.title.grades and a.title.grades != b.title.grades:
        return MatchResult.no("grade")

    title = _title_score(a.title, b.title)
    if title < cfg.title_min:
        return MatchResult.no("title", title)
    # Сети публикуют одну и ту же вакансию для каждого магазина: если адреса известны у обоих,
    # номер дома должен совпасть (реальный случай: Пятёрочка, Королёва 10 ≠ Восстания 86)
    if not addresses_compatible(a.address, b.address):
        return MatchResult.no("address", title)
    if not _salary_compatible(a.salary_rub, b.salary_rub, cfg.salary_tolerance):
        return MatchResult.no("salary", title)
    if (
        cfg.max_days_apart is not None
        and abs((a.published_at - b.published_at).days) > cfg.max_days_apart
    ):
        return MatchResult.no("dates", title)

    score = title
    if min(a.description_len, b.description_len) >= cfg.description_min_len:
        desc = _description_score(a.description_tokens, b.description_tokens)
        if desc < cfg.description_min:
            return MatchResult.no("description", desc)
        score = (1 - cfg.description_weight) * title + cfg.description_weight * desc
    if score < cfg.score_min:
        return MatchResult.no("score", score)
    return MatchResult(True, score, "ok")


def compare_with_group(
    candidate: PostingView, group: list[PostingView], cfg: MatchConfig = DEFAULT_CONFIG
) -> MatchResult:
    """Полная связность: новое объявление должно совпасть с КАЖДЫМ в группе.

    Так группа не «уползает» цепочкой A≈B≈C при A≉C.
    """
    worst = MatchResult(True, 100.0, "ok")
    for member in group:
        result = compare(candidate, member, cfg)
        if not result.is_match:
            return result
        if result.score < worst.score:
            worst = result
    return worst
