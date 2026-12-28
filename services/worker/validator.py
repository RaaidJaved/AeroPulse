import json
import os
from typing import Dict, Any, Tuple
from services.common.models import RawBatchPayload

class PayloadValidator:
    @staticmethod
    def validate_file(file_path: str) -> Tuple[bool, Any, str]:
        """Validate if staged batch file exists and conforms to required schema."""
        if not os.path.exists(file_path):
            return False, None, f"File not found: {file_path}"

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                raw_json = json.load(f)
        except Exception as e:
            return False, None, f"Corrupt JSON payload: {str(e)}"

        # Validate with Pydantic
        try:
            payload = RawBatchPayload.model_validate(raw_json)
            return True, payload, "Valid"
        except Exception as e:
            return False, None, f"Schema validation error: {str(e)}"
