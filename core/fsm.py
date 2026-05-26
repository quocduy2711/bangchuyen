"""
Finite State Machine (FSM) for the Conveyor Belt Sorting System.

Defines all possible conveyor states and manages validated transitions
between them. The FSM enforces strict transition rules to prevent
invalid state changes and provides timing/callback support for the
main control loop.
"""
import time
import logging
from enum import Enum, auto
from typing import Callable, Optional

logger = logging.getLogger(__name__)


class ConveyorState(Enum):
    """
    Enumeration of all possible states in the conveyor belt sorting system.

    State flow for normal operation:
        IDLE → EMITTING → WAITING_VISION → READING_ID → CLASSIFYING
        → SORTING → WAITING_REMOVAL → IDLE (cycle repeats)

    Fault states:
        JAM       - Product jam detected (timeout waiting for remover)
        EMERGENCY - Emergency stop button pressed
        STOPPED   - Normal stop requested by operator
    """
    IDLE = auto()              # System idle, ready to emit next product
    EMITTING = auto()          # Emitter is creating a new product
    WAITING_VISION = auto()    # Product on conveyor, waiting to reach vision sensor
    READING_ID = auto()        # Stop blade engaged, reading vision sensor ID
    CLASSIFYING = auto()       # Product ID read, determining target sorter
    SORTING = auto()           # Sorter activated, directing product to bin
    WAITING_REMOVAL = auto()   # Waiting for remover sensor to confirm product in bin
    JAM = auto()               # Product jam detected (timeout)
    EMERGENCY = auto()         # Emergency stop activated
    STOPPED = auto()           # System stopped by operator


# Valid state transition table: maps each state to its allowed next states
_VALID_TRANSITIONS = {
    ConveyorState.IDLE: {
        ConveyorState.EMITTING,
        ConveyorState.STOPPED,
        ConveyorState.EMERGENCY,
    },
    ConveyorState.EMITTING: {
        ConveyorState.WAITING_VISION,
        ConveyorState.STOPPED,
        ConveyorState.EMERGENCY,
    },
    ConveyorState.WAITING_VISION: {
        ConveyorState.READING_ID,
        ConveyorState.JAM,
        ConveyorState.STOPPED,
        ConveyorState.EMERGENCY,
    },
    ConveyorState.READING_ID: {
        ConveyorState.CLASSIFYING,
        ConveyorState.JAM,
        ConveyorState.STOPPED,
        ConveyorState.EMERGENCY,
    },
    ConveyorState.CLASSIFYING: {
        ConveyorState.SORTING,
        ConveyorState.JAM,
        ConveyorState.STOPPED,
        ConveyorState.EMERGENCY,
    },
    ConveyorState.SORTING: {
        ConveyorState.WAITING_REMOVAL,
        ConveyorState.JAM,
        ConveyorState.STOPPED,
        ConveyorState.EMERGENCY,
    },
    ConveyorState.WAITING_REMOVAL: {
        ConveyorState.IDLE,
        ConveyorState.JAM,
        ConveyorState.STOPPED,
        ConveyorState.EMERGENCY,
    },
    ConveyorState.JAM: {
        ConveyorState.IDLE,  # After operator reset
    },
    ConveyorState.EMERGENCY: {
        ConveyorState.IDLE,  # After emergency cleared
    },
    ConveyorState.STOPPED: {
        ConveyorState.IDLE,
        ConveyorState.EMERGENCY,
    },
}


class ConveyorFSM:
    """
    Finite State Machine managing the conveyor belt sorting process.

    Enforces valid state transitions, tracks timing for each state,
    and supports an optional callback for state change notifications.
    Thread-safe for single-writer usage (main control loop).
    """

    def __init__(self) -> None:
        """
        Initialize the FSM in the IDLE state.

        Sets up internal state tracking, timing, and the optional
        state change callback reference.
        """
        self._current_state: ConveyorState = ConveyorState.IDLE
        self._previous_state: Optional[ConveyorState] = None
        self._state_entry_time: float = time.time()
        self._on_state_change_callback: Optional[Callable] = None

        # Bug fix flag: tracks if a product is waiting for stop blade release
        # to prevent re-emitting before the current product clears the sensor zone
        self._product_waiting_release: bool = False

        logger.info(
            "ConveyorFSM initialized in state: %s", self._current_state.name
        )

    # ──────────────────────────────────────────
    # Properties
    # ──────────────────────────────────────────

    @property
    def current_state(self) -> ConveyorState:
        """
        Get the current state of the conveyor FSM.

        Returns:
            The current ConveyorState enum value.
        """
        return self._current_state

    @property
    def previous_state(self) -> Optional[ConveyorState]:
        """
        Get the previous state before the last transition.

        Returns:
            The previous ConveyorState, or None if no transition has occurred.
        """
        return self._previous_state

    @property
    def state_duration(self) -> float:
        """
        Get the elapsed time (in seconds) since entering the current state.

        Useful for timeout detection (e.g., JAM detection when a product
        does not reach the remover within the expected time).

        Returns:
            Duration in seconds as a float.
        """
        return time.time() - self._state_entry_time

    @property
    def product_waiting_release(self) -> bool:
        """
        Check if a product is waiting for stop blade release.

        This flag prevents the system from emitting a new product while
        the current product has not yet cleared the vision sensor zone.

        Returns:
            True if a product is pending release, False otherwise.
        """
        return self._product_waiting_release

    @product_waiting_release.setter
    def product_waiting_release(self, value: bool) -> None:
        """
        Set the product waiting release flag.

        Args:
            value: True to indicate a product is pending release,
                   False when the product has cleared the zone.
        """
        self._product_waiting_release = value
        logger.debug("product_waiting_release set to %s", value)

    # ──────────────────────────────────────────
    # Callback Registration
    # ──────────────────────────────────────────

    def set_on_state_change_callback(self, callback: Callable) -> None:
        """
        Register a callback function to be invoked on every state transition.

        The callback signature must be: callback(old_state, new_state)
        where both arguments are ConveyorState enum values.

        Args:
            callback: A callable accepting two ConveyorState arguments.
        """
        self._on_state_change_callback = callback
        logger.info("State change callback registered: %s", callback.__name__)

    # ──────────────────────────────────────────
    # State Transitions
    # ──────────────────────────────────────────

    def transition_to(self, new_state: ConveyorState) -> bool:
        """
        Attempt to transition the FSM to a new state.

        Validates the transition against the allowed transition table.
        If valid, updates the current state, records the entry time,
        and invokes the state change callback (if registered).

        Transitioning to the same state is treated as a no-op and returns True
        without invoking the callback.

        Args:
            new_state: The target ConveyorState to transition to.

        Returns:
            True if the transition was successful or was a no-op (same state).
            False if the transition is not allowed from the current state.
        """
        # Same-state transition is a no-op
        if new_state == self._current_state:
            return True

        # Validate the transition
        if not self._is_valid_transition(self._current_state, new_state):
            logger.warning(
                "INVALID transition: %s → %s (blocked by FSM rules)",
                self._current_state.name, new_state.name,
            )
            return False

        # Perform the transition
        old_state = self._current_state
        self._previous_state = old_state
        self._current_state = new_state
        self._state_entry_time = time.time()

        logger.info(
            "State transition: %s → %s", old_state.name, new_state.name
        )

        # Invoke the callback if registered
        if self._on_state_change_callback is not None:
            try:
                self._on_state_change_callback(old_state, new_state)
            except Exception as callback_error:
                logger.error(
                    "Error in state change callback: %s", callback_error
                )

        return True

    def _is_valid_transition(
        self, from_state: ConveyorState, to_state: ConveyorState
    ) -> bool:
        """
        Check whether a transition from one state to another is permitted.

        Uses the _VALID_TRANSITIONS lookup table defined at module level
        to enforce the conveyor belt sorting workflow constraints.

        Args:
            from_state: The current state.
            to_state: The proposed target state.

        Returns:
            True if the transition is allowed, False otherwise.
        """
        allowed_targets = _VALID_TRANSITIONS.get(from_state, set())
        return to_state in allowed_targets

    # ──────────────────────────────────────────
    # State Query Helpers
    # ──────────────────────────────────────────

    def is_running(self) -> bool:
        """
        Check if the system is actively processing a product.

        A running system is in one of the active processing states
        (not STOPPED, EMERGENCY, JAM, or IDLE).

        Returns:
            True if the FSM is in an active processing state.
        """
        non_running_states = {
            ConveyorState.STOPPED,
            ConveyorState.EMERGENCY,
            ConveyorState.JAM,
            ConveyorState.IDLE,
        }
        return self._current_state not in non_running_states

    def is_fault_state(self) -> bool:
        """
        Check if the system is in a fault/error state.

        Fault states require operator intervention before the system
        can return to normal operation.

        Returns:
            True if the current state is JAM or EMERGENCY.
        """
        fault_states = {
            ConveyorState.JAM,
            ConveyorState.EMERGENCY,
        }
        return self._current_state in fault_states

    # ──────────────────────────────────────────
    # Reset
    # ──────────────────────────────────────────

    def reset(self) -> None:
        """
        Force-reset the FSM to the IDLE state.

        Bypasses normal transition validation. Used during system
        initialization, after clearing faults, or during manual reset.
        Also clears the product_waiting_release flag.
        """
        old_state = self._current_state
        self._previous_state = old_state
        self._current_state = ConveyorState.IDLE
        self._state_entry_time = time.time()
        self._product_waiting_release = False

        logger.warning(
            "FSM RESET: %s → IDLE (forced)", old_state.name
        )
