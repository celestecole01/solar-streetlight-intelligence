import asyncio

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse

from app import state
from app.api.v1.deps import check_source

router = APIRouter(tags=["stream"])


@router.get("/stream")
async def stream(request: Request, data_source: str | None = Query(default=None)):
    if data_source:
        check_source(data_source)
    sub = state.hub.subscribe(data_source)

    async def gen():
        try:
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    yield await asyncio.wait_for(sub.queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            state.hub.unsubscribe(sub)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
