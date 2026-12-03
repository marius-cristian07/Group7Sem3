"""Retention must bound history without erasing dispatch and replay evidence."""
from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from src.repositories.models import DeskError, DeskReading
from src.services.accounts import AccountError
from test_cleaning import demo
from test_commands import gate


@pytest.mark.anyio
async def test_history_caps_and_evicted_collision():
    async with gate() as g:
        cmd = await g.create()
        await g.due(cmd)
        await g.control.poll_once()
        g.source.snapshot = replace(g.source.seated, anti_collision=True)
        await g.fresh(1)
        errors = tuple((n, 93) for n in range(10))
        for n in range(25):
            g.source.snapshot = replace(g.source.seated, height_mm=730+n, errors=errors)
            await g.fresh(1)
        async with g.sessions() as s:
            history = (await s.scalars(select(DeskReading))).all()
            assert len(history) == 20 and all(not row.anti_collision for row in history)
            retained = (await s.scalars(select(DeskError))).all()
            assert {row.source_time_s for row in retained} == set(range(5, 10))
            assert len({row.first_observed_at for row in retained}) == 1
        await g.control.poll_once()
        assert (await g.read(cmd))["state"] == "failed"
        assert g.puts == [752]


@pytest.mark.anyio
async def test_expired_operation_replay_and_request_conflict():
    async with demo() as g:
        settings = {"scope":{"all":True}, "raise_mm":720}
        key = uuid4()
        first = await g.service.start(g.manager,key,group=settings)
        # A newer no-op replaces the first in the manager view.
        await g.fresh(1)
        second = await g.service.start(g.manager,uuid4(),group=settings)
        g.clock.now += timedelta(hours=2)
        await g.service.tick()
        assert [row["run_id"] for row in (await g.service.runs(g.manager))["items"]] == [second["run_id"]]
        assert await g.service.start(g.manager,key,group=settings) == first | {"state":"archived"}
        with pytest.raises(AccountError, match="Request id conflict"):
            await g.service.start(g.manager,key,group=settings | {"raise_mm":900})
        assert g.fleet.puts == []
