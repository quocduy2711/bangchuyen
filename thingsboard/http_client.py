"""
ThingsBoard HTTP Client for periodic telemetry transmission.
Sends telemetry data via HTTP POST at regular intervals.
"""
import logging
import time
from typing import Dict, Any, Optional

import requests

from config.settings import (
    TB_HTTP_BASE_URL, TB_ACCESS_TOKEN,
    TB_TELEMETRY_ENDPOINT, TB_ATTRIBUTES_ENDPOINT,
    TB_HTTP_TIMEOUT, TB_HTTP_RETRIES,
)

logger = logging.getLogger(__name__)


class ThingsBoardHTTPClient:
    """
    HTTP client for sending periodic telemetry to ThingsBoard.
    
    Uses the ThingsBoard REST API:
    - POST /api/v1/{token}/telemetry  → time-series data
    - POST /api/v1/{token}/attributes → device attributes
    """

    def __init__(self, base_url: Optional[str] = None, access_token: Optional[str] = None):
        self._base_url = (base_url or TB_HTTP_BASE_URL).rstrip("/")
        self._access_token = access_token or TB_ACCESS_TOKEN
        self._telemetry_url = f"{self._base_url}/api/v1/{self._access_token}/telemetry"
        self._attributes_url = f"{self._base_url}/api/v1/{self._access_token}/attributes"
        self._session = requests.Session()
        self._session.headers.update({"Content-Type": "application/json"})
        self._consecutive_failures = 0
        self._total_sent = 0
        self._total_errors = 0
        logger.info(f"ThingsBoard HTTP client initialized: {self._base_url}")

    def send_telemetry(self, payload: Dict[str, Any]) -> bool:
        """
        Send telemetry data to ThingsBoard via HTTP POST.
        
        Args:
            payload: Dictionary of telemetry key-value pairs.
            
        Returns:
            True if successfully sent, False otherwise.
        """
        return self._post_with_retry(self._telemetry_url, payload, "telemetry")

    def send_attributes(self, payload: Dict[str, Any]) -> bool:
        """
        Send device attributes to ThingsBoard via HTTP POST.
        
        Args:
            payload: Dictionary of attribute key-value pairs.
            
        Returns:
            True if successfully sent, False otherwise.
        """
        return self._post_with_retry(self._attributes_url, payload, "attributes")

    def _post_with_retry(self, url: str, payload: Dict[str, Any], data_type: str) -> bool:
        """
        POST data with retry logic.
        
        Args:
            url: Target URL.
            payload: JSON payload.
            data_type: Label for logging (e.g., 'telemetry', 'attributes').
            
        Returns:
            True if any attempt succeeded.
        """
        for attempt in range(1, TB_HTTP_RETRIES + 1):
            try:
                response = self._session.post(
                    url,
                    json=payload,
                    timeout=TB_HTTP_TIMEOUT,
                )
                
                if response.status_code == 200:
                    self._total_sent += 1
                    self._consecutive_failures = 0
                    logger.debug(f"HTTP {data_type} sent successfully (attempt {attempt})")
                    return True
                else:
                    logger.warning(
                        f"HTTP {data_type} failed: status={response.status_code}, "
                        f"body={response.text[:200]}, attempt {attempt}/{TB_HTTP_RETRIES}"
                    )
            except requests.exceptions.Timeout:
                logger.warning(f"HTTP {data_type} timeout (attempt {attempt}/{TB_HTTP_RETRIES})")
            except requests.exceptions.ConnectionError as exc:
                logger.warning(f"HTTP {data_type} connection error (attempt {attempt}/{TB_HTTP_RETRIES}): {exc}")
            except requests.exceptions.RequestException as exc:
                logger.error(f"HTTP {data_type} request error (attempt {attempt}/{TB_HTTP_RETRIES}): {exc}")

            # Wait before retry (exponential backoff)
            if attempt < TB_HTTP_RETRIES:
                wait_time = min(2 ** attempt, 10)
                time.sleep(wait_time)

        self._total_errors += 1
        self._consecutive_failures += 1
        logger.error(f"HTTP {data_type} failed after {TB_HTTP_RETRIES} attempts")
        return False

    def check_connection(self) -> bool:
        """
        Check if ThingsBoard server is reachable.
        
        Returns:
            True if a simple GET to the base URL succeeds.
        """
        try:
            response = self._session.get(
                f"{self._base_url}/api/v1/{self._access_token}/attributes",
                timeout=TB_HTTP_TIMEOUT,
            )
            return response.status_code in (200, 401)  # 401 means server is up but token invalid
        except requests.exceptions.RequestException:
            return False

    def get_stats(self) -> Dict[str, int]:
        """Get transmission statistics."""
        return {
            "total_sent": self._total_sent,
            "total_errors": self._total_errors,
            "consecutive_failures": self._consecutive_failures,
        }

    def close(self):
        """Close the HTTP session."""
        self._session.close()
        logger.info("HTTP client closed")
