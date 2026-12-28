import asyncio
import redis.asyncio as aioredis
from config.settings import settings
from services.common.logging import setup_logger
from services.api.websocket_manager import ws_manager

logger = setup_logger("api-redis-subscriber")

async def start_redis_listener():
    logger.info("Connecting async Redis Pub/Sub listener...", channel=settings.REDIS_CHANNEL)
    while True:
        r = None
        pubsub = None
        try:
            r = aioredis.from_url(
                settings.redis_url,
                decode_responses=True,
                health_check_interval=30,
                socket_connect_timeout=5,
                socket_keepalive=True,
                retry_on_timeout=True,
            )
            pubsub = r.pubsub()
            await pubsub.subscribe(settings.REDIS_CHANNEL)
            logger.info("Subscribed to Redis channel", channel=settings.REDIS_CHANNEL)

            while True:
                message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if message and message.get("type") == "message":
                    payload = message["data"]
                    sent = await ws_manager.broadcast(payload)
                    logger.info("Broadcasted live batch", clients=sent)
        except asyncio.CancelledError:
            logger.info("Redis Pub/Sub listener cancelled")
            break
        except Exception as e:
            logger.warning("Redis pub/sub connection error, reconnecting in 3 seconds...", error=str(e))
            await asyncio.sleep(3)
        finally:
            if pubsub is not None:
                try:
                    await pubsub.unsubscribe(settings.REDIS_CHANNEL)
                    await pubsub.aclose()
                except Exception:
                    pass
            if r is not None:
                try:
                    await r.aclose()
                except Exception:
                    pass
