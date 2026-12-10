from redis import Redis
from rq import Queue

from app.config import get_settings

redis_conn = Redis.from_url(get_settings().redis_url)
antrean = Queue("bot", connection=redis_conn)
