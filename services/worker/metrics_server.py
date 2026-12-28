from prometheus_client import start_http_server, Counter, Histogram, Gauge

class WorkerMetrics:
    _instance = None

    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(WorkerMetrics, cls).__new__(cls)
            cls._instance._init_metrics()
        return cls._instance

    def _init_metrics(self):
        self.batches_processed = Counter(
            "aeropulse_worker_batches_processed_total",
            "Total batches processed by worker replicas",
            ["status"]
        )
        self.records_processed = Counter(
            "aeropulse_worker_records_processed_total",
            "Total flight records committed to PostgreSQL"
        )
        self.processing_latency = Histogram(
            "aeropulse_worker_processing_seconds",
            "Latency of batch transformation and storage in seconds",
            buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)
        )
        self.active_workers = Gauge(
            "aeropulse_worker_active_workers",
            "Worker instance heartbeat"
        )
        self.retries_count = Counter(
            "aeropulse_worker_retries_total",
            "Total batch retry attempts before DLQ routing"
        )

    def start_server(self, port: int):
        try:
            start_http_server(port)
            self.active_workers.set(1)
        except Exception:
            pass
