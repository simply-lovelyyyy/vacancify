"""Признаки мошеннического объявления — эвристика по тексту и зарплате.

Аудитория сервиса — 18–35 лет, и именно их чаще всего ловят на «работе на дому за 150 тысяч»,
платном «обучении», оформлении карт на своё имя и «курьерах» без вопросов. Источники такие
объявления не помечают, поэтому смотрим на текст сами.

Признаки бывают сильные (одного достаточно: просят денег, данные карты, участие в схеме)
и слабые (каждый по отдельности встречается и у честных работодателей: «пишите в телеграм»,
крипта, высокая зарплата без опыта). Объявление помечаем при одном сильном или двух слабых
признаках и отдаём коды всех найденных — фронтенд объясняет каждый простыми словами.

Отрицания рядом не считаются: «мы не берём денег за обучение», «no registration fee».
"""

import re
from enum import StrEnum


class RiskFlag(StrEnum):
    PREPAYMENT = "prepayment"  # просят заплатить: обучение, форма, «стартовый пакет», взнос
    DROP_SCHEME = "drop_scheme"  # карты на своё имя, приём переводов, «закладки», reshipping
    PERSONAL_DATA = "personal_data"  # паспорт, данные карты, коды из СМС до собеседования
    EASY_MONEY = "easy_money"  # «лёгкие деньги», «пассивный доход», «от 5000 в день», MLM
    CRYPTO = "crypto"  # P2P-обмен, USDT, «арбитраж криптовалюты»
    MESSENGER_ONLY = "messenger_only"  # «подробности только в телеграм/WhatsApp»
    TOO_GOOD = "too_good"  # очень высокая зарплата при «опыт не нужен»


STRONG = frozenset({RiskFlag.PREPAYMENT, RiskFlag.DROP_SCHEME, RiskFlag.PERSONAL_DATA})

_W = r"(?:[\w-]+\W+)"  # одно слово с разделителем — для «до N слов между»

_PATTERNS: dict[RiskFlag, re.Pattern[str]] = {
    RiskFlag.PREPAYMENT: re.compile(
        # «необходимо оплатить обучение», «нужно внести залог», «требуется приобрести форму»;
        # только с предметом оплаты: «когда им нужно что-то купить» (Авито о себе) — не то
        rf"(?:необходимо|нужно|надо|требуется|обязательно)\W+{_W}{{0,2}}?"
        rf"(?:оплатить|внести|заплатить|приобрести|купить|перевести)\W+{_W}{{0,2}}?"
        r"(?:обучени|курс|форм|униформ|стартов|пакет|материал|набор|взнос|залог|страховк"
        r"|регистрац|пропуск|медкнижк|оборудован|деньг|сумм|предоплат|\d)"
        # «страховые взносы» — обязанности бухгалтера, а не плата с кандидата
        r"|(?:вступительн|регистрационн|гарантийн)\w*\s+взнос"
        r"|залог\w*\s+за\s+(?:форм|униформ|инструмент|оборудован|пропуск|ключ)"
        r"|стоимость\s+(?:обучения|курса|стажировки)\s*(?:[—–:-]\s*)?\d"
        rf"|(?:с\s+вас|от\s+вас|от\s+кандидат\w*|от\s+соискател\w*)\W+{_W}{{0,3}}?"
        r"(?:предоплат|оплат|взнос)"
        r"|(?:registration|training|starter[- ]?kit|application|processing|onboarding)\s+fee"
        r"|\bpay\s+(?:a|the|an)?\s*(?:small\s+)?(?:fee|deposit)\b|\bupfront\s+(?:payment|fee|cost)",
        re.I,
    ),
    RiskFlag.DROP_SCHEME: re.compile(
        rf"оформ\w*\W+{_W}{{0,3}}?(?:банковск\w*\s+)?карт\w*\W+{_W}{{0,2}}?"
        r"на\s+(?:сво[её]|ваше|тво[её])\s+имя"
        r"|(?:при[её]м|получени\w*|прогон\w*)\s+(?:\w+\s+){0,2}?"
        r"(?:платеж\w*|переводов|денежных\s+средств|денег)\s+на\s+(?:сво|ваш|тво)\w*\s+(?:карт|сч[её]т)"
        # «закладка» без уточнения — норма у поваров («нормы закладки сырья»), только «закладчик»
        r"|\bдроп(?:ы|ов|ом|ам)?\b|\bобнал\w*|\bзакладчик\w*|\bкладмен\w*|\bкладчик\w*"
        r"|money\s+mule|reship\w*|package\s+forward\w*"
        r"|receive\s+(?:payments|funds|transfers|money)\s+(?:on|into|to|in)\s+your\s+"
        r"(?:own\s+|personal\s+)?(?:bank\s+)?account",
        re.I,
    ),
    RiskFlag.PERSONAL_DATA: re.compile(
        rf"(?:паспорт\w*|снилс|данные\s+(?:банковской\s+)?карты|cvv|cvc|код\w*\s+из\s+смс)\W+{_W}{{0,4}}?"
        r"(?:до|перед)\s+(?:собеседован\w*|трудоустройств\w*|встреч\w*)"
        r"|(?:send|provide|share)\s+(?:us\s+)?(?:your\s+)?"
        r"(?:ssn|social\s+security|bank\s+(?:details|account|login)|card\s+details)\s+"
        r"(?:before|prior\s+to)\s+(?:the\s+|an\s+)?interview",
        re.I,
    ),
    RiskFlag.EASY_MONEY: re.compile(
        # «доход без потолка» — обычная формулировка в продажах, не считаем
        r"л[её]гк\w*\s+(?:деньг|заработ|доход)|пассивн\w*\s+доход|доход\s+без\s+вложений"
        r"|без\s+вложений|заработ\w*\s+от\s+\d[\d\s]*\s*(?:руб\w*|₽|р\.?)?\s*в\s+(?:день|час)"
        r"|сетев\w*\s+маркетинг|\bmlm\b|\bмлм\b"
        r"|easy\s+money|passive\s+income|earn\s+(?:up\s+to\s+)?\$\s?\d[\d,]*\s+(?:per|a|every)\s+day"
        r"|work\s+from\s+home\s+and\s+earn",
        re.I,
    ),
    RiskFlag.CRYPTO: re.compile(
        r"\bp2p\b|\busdt\b|обмен\w*\s+(?:крипт|валют)\w*|арбитраж\w*\s+(?:крипт\w*|трафик\w*)",
        re.I,
    ),
    RiskFlag.MESSENGER_ONLY: re.compile(
        rf"(?:пиши|пишите|напиши|напишите|связь|подробности|обращаться|детали)\W+{_W}{{0,3}}?"
        r"(?:в|на)\s+(?:телеграм\w*|телеге|telegram|tg|тг|whatsapp|вотсап\w*|ватсап\w*)"
        r"|\bt\.me/|\bwa\.me/"
        r"|(?:contact|message|text)\s+(?:us\s+|me\s+)?(?:only\s+)?(?:on|via)\s+(?:telegram|whatsapp)",
        re.I,
    ),
}

_NEGATION = re.compile(
    r"(?:\bне\b|\bни\b|\bнет\b|\bбез\b|\bникогда\b|\bno\b|\bnot\b|\bnever\b|\bwithout\b"
    r"|\bdon't\b|\bdo not\b|\bwon't\b|\bwill not\b|\bfree\b|\bбесплатн\w*)",
    re.I,
)

TOO_GOOD_RUB = 200_000  # «опыт не нужен» и от 200 тыс. ₽ в месяц — повод насторожиться


# Честные работодатели сами предупреждают: «мы никогда не берём плату за обучение — это мошенники»
_WARNING = re.compile(r"мошенни\w*|scam\w*|fraud\w*|phishing|be\s+advised|beware", re.I)


def _negated(text: str, start: int, end: int) -> bool:
    """Отрицание перед совпадением («мы НЕ просим оплатить обучение», «we will never ask for
    application or processing fees») или предупреждение о мошенниках рядом."""
    before = text[max(0, start - 80) : start]
    around = text[max(0, start - 150) : end + 150]
    return bool(_NEGATION.search(before) or _WARNING.search(around))


def detect_risk_flags(
    title: str | None,
    description: str | None,
    *,
    salary_rub_floor: int | None = None,
    experience: str | None = None,
) -> list[str]:
    """Коды признаков мошенничества (пусто — объявление выглядит нормально)."""
    text = " ".join(t for t in (title, description) if t)
    found: set[RiskFlag] = set()
    for flag, pattern in _PATTERNS.items():
        if any(not _negated(text, m.start(), m.end()) for m in pattern.finditer(text)):
            found.add(flag)

    # нижняя граница вилки: «от 50 до 500 тысяч» у продажников — не обещание 500 тысяч
    if experience == "none" and (salary_rub_floor or 0) >= TOO_GOOD_RUB:
        found.add(RiskFlag.TOO_GOOD)

    if found & STRONG or len(found) >= 2:
        return sorted(found)
    return []
