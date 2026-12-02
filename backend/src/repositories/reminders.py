from uuid import uuid4

from sqlalchemy import insert, select, update

from src.repositories.models import DeskClaim, Event, Reminder, SittingEpisode, User


class ReminderQueries:
    def __init__(self, session):
        self.session = session

    async def active_profile(self, desk_id):
        # Serialize observations with release and preference changes on the claim.
        return (await self.session.execute(select(
            DeskClaim.claim_id, DeskClaim.interpretation_started_at,
            User.sit_mm, User.stand_mm, User.sit_limit_min
        ).join(User).where(DeskClaim.desk_id == desk_id, DeskClaim.released_at.is_(None))
            .with_for_update(of=DeskClaim))).one_or_none()

    async def open_episode(self, claim_id):
        return (await self.session.execute(select(SittingEpisode.__table__).where(
            SittingEpisode.claim_id == claim_id, SittingEpisode.ended_at.is_(None)))).one_or_none()

    async def extend_episode(self, episode_id, at):
        await self.session.execute(update(SittingEpisode).where(SittingEpisode.episode_id == episode_id)
                                   .values(last_valid_at=at))

    async def start_episode(self, claim_id, at):
        episode = SittingEpisode(episode_id=uuid4(), claim_id=claim_id, started_at=at, last_valid_at=at)
        self.session.add(episode)
        await self.session.flush()

    async def latest(self, episode_id):
        return (await self.session.execute(select(Reminder.__table__).where(Reminder.episode_id == episode_id)
            .order_by(Reminder.seq.desc()).limit(1).with_for_update())).one_or_none()

    async def end_episode(self, claim_id, reason, at):
        episode = await self.open_episode(claim_id)
        if episode is None:
            return
        await self.session.execute(update(SittingEpisode).where(SittingEpisode.episode_id == episode.episode_id)
                                   .values(end_reason=reason, ended_at=at))
        reminder = await self.latest(episode.episode_id)
        if reminder and reminder.response is None:
            await self.session.execute(update(Reminder).where(Reminder.reminder_id == reminder.reminder_id)
                                       .values(response="expired", response_at=at))
            await self.session.execute(update(Event).where(Event.reminder_id == reminder.reminder_id)
                .values(response="expired", response_at=at, expires_at=at))

    async def issue(self, episode, desk_id, seq, due, at, expires):
        rid = uuid4()
        await self.session.execute(insert(Reminder).values(reminder_id=rid, claim_id=episode.claim_id,
            episode_id=episode.episode_id, seq=seq, due_at=due, sent_at=at))
        await self.session.execute(insert(Event).values(event_id=uuid4(), group_id=rid, desk_id=desk_id,
            kind="sitting_reminder", audience="pico", reminder_id=rid, created_at=at, expires_at=expires))

    async def extend(self, reminder_id, expires):
        await self.session.execute(update(Event).where(Event.reminder_id == reminder_id).values(expires_at=expires))
