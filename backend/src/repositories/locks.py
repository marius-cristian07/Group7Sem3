from sqlalchemy import text


# a postgres lock held until the transaction ends
# sign ins and move dispatch take it so they happen one at a time
async def serialize(session):
    await session.execute(text("SELECT pg_advisory_xact_lock(7817007)"))
