from datetime import timedelta

FRESH_FOR = timedelta(seconds=5)
FLAGS = ("position_lost", "overload_up", "overload_down", "anti_collision")


def active_fault(row):
    return row["source_status"] == "Collision" or any(row[f] is True for f in FLAGS)


def classify(row, continuity, threshold=1000):
    if continuity != "fresh":
        return continuity
    if row["source_status"] not in ("Normal", "Collision"):
        return "unknown"
    if active_fault(row):
        return "error"
    if row["height_mm"] is None or row["speed_mm_s"] is None or any(row[f] is None for f in FLAGS):
        return "unknown"
    if row["speed_mm_s"]:
        return "moving"
    return "standing" if row["height_mm"] >= threshold else "seated"


async def observe_sitting(db, desk_id, at, values=None, continuity="fresh"):
    """Apply one UTC observation inside the same transaction as the desk update."""
    profile = await db.active_profile(desk_id)
    if profile is None or at < profile.interpretation_started_at:
        return
    status = classify(values, continuity, (profile.sit_mm + profile.stand_mm) / 2)
    if status != "seated":
        await db.end_episode(profile.claim_id, status, at)
        return
    episode = await db.open_episode(profile.claim_id)
    if episode and at < episode.last_valid_at:
        return
    if episode and at - episode.last_valid_at > FRESH_FOR:
        await db.end_episode(profile.claim_id, "stale", episode.last_valid_at + FRESH_FOR)
        episode = None
    if episode is None:
        await db.start_episode(profile.claim_id, at)
        return
    await db.extend_episode(episode.episode_id, at)
    previous = await db.latest(episode.episode_id)
    if previous is None:
        seq = 1
        due = episode.started_at + timedelta(minutes=profile.sit_limit_min)
    elif previous.response == "snooze":
        seq = previous.seq + 1
        due = previous.response_at + timedelta(minutes=10)
    else:
        if previous.response is None:
            await db.extend(previous.reminder_id, at + FRESH_FOR)
        return
    if at >= due:
        await db.issue(episode, desk_id, seq, due, at, at + FRESH_FOR)
