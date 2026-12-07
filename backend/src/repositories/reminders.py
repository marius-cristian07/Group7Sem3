from uuid import uuid4

from sqlalchemy import insert, select, update

from src.repositories.models import DeskClaim, Notification, SittingEpisode, User


class ReminderQueries:
    def __init__(self, session):
        self.session = session

    # the claim and sitting settings of whoever holds this desk
    async def active_profile(self, desk_id):
        return (await self.session.execute(select(
            DeskClaim.id.label("claim_id"), DeskClaim.interpretation_started_at,
            User.sit_mm, User.stand_mm, User.sit_limit_min
        ).join(User).where(DeskClaim.desk_id == desk_id, DeskClaim.released_at.is_(None))
            .with_for_update(of=DeskClaim))).one_or_none()

    async def open_episode(self, claim_id):
        return (await self.session.execute(select(SittingEpisode.__table__).where(
            SittingEpisode.claim_id == claim_id, SittingEpisode.ended_at.is_(None)))).one_or_none()

    async def extend_episode(self, episode_id, at):
        await self.session.execute(update(SittingEpisode).where(SittingEpisode.id == episode_id)
                                   .values(last_valid_at=at))

    async def start_episode(self, claim_id, at):
        self.session.add(SittingEpisode(id=uuid4(), claim_id=claim_id, started_at=at, last_valid_at=at))
        await self.session.flush()

    async def latest(self, episode_id):
        return (await self.session.execute(select(Notification.__table__).where(Notification.episode_id == episode_id)
            .order_by(Notification.seq.desc()).limit(1).with_for_update())).one_or_none()

    # closes the open sitting stretch and expires its unanswered reminder
    async def end_episode(self, claim_id, reason, at):
        episode = await self.open_episode(claim_id)
        if episode is None:
            return
        await self.session.execute(update(SittingEpisode).where(SittingEpisode.id == episode.id)
                                   .values(end_reason=reason, ended_at=at))
        reminder = await self.latest(episode.id)
        if reminder and reminder.response is None:
            await self.session.execute(update(Notification).where(Notification.id == reminder.id)
                                       .values(response="expired", response_at=at, expires_at=at))

    # creates the next reminder for a sitting stretch
    async def issue(self, episode, seq, at, expires):
        await self.session.execute(insert(Notification).values(
            id=uuid4(), kind="sitting_reminder", episode_id=episode.id, seq=seq, created_at=at, expires_at=expires))

    async def extend(self, reminder_id, expires):
        await self.session.execute(update(Notification).where(Notification.id == reminder_id)
                                   .values(expires_at=expires))
