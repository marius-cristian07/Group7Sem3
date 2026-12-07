from datetime import timedelta

# a reading older than this no longer counts as current
FRESH_FOR = timedelta(seconds=5)
FLAGS = ("position_lost", "overload_up", "overload_down", "anti_collision")


# a desk has a fault if it reports a collision or any safety flag
def active_fault(row):
    return row["source_status"] == "Collision" or any(row[f] is True for f in FLAGS)


# sorts a desk into error moving standing seated or why it is unknown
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


# keeps sitting time for the person at a desk and raises reminders
# the first comes after their limit and a snooze waits ten minutes
async def observe_sitting(db, desk_id, at, values=None, continuity="fresh"):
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
    await db.extend_episode(episode.id, at)
    previous = await db.latest(episode.id)
    if previous is None:
        seq = 1
        due = episode.started_at + timedelta(minutes=profile.sit_limit_min)
    elif previous.response == "snooze":
        seq = previous.seq + 1
        due = previous.response_at + timedelta(minutes=10)
    else:
        if previous.response is None:
            await db.extend(previous.id, at + FRESH_FOR)
        return
    if at >= due:
        await db.issue(episode, seq, at, at + FRESH_FOR)
