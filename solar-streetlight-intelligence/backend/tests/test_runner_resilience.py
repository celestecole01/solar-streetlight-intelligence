import asyncio

from app.core.sse import EventHub
from app.simulator.runner import SimRunner


def test_runner_survives_a_failing_tick_and_reports_it(factory):
    r = SimRunner(factory, EventHub())
    calls = {"n": 0}

    def boom(n):
        calls["n"] += 1
        raise RuntimeError("db exploded")

    r._work = boom

    async def go():
        r.speed, r.running = 60, True
        r._task = asyncio.get_running_loop().create_task(r._loop())
        await asyncio.sleep(2.6)
        await r.stop()

    asyncio.run(go())
    assert calls["n"] >= 2 and r.error_count >= 2 and "db exploded" in (r.last_error or "")
    assert r.status()["last_error"] and r.status()["error_count"] >= 2
