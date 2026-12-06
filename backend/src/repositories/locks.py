from sqlalchemy import text


async def serialize(session):
    """One lock for the whole office: sign-ins, Pico responses and movement dispatch take it in turn.

    It keeps a new sign-in from slipping between the last safety check and sending a move.
    """
    await session.execute(text("SELECT pg_advisory_xact_lock(7817007)"))
