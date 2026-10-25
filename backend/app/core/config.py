from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    env: str = "dev"  # prod — без /docs (ставит docker-compose.prod.yml)
    database_url: str = "postgresql+asyncpg://postgres@localhost:5432/vacancy_hub"
    sql_echo: bool = False

    # Поиск
    page_size_default: int = 20
    page_size_max: int = 50

    cors_origins: list[str] = ["http://localhost:3000"]

    # Фоновые задачи (arq + Redis). Пусто — без Redis: досбор «по требованию» идёт прямо в
    # процессе API, периодические задачи — командой `make refresh` (удобно для разработки).
    redis_url: str = ""
    refresh_ttl_minutes: int = 30  # выдачу по критериям обновляем не чаще раза в N минут
    refresh_grace_minutes: int = 5  # сколько ждём уже запущенный досбор, прежде чем запросить снова
    popular_cities: list[str] = ["moscow", "spb", "kazan", "ekaterinburg", "novosibirsk"]
    popular_refresh_top: int = 10  # плюс столько самых частых поисков пользователей
    stale_after_days: int = 14  # объявление, которое столько не видели в источниках, скрываем
    log_level: str = "INFO"

    # Склейка дублей (см. app/dedup/matcher.py): похожесть 0–100
    dedup_title_min: float = 88
    dedup_score_min: float = 85
    dedup_description_min: float = 45
    dedup_salary_tolerance: float = 0.15

    # Исходящие запросы к источникам
    app_name: str = "VacancyHub"
    app_version: str = "0.1"
    contact_email: str = "TODO@example.com"
    sources_config: Path = BACKEND_DIR / "sources.yaml"

    # Ключи источников; пусто — источник считается ненастроенным и пропускается
    hh_app_token: str = ""  # токен приложения с dev.hh.ru (бессрочный)
    apify_token: str = ""  # токен Apify для Indeed и LinkedIn (запуски акторов платные)
    jooble_api_key: str = ""  # ключ Jooble (выдаётся на одну страну — см. sources.yaml → market)
    superjob_app_key: str = ""  # Secret key приложения с api.superjob.ru (заголовок X-Api-App-Id)

    # Сайт — для ссылок в сообщениях бота (в продакшене https://DOMAIN)
    site_url: str = "http://localhost:3000"

    # Telegram-бот подписок (@BotFather). Пусто — подписки выключены, кнопки на сайте нет
    telegram_bot_token: str = ""
    telegram_bot_username: str = ""  # без @, для ссылок t.me/<username>?start=…
    subscriptions_per_chat: int = 10
    alert_items: int = 5  # сколько новых вакансий показывать в одном сообщении

    # Перевод и выжимка вакансий через Claude API. Пусто — кнопки «Перевести» на сайте нет
    anthropic_api_key: str = ""
    translate_model: str = "claude-opus-5-5"
    translate_daily_limit: int = 300  # новых переводов в сутки — потолок расходов

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_bot_username)

    @property
    def translate_enabled(self) -> bool:
        return bool(self.anthropic_api_key)

    @property
    def user_agent(self) -> str:
        # Формат, который просит hh.ru: «MyApp/1.0 (my-app-feedback@example.com)»
        return f"{self.app_name}/{self.app_version} ({self.contact_email})"


@lru_cache
def get_settings() -> Settings:
    return Settings()
