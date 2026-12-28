import time
from config.settings import settings
from services.common.logging import setup_logger
from services.ingestor.main import IngestorService

logger = setup_logger("ingestor-scheduler")

def start_scheduler():
    interval = max(10, settings.INGESTION_INTERVAL_SECONDS)
    logger.info("Ingestor daemon started", interval_seconds=interval)
    service = IngestorService()

    while True:
        cycle_start = time.monotonic()
        try:
            service.run_cycle()
        except Exception as e:
            logger.error("Ingestion loop cycle failed", error=str(e))
        elapsed = time.monotonic() - cycle_start
        sleep_for = max(5.0, interval - elapsed)
        time.sleep(sleep_for)

if __name__ == "__main__":
    start_scheduler()
