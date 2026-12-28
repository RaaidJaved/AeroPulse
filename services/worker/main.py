import sys
from config.settings import settings
from services.common.logging import setup_logger
from services.worker.metrics_server import WorkerMetrics
from services.worker.consumer import BatchConsumer

logger = setup_logger("worker")

def main():
    logger.info("Initializing AeroPulse Worker service...")

    # Start Prometheus telemetry exporter
    metrics = WorkerMetrics()
    metrics.start_server(settings.WORKER_METRICS_PORT)
    logger.info("Prometheus metrics server active", port=settings.WORKER_METRICS_PORT)

    # Launch AMQP batch consumer
    consumer = BatchConsumer()
    consumer.start_consuming()

if __name__ == "__main__":
    main()
