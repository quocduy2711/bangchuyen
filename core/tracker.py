"""
Product tracking and statistics module for the Conveyor Belt Sorting System.

Tracks per-sorter product counts, total sorted products, current product
in processing, sorting history, and system uptime. Provides a clean
interface for the main controller and telemetry publisher.
"""
import time
import logging
from typing import Dict, List

logger = logging.getLogger(__name__)


class ProductTracker:
    """
    Tracks product sorting statistics and current processing state.

    Maintains individual counters for each of the three sorters,
    a total product count, the identity of the product currently
    being processed, and a rolling history of the last 100 sorted products.
    """

    # Maximum number of entries retained in the sorting history buffer
    MAX_HISTORY_SIZE = 100

    def __init__(self) -> None:
        """
        Initialize the ProductTracker with zeroed counters and empty history.

        All counters start at zero. The system uptime clock starts at
        the moment of instantiation.
        """
        # Per-sorter counters (1-indexed sorters mapped to attributes)
        self._counter_1: int = 0
        self._counter_2: int = 0
        self._counter_3: int = 0

        # Currently processing product
        self._current_product_id: int = 0
        self._active_sorter: int = 0

        # Aggregate statistics
        self._start_time: float = time.time()
        self._total_products_sorted: int = 0

        # Rolling history of sorted products (newest last)
        self._sorting_history: List[Dict] = []

        logger.info("ProductTracker initialized with zeroed counters.")

    # ──────────────────────────────────────────
    # Current Product Management
    # ──────────────────────────────────────────

    def set_current_product(self, product_id: int, sorter_index: int) -> None:
        """
        Record the product currently being processed by the sorting system.

        Called when a product's ID has been read by the vision sensor and
        a target sorter has been determined.

        Args:
            product_id: The numeric ID of the product detected by the vision sensor.
            sorter_index: The 1-based index of the target sorter (1, 2, or 3).
        """
        self._current_product_id = product_id
        self._active_sorter = sorter_index
        logger.info(
            "Current product set: product_id=%d, target_sorter=%d",
            product_id, sorter_index,
        )

    def clear_current_product(self) -> None:
        """
        Clear the current product tracking information.

        Called after a product has been successfully sorted into its bin
        or when the system resets between cycles.
        """
        logger.debug(
            "Clearing current product (was product_id=%d, sorter=%d)",
            self._current_product_id, self._active_sorter,
        )
        self._current_product_id = 0
        self._active_sorter = 0

    # ──────────────────────────────────────────
    # Sorting Recording
    # ──────────────────────────────────────────

    def record_sorted_product(self, product_id: int, sorter_index: int) -> None:
        """
        Record that a product has been successfully sorted into a bin.

        Increments the appropriate per-sorter counter and the total count.
        Appends the event to the sorting history with a timestamp, and
        trims the history to the maximum buffer size.

        Args:
            product_id: The numeric ID of the sorted product.
            sorter_index: The 1-based sorter index that handled the product (1-3).
        """
        # Increment the correct per-sorter counter
        if sorter_index == 1:
            self._counter_1 += 1
        elif sorter_index == 2:
            self._counter_2 += 1
        elif sorter_index == 3:
            self._counter_3 += 1
        else:
            logger.warning(
                "record_sorted_product called with invalid sorter_index=%d",
                sorter_index,
            )

        # Increment total sorted count
        self._total_products_sorted += 1

        # Create a history entry with ISO-like timestamp
        history_entry = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "product_id": product_id,
            "sorter_index": sorter_index,
        }
        self._sorting_history.append(history_entry)

        # Trim history to maximum size (keep newest entries)
        if len(self._sorting_history) > self.MAX_HISTORY_SIZE:
            self._sorting_history = self._sorting_history[-self.MAX_HISTORY_SIZE:]

        logger.info(
            "Product sorted: product_id=%d → sorter_%d | Totals: S1=%d S2=%d S3=%d Total=%d",
            product_id, sorter_index,
            self._counter_1, self._counter_2, self._counter_3,
            self._total_products_sorted,
        )

    # ──────────────────────────────────────────
    # Data Retrieval
    # ──────────────────────────────────────────

    def get_counters(self) -> Dict[str, int]:
        """
        Get the current sorting counters for all sorters and the total.

        Returns:
            Dictionary with keys:
            - "counter_1": Products sorted by sorter 1
            - "counter_2": Products sorted by sorter 2
            - "counter_3": Products sorted by sorter 3
            - "products_total": Total products sorted across all sorters
        """
        return {
            "counter_1": self._counter_1,
            "counter_2": self._counter_2,
            "counter_3": self._counter_3,
            "products_total": self._total_products_sorted,
        }

    def get_current_product_info(self) -> Dict[str, int]:
        """
        Get information about the product currently being processed.

        Returns:
            Dictionary with keys:
            - "current_product_id": ID of the product (0 if none)
            - "active_sorter": Target sorter index (0 if none)
        """
        return {
            "current_product_id": self._current_product_id,
            "active_sorter": self._active_sorter,
        }

    def get_uptime_seconds(self) -> int:
        """
        Get the system uptime in whole seconds since the tracker was initialized.

        Returns:
            Integer number of seconds elapsed since initialization or last
            uptime reset.
        """
        return int(time.time() - self._start_time)

    def get_sorting_history(self, count: int = 10) -> List[Dict]:
        """
        Retrieve the most recent sorting history entries.

        Args:
            count: Number of recent entries to retrieve (default 10).
                   If count exceeds available history, all entries are returned.

        Returns:
            List of dictionaries, each containing:
            - "timestamp": ISO-format timestamp string
            - "product_id": Numeric product ID
            - "sorter_index": 1-based sorter index
            Ordered from oldest to newest within the returned slice.
        """
        return self._sorting_history[-count:]

    # ──────────────────────────────────────────
    # Reset Operations
    # ──────────────────────────────────────────

    def reset_counters(self) -> None:
        """
        Reset all sorting counters, total count, and clear the sorting history.

        Used when the operator requests a fresh count cycle or during
        system reconfiguration. Does NOT reset the uptime clock.
        """
        self._counter_1 = 0
        self._counter_2 = 0
        self._counter_3 = 0
        self._total_products_sorted = 0
        self._sorting_history.clear()

        logger.warning("All sorting counters and history have been RESET.")

    def reset_uptime(self) -> None:
        """
        Reset the uptime clock to the current time.

        Called during system restart or when the operator explicitly
        resets the uptime counter.
        """
        self._start_time = time.time()
        logger.info("Uptime clock has been RESET.")
