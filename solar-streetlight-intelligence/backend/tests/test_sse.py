import asyncio
from app.core.sse import EventHub, format_sse


def test_format_sse():
    s = format_sse("reading", {"a": 1}, 7)
    assert s == "id: 7\nevent: reading\ndata: {\"a\":1}\n\n"


def test_publish_filter_and_drop_oldest():
    async def main():
        hub = EventHub(maxsize=2)
        hub.bind_loop(asyncio.get_running_loop())
        live, twin = hub.subscribe("live_esp32"), hub.subscribe("virtual_twin")
        for i in range(3):
            hub.publish("reading", {"i": i}, "virtual_twin")
        assert live.queue.qsize() == 0                      # never leaks other sources
        assert twin.queue.qsize() == 2 and twin.dropped == 1
        first = await twin.queue.get()
        assert '"i":1' in first                              # oldest was dropped
        hub.unsubscribe(live)
        assert hub.subscriber_count == 1
    asyncio.run(main())


def test_publish_from_worker_thread():
    async def main():
        hub = EventHub()
        hub.bind_loop(asyncio.get_running_loop())
        sub = hub.subscribe()
        await asyncio.to_thread(hub.publish, "reading", {"x": 1}, "live_esp32")
        msg = await asyncio.wait_for(sub.queue.get(), 1)
        assert "event: reading" in msg
    asyncio.run(main())
