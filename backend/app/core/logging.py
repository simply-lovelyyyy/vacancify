import logging

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging(level: str = "INFO") -> None:
    """Единый формат логов API и воркеров; по строкам app.ingest.service видно каждый источник:
    `trudvsem: ok fetched=200 saved=200 skipped=0 19797ms`."""
    logging.basicConfig(level=level.upper(), format=FORMAT, force=True)
    # httpx логирует каждый запрос на INFO — это шумно; ошибки источников мы логируем сами
    logging.getLogger("httpx").setLevel(logging.WARNING)
