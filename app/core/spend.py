import logging
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.core.budget import MICRO
from app.db.models import RequestLog

log = logging.getLogger(__name__)


async def monthly_spend_micro(sessionmaker, user_id: int) -> int | None:
    """This month's spend in millionths of a dollar, or None if the database fails."""
    start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    try:
        async with sessionmaker() as session:
            total = (await session.execute(
                select(func.coalesce(func.sum(RequestLog.cost_usd), 0)).where(
                    RequestLog.user_id == user_id, RequestLog.created_at >= start))).scalar_one()
    except (SQLAlchemyError, OSError) as e:
        log.warning("could not read monthly spend: %s", e)
        return None
    return int(round(float(total) * MICRO))
