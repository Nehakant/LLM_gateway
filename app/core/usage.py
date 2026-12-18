import asyncio
import logging

from app.db.models import RequestLog

log = logging.getLogger(__name__)


class Recorder:
    """Writes request history in the background. Best effort: it never fails a request."""

    def __init__(self, sessionmaker):
        self.sessionmaker = sessionmaker
        self.tasks: set[asyncio.Task] = set()  # keeps tasks alive until they finish

    def record(self, **fields) -> None:
        if self.sessionmaker is None:
            return
        task = asyncio.create_task(self._write(fields))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _write(self, fields: dict) -> None:
        try:
            async with self.sessionmaker() as session:
                session.add(RequestLog(**fields))
                await session.commit()
        except Exception:
            log.exception("could not record request history")
