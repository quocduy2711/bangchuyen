"""
Token-based single-product flow control for the Conveyor Belt Sorting System.

Implements a simple token/semaphore mechanism to ensure only one product
is being processed at a time on the conveyor belt. This prevents collisions
and ensures orderly sorting when the emitter creates new products.

Thread-safe for use across the main control loop and any auxiliary threads.
"""
import threading
import logging
import time

logger = logging.getLogger(__name__)


class QueueManager:
    """
    Token-based single-product flow controller.

    The conveyor sorting system processes one product at a time. The QueueManager
    acts as a binary semaphore (token): the main loop must acquire the token
    before emitting a new product, and releases it after the product has been
    successfully sorted (or after an error recovery).

    All public methods are thread-safe via an internal threading.Lock.
    """

    def __init__(self) -> None:
        """
        Initialize the QueueManager with the token available.

        The token starts in the available state, meaning the system is
        ready to begin processing a new product immediately.
        """
        self._token_available: bool = True
        self._lock: threading.Lock = threading.Lock()
        self._last_acquire_time: float = 0
        self._last_release_time: float = 0
        self._total_cycles: int = 0

        logger.info("QueueManager initialized. Token is available.")

    def acquire_token(self) -> bool:
        """
        Attempt to acquire the processing token.

        If the token is available, it is consumed (set to unavailable)
        and the acquire timestamp is recorded. Only one caller can hold
        the token at a time.

        Returns:
            True if the token was successfully acquired (was available).
            False if the token is already held by another processing cycle.
        """
        with self._lock:
            if self._token_available:
                self._token_available = False
                self._last_acquire_time = time.time()
                logger.info("Token ACQUIRED. Starting new product cycle.")
                return True
            else:
                logger.debug(
                    "Token acquire DENIED: already held (held for %.2f seconds).",
                    self.get_token_hold_duration(),
                )
                return False

    def release_token(self) -> None:
        """
        Release the processing token after a successful sorting cycle.

        Marks the token as available, records the release timestamp,
        and increments the total completed cycle counter. This allows
        the main loop to emit the next product.
        """
        with self._lock:
            self._token_available = True
            self._last_release_time = time.time()
            self._total_cycles += 1

            logger.info(
                "Token RELEASED. Cycle #%d complete. Ready for next product.",
                self._total_cycles,
            )

    def is_token_available(self) -> bool:
        """
        Check whether the processing token is currently available.

        Thread-safe read of the token state. Does not modify any state.

        Returns:
            True if the token is available (no product being processed).
            False if the token is held (a product is in the sorting pipeline).
        """
        with self._lock:
            return self._token_available

    def force_release(self) -> None:
        """
        Force-release the token without incrementing the cycle counter.

        Used during error recovery (e.g., after a JAM or EMERGENCY state)
        to return the system to a ready state without counting an
        incomplete cycle as a success.
        """
        with self._lock:
            was_held = not self._token_available
            self._token_available = True
            self._last_release_time = time.time()

            if was_held:
                logger.warning(
                    "Token FORCE-RELEASED (error recovery). "
                    "Cycle NOT counted. Total cycles remain at %d.",
                    self._total_cycles,
                )
            else:
                logger.debug(
                    "Force-release called but token was already available."
                )

    def get_cycle_count(self) -> int:
        """
        Get the total number of successfully completed sorting cycles.

        A cycle is counted only when the token is released via the normal
        release_token() method (not force_release).

        Returns:
            Integer count of completed cycles since initialization.
        """
        with self._lock:
            return self._total_cycles

    def get_token_hold_duration(self) -> float:
        """
        Get the elapsed time since the token was last acquired.

        Useful for detecting stuck cycles or monitoring processing time.
        Returns 0.0 if the token is currently available (not held).

        Returns:
            Duration in seconds as a float, or 0.0 if no token is held.
        """
        # Note: this method is also called internally from acquire_token
        # while the lock is already held, so we do NOT acquire the lock here.
        # External callers should treat this as an approximate value.
        if self._token_available:
            return 0.0

        if self._last_acquire_time == 0:
            return 0.0

        return time.time() - self._last_acquire_time
