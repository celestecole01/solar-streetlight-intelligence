from app.config import settings
from app.core.rate_limit import SlidingWindowLimiter
from app.core.sse import EventHub

hub = EventHub()
limiter = SlidingWindowLimiter(settings.rate_limit_per_min, 60.0)
runner = None  # set in main.lifespan (needs the DB session factory)
