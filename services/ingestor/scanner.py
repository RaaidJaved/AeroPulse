import os
import csv
import glob
from datetime import datetime
from typing import List, Dict, Any

class InboxScanner:
    def __init__(self, inbox_dir: str):
        self.inbox_dir = inbox_dir

    def scan_and_consume(self) -> List[Dict[str, Any]]:
        """Scans inbox folder for unconsumed CSV files."""
        csv_files = glob.glob(os.path.join(self.inbox_dir, "*.csv"))
        records = []

        for file_path in csv_files:
            try:
                with open(file_path, mode="r", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        records.append({
                            "icao24": str(row.get("icao24", "")).strip().lower(),
                            "callsign": str(row.get("callsign", "UNKNOWN")).strip(),
                            "origin_country": row.get("origin_country", "Unknown"),
                            "longitude": float(row.get("longitude", 0.0)),
                            "latitude": float(row.get("latitude", 0.0)),
                            "baro_altitude": float(row.get("baro_altitude", 0.0)),
                            "velocity": float(row.get("velocity", 0.0)),
                            "true_track": float(row.get("true_track", 0.0)),
                            "vertical_rate": float(row.get("vertical_rate", 0.0)),
                            "squawk": row.get("squawk", "1200"),
                            "source": "csv_inbox",
                            "recorded_at": row.get("recorded_at") or datetime.utcnow().isoformat() + "Z"
                        })
                # Rename processed file to avoid duplicate ingestions
                processed_path = f"{file_path}.processed"
                if os.path.exists(processed_path):
                    os.remove(processed_path)
                os.rename(file_path, processed_path)
            except Exception:
                continue

        return records
