import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import SearchCriteria
from app.jobs.queue import JobQueue
from app.jobs.refresh import is_refreshing, mark_requested

log = logging.getLogger(__name__)


async def ensure_fresh(session: AsyncSession, criteria: SearchCriteria, queue: JobQueue) -> bool:
    """Поставить досбор, если данные под критерии устарели. Возвращает «идёт досбор».

    Никогда не роняет поиск: если очередь недоступна, просто отвечаем тем, что есть в БД.
    """
    try:
        key, needed = await mark_requested(session, criteria)
        if not needed:
            return await is_refreshing(session, key)
        await queue.enqueue_refresh(criteria, key)  # False — такая задача уже стоит, тоже ок
        return True
    except Exception:
        log.warning("не удалось поставить досбор", exc_info=True)
        await session.rollback()
        return False
