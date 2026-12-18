"""Admin commands.
  python -m app.cli create-key you@example.com   # creates the user if needed
  python -m app.cli revoke gw_abc12345            # revoke by the prefix shown at creation
  python -m app.cli set-budget you@example.com 10 # monthly limit in USD
"""
import asyncio
import sys
from decimal import Decimal

from sqlalchemy import func, select, update

from app.config import Settings
from app.core.keys import new_key
from app.db.models import ApiKey, Base, Budget, User
from app.db.session import make_sessionmaker


async def create_key(sessionmaker, email: str) -> None:
    async with sessionmaker() as session:
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is None:
            user = User(email=email)
            session.add(user)
            await session.flush()
        key, prefix, digest = new_key()
        session.add(ApiKey(user_id=user.id, prefix=prefix, key_hash=digest))
        await session.commit()
    print(f"API key for {email} (shown only once, store it safely):\n\n  {key}\n")


async def revoke(sessionmaker, prefix: str) -> None:
    async with sessionmaker() as session:
        result = await session.execute(
            update(ApiKey).where(ApiKey.prefix == prefix, ApiKey.revoked_at.is_(None))
            .values(revoked_at=func.now()))
        await session.commit()
    print(f"revoked {result.rowcount} key(s)")


async def set_budget(sessionmaker, email: str, usd: str) -> None:
    async with sessionmaker() as session:
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is None:
            sys.exit(f"no user {email}; run create-key first")
        budget = await session.get(Budget, user.id)
        if budget is None:
            session.add(Budget(user_id=user.id, monthly_limit_usd=Decimal(usd)))
        else:
            budget.monthly_limit_usd = Decimal(usd)
        await session.commit()
    print(f"monthly budget for {email} is now ${usd}")


COMMANDS = {"create-key": (create_key, 1), "revoke": (revoke, 1), "set-budget": (set_budget, 2)}


async def main(args: list[str]) -> None:
    url = Settings().database_url
    if not url:
        sys.exit("DATABASE_URL is not set in .env")
    if not args or args[0] not in COMMANDS or len(args) != COMMANDS[args[0]][1] + 1:
        sys.exit(__doc__)
    engine, sessionmaker = make_sessionmaker(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await COMMANDS[args[0]][0](sessionmaker, *args[1:])
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
