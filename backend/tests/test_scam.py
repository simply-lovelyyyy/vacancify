import pytest

from app.quality.scam import detect_risk_flags


@pytest.mark.parametrize(
    ("title", "text", "expected"),
    [
        # сильный признак — достаточно одного
        ("Оператор", "Перед началом работы необходимо оплатить обучение 3000 руб.", ["prepayment"]),
        ("Курьер", "Нужно внести залог за форму, вернём через месяц", ["prepayment"]),
        ("Менеджер", "Регистрационный взнос 990 ₽ — и ты в команде", ["prepayment"]),
        ("Data entry", "A small registration fee of $49 is required", ["prepayment"]),
        (
            "Помощник",
            "Оформишь банковскую карту на своё имя и будешь принимать переводы",
            ["drop_scheme"],
        ),
        ("Финансист", "Приём платежей на свою карту, процент с каждого перевода", ["drop_scheme"]),
        ("Курьер", "Ищем кладменов, оплата сразу", ["drop_scheme"]),
        ("Assistant", "You will receive payments into your personal bank account", ["drop_scheme"]),
        ("Оператор", "Пришлите паспорт и СНИЛС до собеседования", ["personal_data"]),
        # два слабых — тоже
        (
            "Удалёнка",
            "Пассивный доход! Подробности пиши в телеграм @hr_boss",
            ["easy_money", "messenger_only"],
        ),
        ("Трейдер", "P2P-арбитраж, лёгкие деньги каждый день", ["crypto", "easy_money"]),
    ],
)
def test_flags_scams(title: str, text: str, expected: list[str]) -> None:
    assert detect_risk_flags(title, text) == expected


@pytest.mark.parametrize(
    ("title", "text"),
    [
        # реальные формулировки из базы, на которых первая версия правил ошибалась
        ("Главный бухгалтер", "Расчёт и перечисление страховых взносов в государственные фонды"),
        ("Повар", "Соблюдение норм закладки сырья и выхода блюд"),
        ("Специалист по выкупу авто", "Высокий доход без потолка: прозрачная система мотивации"),
        ("Маркетолог", "Сегодня люди открывают Авито, когда им нужно что-то купить или продать"),
        # предупреждения честных работодателей — это не просьба заплатить
        (
            "Support",
            "We will never ask for application or processing fees. Please be advised of scams.",
        ),
        ("Surveyor", "ABS will not pay a fee to any third-party agency"),
        ("Бариста", "Мы не берём денег за обучение — если просят, это мошенники"),
        # один слабый признак — не повод
        ("Продавец-бариста", "Скорее откликайтесь или пишите в Телеграм"),
        ("P2P BD Assistant", "Bybit is one of the largest crypto exchanges"),
        ("Бариста", "Оплачиваемое обучение, форма предоставляется"),
    ],
)
def test_ignores_legit(title: str, text: str) -> None:
    assert detect_risk_flags(title, text) == []


def test_too_good_salary_needs_second_sign() -> None:
    # «без опыта от 250 тысяч» само по себе — слабый признак
    assert (
        detect_risk_flags("Оператор", "Работа на дому", salary_rub_floor=250_000, experience="none")
        == []
    )
    assert detect_risk_flags(
        "Оператор", "Работа на дому, пассивный доход", salary_rub_floor=250_000, experience="none"
    ) == ["easy_money", "too_good"]
    # «от 50 до 500 тысяч» у продажников — смотрим на нижнюю границу
    assert (
        detect_risk_flags("Менеджер", "Пассивный доход", salary_rub_floor=50_000, experience="none")
        == []
    )
