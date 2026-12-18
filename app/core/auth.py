import logging
from dataclasses import dataclass
from decimal import Decimal

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.errors import GatewayError
from app.core.keys import hash_key
from app.db.models import ApiKey, Budget

log = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)  # also adds the Authorize button to /docs


@dataclass
class Principal:
    user_id: int
    key_id: int
    budget_usd: Decimal | None = None  # None means "use the default budget"


async def authenticate(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> Principal | None:
    sessionmaker = request.app.state.sessionmaker
    if sessionmaker is None:
        return None  # no DATABASE_URL: authentication is switched off
    if creds is None:
        raise GatewayError("unauthorized", "missing API key", 401)
    try:
        async with sessionmaker() as session:
            result = await session.execute(
                select(ApiKey.id, ApiKey.user_id, Budget.monthly_limit_usd)
                .select_from(ApiKey)
                .join(Budget, Budget.user_id == ApiKey.user_id, isouter=True)
                .where(ApiKey.key_hash == hash_key(creds.credentials),
                       ApiKey.revoked_at.is_(None)))
            row = result.first()
    except (SQLAlchemyError, OSError) as e:  # fail closed: no database, no access
        log.error("authentication lookup failed: %s", e)
        raise GatewayError("auth_unavailable", "authentication service unavailable", 503) from e
    if row is None:
        raise GatewayError("unauthorized", "invalid API key", 401)
    return Principal(user_id=row.user_id, key_id=row.id, budget_usd=row.monthly_limit_usd)
