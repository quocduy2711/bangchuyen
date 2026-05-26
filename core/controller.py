"""
Main Controller (Orchestrator) for the Conveyor Belt Sorting System.
Coordinates FSM, Modbus I/O, product tracking, alarm engine, and ThingsBoard communication.
Implements the core sorting loop with token-based single-product flow control.
"""
import time
import logging
import threading
from typing import Optional

from config.settings import (
    MODBUS_HOST, MODBUS_PORT, MODBUS_SLAVE_ID, MODBUS_POLL_INTERVAL,
    EMITTER_PULSE_DURATION, VISION_READ_DELAY, TELEMETRY_INTERVAL,
    SORTING_MAP, SORTER_CONFIG, SORTER_RETURN_DELAY,
    CoilAddress, InputAddress, InputRegisterAddress,
)
from core.fsm import ConveyorFSM, ConveyorState
from core.modbus import ModbusInterface
from core.tracker import ProductTracker
from core.queue_manager import QueueManager
from core.alarms import AlarmEngine, AlarmType
from core.rpc import RPCHandler
from core.telemetry import TelemetryAssembler

logger = logging.getLogger(__name__)


class ConveyorController:
    """
    The central brain of the conveyor belt sorting system.
    
    Responsibilities:
    - Reads sensors from Factory I/O via Modbus TCP every scan cycle.
    - Drives the FSM through product lifecycle states.
    - Enforces single-product-at-a-time via token mechanism.
    - Detects conveyor jams using a watchdog timer.
    - Handles emergency stop and start/stop buttons.
    - Dispatches telemetry via HTTP (periodic) and MQTT (event-driven).
    - Processes incoming RPC commands from ThingsBoard.
    """

    def __init__(self):
        # ── Core Components ──
        self._modbus = ModbusInterface(MODBUS_HOST, MODBUS_PORT, MODBUS_SLAVE_ID)
        self._fsm = ConveyorFSM()
        self._tracker = ProductTracker()
        self._queue = QueueManager()
        self._alarm_engine = AlarmEngine()
        self._rpc_handler = RPCHandler()
        self._telemetry = TelemetryAssembler()

        # ── ThingsBoard Clients (set externally) ──
        self._http_client = None
        self._mqtt_client = None

        # ── Runtime State ──
        self._running = False
        self._machine_started = False
        self._mode = "auto"  # "auto" or "manual"
        self._shutdown_event = threading.Event()

        # ── Emitter timing ──
        self._emitter_start_time: Optional[float] = None

        # ── Vision reading timing ──
        self._vision_read_start_time: Optional[float] = None
        self._pending_product_id: int = 0

        # ── Current sorting target ──
        self._active_sorter_index: int = 0

        # ── Telemetry timing ──
        self._last_telemetry_time: float = 0

        # ── Previous sensor states (for edge detection) ──
        self._prev_start_button = False
        self._prev_stop_button = False
        self._prev_emergency = False
        self._prev_vision_id = 0

        # ── Wire up components ──
        self._rpc_handler.set_controller(self)
        self._telemetry.set_components(self._tracker, self._fsm, self._alarm_engine)
        self._fsm.set_on_state_change_callback(self._on_fsm_state_change)
        self._alarm_engine.set_on_alarm_triggered(self._on_alarm_triggered)
        self._alarm_engine.set_on_alarm_cleared(self._on_alarm_cleared)

        logger.info("ConveyorController initialized")

    # ══════════════════════════════════════════════
    # Public API (used by RPC and main.py)
    # ══════════════════════════════════════════════

    def set_http_client(self, http_client):
        """Inject the ThingsBoard HTTP client."""
        self._http_client = http_client
        logger.info("HTTP client linked to controller")

    def set_mqtt_client(self, mqtt_client):
        """Inject the ThingsBoard MQTT client."""
        self._mqtt_client = mqtt_client
        logger.info("MQTT client linked to controller")

    def get_rpc_handler(self) -> RPCHandler:
        """Return the RPC handler for MQTT client to dispatch requests to."""
        return self._rpc_handler

    def start(self):
        """Start the conveyor system (equivalent to pressing the Start button)."""
        if self._fsm.is_fault_state():
            logger.warning("Cannot start: system is in fault state. Reset alarms first.")
            return
        self._machine_started = True
        self._telemetry.set_machine_running(True)
        self._modbus.write_coil(CoilAddress.ENTRY_CONVEYOR, True)
        self._modbus.write_coil(CoilAddress.EXIT_CONVEYOR, True)
        self._modbus.write_coil(CoilAddress.START_LIGHT, True)
        self._modbus.write_coil(CoilAddress.STOP_LIGHT, False)
        if self._fsm.current_state == ConveyorState.STOPPED:
            self._fsm.transition_to(ConveyorState.IDLE)
        logger.info("Machine STARTED")

    def stop(self):
        """Stop the conveyor system (equivalent to pressing the Stop button)."""
        self._machine_started = False
        self._telemetry.set_machine_running(False)
        self._modbus.write_coil(CoilAddress.ENTRY_CONVEYOR, False)
        self._modbus.write_coil(CoilAddress.EXIT_CONVEYOR, False)
        self._modbus.write_coil(CoilAddress.START_LIGHT, False)
        self._modbus.write_coil(CoilAddress.STOP_LIGHT, True)
        self._modbus.write_coil(CoilAddress.EMITTER, False)
        self._deactivate_all_sorters()
        self._fsm.transition_to(ConveyorState.STOPPED)
        self._queue.force_release()
        self._alarm_engine.reset_jam_watchdog()
        logger.info("Machine STOPPED")

    def set_mode(self, mode: str):
        """Set operating mode ('auto' or 'manual')."""
        self._mode = mode
        self._telemetry.set_machine_mode(mode)
        logger.info(f"Mode set to: {mode}")

    def reset_alarms(self):
        """Clear all active alarms and return to IDLE state."""
        self._alarm_engine.clear_all_alarms()
        self._alarm_engine.reset_jam_watchdog()
        self._queue.force_release()
        self._fsm.reset()
        self._modbus.write_coil(CoilAddress.STOP_BLADE, False)
        self._deactivate_all_sorters()
        logger.info("All alarms reset, system returned to IDLE")

    def reset_counters(self):
        """Reset all product counters to zero."""
        self._tracker.reset_counters()
        # Also reset Factory I/O holding registers
        from config.settings import HoldingRegisterAddress
        self._modbus.write_holding_register(HoldingRegisterAddress.COUNTER_1, 0)
        self._modbus.write_holding_register(HoldingRegisterAddress.COUNTER_2, 0)
        self._modbus.write_holding_register(HoldingRegisterAddress.COUNTER_3, 0)
        logger.info("All counters reset to zero")

    def trigger_emergency(self):
        """Trigger emergency stop from software/RPC."""
        self._handle_emergency_stop()

    def get_full_status(self) -> dict:
        """Get comprehensive system status."""
        return self._telemetry.build_full_status_payload()

    # ══════════════════════════════════════════════
    # Main Run Loop
    # ══════════════════════════════════════════════

    def initialize(self) -> bool:
        """
        Initialize all connections. Must be called before run().
        Returns True if Modbus connection succeeded.
        """
        logger.info("Initializing controller...")
        modbus_ok = self._modbus.connect()
        if not modbus_ok:
            logger.error("Failed to connect to Factory I/O Modbus server")
            return False
        
        # Initialize actuators to safe state
        self._modbus.shutdown_all_actuators()
        self._modbus.write_coil(CoilAddress.STOP_LIGHT, True)
        
        logger.info("Controller initialization complete")
        return True

    def run(self):
        """
        Main control loop. Runs until shutdown_event is set.
        Each iteration:
        1. Read all sensors
        2. Handle buttons (start/stop/emergency)
        3. Process FSM logic
        4. Check jam watchdog
        5. Send periodic telemetry
        """
        self._running = True
        logger.info("=== MAIN CONTROL LOOP STARTED ===")

        try:
            while not self._shutdown_event.is_set():
                cycle_start = time.time()

                try:
                    self._scan_cycle()
                except Exception as exc:
                    logger.error(f"Error in scan cycle: {exc}", exc_info=True)
                    time.sleep(0.5)  # Prevent tight error loop

                # Maintain consistent cycle time
                elapsed = time.time() - cycle_start
                sleep_time = max(0, MODBUS_POLL_INTERVAL - elapsed)
                if sleep_time > 0:
                    time.sleep(sleep_time)

        except KeyboardInterrupt:
            logger.info("Keyboard interrupt received")
        finally:
            self._running = False
            self._shutdown()

    def request_shutdown(self):
        """Signal the main loop to stop."""
        self._shutdown_event.set()

    # ══════════════════════════════════════════════
    # Core Scan Cycle
    # ══════════════════════════════════════════════

    def _scan_cycle(self):
        """Single scan cycle - called every MODBUS_POLL_INTERVAL."""
        # 1. Read all sensor inputs
        sensors = self._modbus.read_all_sensors()
        if sensors is None:
            logger.warning("Failed to read sensors, skipping cycle")
            return

        # 2. Handle mode switch
        if sensors["auto_mode"]:
            if self._mode != "auto":
                self.set_mode("auto")
        elif sensors["manual_mode"]:
            if self._mode != "manual":
                self.set_mode("manual")

        # 3. Handle emergency stop (highest priority)
        if sensors["emergency_stop"] and not self._prev_emergency:
            self._handle_emergency_stop()
        elif not sensors["emergency_stop"] and self._prev_emergency:
            logger.info("Emergency stop released")
        self._prev_emergency = sensors["emergency_stop"]

        # If in emergency or jam state, skip normal processing
        if self._fsm.current_state in (ConveyorState.EMERGENCY, ConveyorState.JAM):
            self._send_periodic_telemetry()
            return

        # 4. Handle start/stop buttons (rising edge detection)
        if sensors["start_button"] and not self._prev_start_button:
            self.start()
        self._prev_start_button = sensors["start_button"]

        if sensors["stop_button"] and not self._prev_stop_button:
            self.stop()
        self._prev_stop_button = sensors["stop_button"]

        # 5. Process FSM states (only in auto mode and machine started)
        if self._machine_started and self._mode == "auto":
            self._process_fsm(sensors)

        # 6. Check jam watchdog
        if self._alarm_engine.check_jam_timeout():
            self._handle_jam()

        # 7. Send periodic HTTP telemetry
        self._send_periodic_telemetry()

    # ══════════════════════════════════════════════
    # FSM State Processing
    # ══════════════════════════════════════════════

    def _process_fsm(self, sensors: dict):
        """
        Process the current FSM state and execute corresponding actions.
        This is the heart of the sorting logic.
        """
        state = self._fsm.current_state

        if state == ConveyorState.IDLE:
            self._process_idle_state(sensors)

        elif state == ConveyorState.EMITTING:
            self._process_emitting_state()

        elif state == ConveyorState.WAITING_VISION:
            self._process_waiting_vision_state(sensors)

        elif state == ConveyorState.READING_ID:
            self._process_reading_id_state(sensors)

        elif state == ConveyorState.CLASSIFYING:
            self._process_classifying_state()

        elif state == ConveyorState.SORTING:
            self._process_sorting_state()

        elif state == ConveyorState.WAITING_REMOVAL:
            self._process_waiting_removal_state()

    def _process_idle_state(self, sensors: dict):
        """
        IDLE state: Check if token is available and emit a new product.
        Only emits when the conveyor line is completely empty (token mechanism).
        """
        if self._queue.is_token_available():
            if self._queue.acquire_token():
                # Pulse the emitter for EMITTER_PULSE_DURATION
                self._modbus.write_coil(CoilAddress.EMITTER, True)
                self._emitter_start_time = time.time()
                self._fsm.transition_to(ConveyorState.EMITTING)
                logger.info("Token acquired, emitter activated")

    def _process_emitting_state(self):
        """
        EMITTING state: Wait for emitter pulse duration, then turn off emitter.
        """
        if self._emitter_start_time is None:
            return

        elapsed = time.time() - self._emitter_start_time
        if elapsed >= EMITTER_PULSE_DURATION:
            self._modbus.write_coil(CoilAddress.EMITTER, False)
            self._emitter_start_time = None
            self._fsm.transition_to(ConveyorState.WAITING_VISION)
            logger.info("Emitter pulse complete, waiting for vision sensor")

    def _process_waiting_vision_state(self, sensors: dict):
        """
        WAITING_VISION state: Wait for the vision sensor to detect the product.
        When detected, activate stop blade and start reading delay.
        """
        vision_id = sensors["vision_sensor_id"]

        if vision_id > 0 and self._prev_vision_id == 0:
            # Product detected by vision sensor
            logger.info(f"Vision sensor detected product, raw ID: {vision_id}")

            # Activate stop blade to hold the product
            self._modbus.write_coil(CoilAddress.STOP_BLADE, True)

            # Start the 2-second reading delay
            self._vision_read_start_time = time.time()
            self._pending_product_id = vision_id

            # Start jam watchdog
            self._alarm_engine.start_jam_watchdog()

            self._fsm.transition_to(ConveyorState.READING_ID)
            logger.info(f"Stop blade ON, reading product ID in {VISION_READ_DELAY}s")

        self._prev_vision_id = sensors["vision_sensor_id"]

    def _process_reading_id_state(self, sensors: dict):
        """
        READING_ID state: Wait for the vision read delay, then classify.
        """
        if self._vision_read_start_time is None:
            return

        elapsed = time.time() - self._vision_read_start_time
        if elapsed >= VISION_READ_DELAY:
            # Re-read the vision sensor for the final product ID
            final_id = self._modbus.read_input_register(InputRegisterAddress.VISION_SENSOR)
            if final_id > 0:
                self._pending_product_id = final_id

            logger.info(f"Product ID confirmed: {self._pending_product_id}")

            # Release stop blade
            self._modbus.write_coil(CoilAddress.STOP_BLADE, False)
            self._vision_read_start_time = None

            # Determine target sorter
            sorter_index = SORTING_MAP.get(self._pending_product_id, 1)
            self._active_sorter_index = sorter_index

            # Update tracker
            self._tracker.set_current_product(self._pending_product_id, sorter_index)

            self._fsm.transition_to(ConveyorState.CLASSIFYING)
            logger.info(f"Product {self._pending_product_id} → Sorter {sorter_index}")

        # Update prev vision for edge detection
        self._prev_vision_id = sensors["vision_sensor_id"]

    def _process_classifying_state(self):
        """
        CLASSIFYING state: Activate the target sorter.
        """
        sorter_config = SORTER_CONFIG.get(self._active_sorter_index)
        if sorter_config is None:
            logger.error(f"Invalid sorter index: {self._active_sorter_index}")
            self._fsm.transition_to(ConveyorState.JAM)
            return

        # Activate sorter belt and turn
        self._modbus.write_coil(sorter_config["belt_coil"], True)
        self._modbus.write_coil(sorter_config["turn_coil"], True)

        self._fsm.transition_to(ConveyorState.SORTING)
        logger.info(f"Sorter {self._active_sorter_index} activated (belt + turn ON)")

    def _process_sorting_state(self):
        """
        SORTING state: Product is moving along the sorter.
        Transition to WAITING_REMOVAL immediately (the remover monitors the drop).
        """
        self._fsm.transition_to(ConveyorState.WAITING_REMOVAL)
        logger.info(f"Waiting for product removal at Sorter {self._active_sorter_index}")

    def _process_waiting_removal_state(self):
        """
        WAITING_REMOVAL state: Monitor the remover sensor for the active sorter.
        When the remover detects the product has dropped:
        1. Record the sorted product
        2. Deactivate the sorter
        3. Release the token
        4. Return to IDLE
        """
        sorter_config = SORTER_CONFIG.get(self._active_sorter_index)
        if sorter_config is None:
            return

        # Read the remover state for the active sorter
        remover_address = sorter_config["remover_coil"]
        remover_detected = self._modbus.read_discrete_input(remover_address)

        if remover_detected:
            product_id = self._pending_product_id
            sorter_index = self._active_sorter_index

            logger.info(f"Remover {sorter_index} detected product drop!")

            # 1. Record sorted product
            self._tracker.record_sorted_product(product_id, sorter_index)

            # 2. Update Factory I/O counter
            counter_reg = sorter_config["counter_register"]
            current_count = self._modbus.read_holding_register(counter_reg)
            self._modbus.write_holding_register(counter_reg, current_count + 1)

            # 3. Deactivate sorter (return to default position)
            time.sleep(SORTER_RETURN_DELAY)
            self._modbus.write_coil(sorter_config["belt_coil"], False)
            self._modbus.write_coil(sorter_config["turn_coil"], False)

            # 4. Reset jam watchdog
            self._alarm_engine.reset_jam_watchdog()

            # 5. Handle stop blade bug fix
            if self._fsm.product_waiting_release:
                self._modbus.write_coil(CoilAddress.STOP_BLADE, False)
                self._fsm.product_waiting_release = False
                logger.info("Stop blade released for waiting product")

            # 6. Clear current product
            self._tracker.clear_current_product()
            self._pending_product_id = 0
            self._active_sorter_index = 0

            # 7. Release token
            self._queue.release_token()

            # 8. Publish MQTT event
            self._publish_sorting_event(product_id, sorter_index)

            # 9. Transition back to IDLE
            self._fsm.transition_to(ConveyorState.IDLE)
            logger.info(f"Product {product_id} sorted to bin {sorter_index}. Token released. Cycle complete.")

    # ══════════════════════════════════════════════
    # Emergency & Jam Handling
    # ══════════════════════════════════════════════

    def _handle_emergency_stop(self):
        """Handle emergency stop activation."""
        logger.critical("EMERGENCY STOP ACTIVATED")
        self._machine_started = False
        self._telemetry.set_machine_running(False)
        
        # Shut down all actuators
        self._modbus.shutdown_all_actuators()
        self._modbus.write_coil(CoilAddress.STOP_LIGHT, True)
        
        # Set alarm
        self._alarm_engine.set_emergency(True)
        
        # Force release token
        self._queue.force_release()
        self._alarm_engine.reset_jam_watchdog()
        
        # Transition FSM
        self._fsm.transition_to(ConveyorState.EMERGENCY)

    def _handle_jam(self):
        """Handle conveyor jam detection."""
        logger.critical("CONVEYOR JAM - SHUTTING DOWN CONVEYORS")
        self._machine_started = False
        self._telemetry.set_machine_running(False)
        
        # Stop conveyors and sorters
        self._modbus.write_coil(CoilAddress.ENTRY_CONVEYOR, False)
        self._modbus.write_coil(CoilAddress.EXIT_CONVEYOR, False)
        self._modbus.write_coil(CoilAddress.EMITTER, False)
        self._deactivate_all_sorters()
        
        self._modbus.write_coil(CoilAddress.STOP_LIGHT, True)
        self._modbus.write_coil(CoilAddress.START_LIGHT, False)
        
        # Transition FSM
        self._fsm.transition_to(ConveyorState.JAM)
        
        # Publish alarm event
        self._publish_alarm_event("CONVEYOR_JAM", True)

    # ══════════════════════════════════════════════
    # Sorter Helpers
    # ══════════════════════════════════════════════

    def _deactivate_all_sorters(self):
        """Turn off all sorter belts and turns."""
        for idx in (1, 2, 3):
            config = SORTER_CONFIG[idx]
            self._modbus.write_coil(config["belt_coil"], False)
            self._modbus.write_coil(config["turn_coil"], False)

    # ══════════════════════════════════════════════
    # ThingsBoard Communication
    # ══════════════════════════════════════════════

    def _send_periodic_telemetry(self):
        """Send HTTP telemetry at the configured interval."""
        now = time.time()
        if now - self._last_telemetry_time >= TELEMETRY_INTERVAL:
            self._last_telemetry_time = now
            payload = self._telemetry.build_http_payload()
            if self._http_client:
                try:
                    self._http_client.send_telemetry(payload)
                except Exception as exc:
                    logger.error(f"HTTP telemetry send failed: {exc}")

    def _publish_sorting_event(self, product_id: int, sorter_index: int):
        """Publish a product-sorted event via MQTT."""
        if self._mqtt_client:
            try:
                payload = self._telemetry.build_mqtt_sorting_event(product_id, sorter_index)
                self._mqtt_client.publish_event(payload)
            except Exception as exc:
                logger.error(f"MQTT sorting event publish failed: {exc}")

    def _publish_alarm_event(self, alarm_type: str, active: bool):
        """Publish an alarm state change event via MQTT."""
        if self._mqtt_client:
            try:
                payload = self._telemetry.build_mqtt_alarm_event(alarm_type, active)
                self._mqtt_client.publish_event(payload)
            except Exception as exc:
                logger.error(f"MQTT alarm event publish failed: {exc}")

    # ══════════════════════════════════════════════
    # FSM & Alarm Callbacks
    # ══════════════════════════════════════════════

    def _on_fsm_state_change(self, old_state: ConveyorState, new_state: ConveyorState):
        """Callback invoked whenever the FSM transitions to a new state."""
        logger.info(f"FSM: {old_state.name} → {new_state.name}")

    def _on_alarm_triggered(self, alarm):
        """Callback when a new alarm is triggered."""
        self._publish_alarm_event(alarm.alarm_type.name, True)

    def _on_alarm_cleared(self, alarm):
        """Callback when an alarm is cleared."""
        self._publish_alarm_event(alarm.alarm_type.name, False)

    # ══════════════════════════════════════════════
    # Shutdown
    # ══════════════════════════════════════════════

    def _shutdown(self):
        """Graceful shutdown: stop actuators, close connections."""
        logger.info("Shutting down controller...")
        try:
            self._modbus.shutdown_all_actuators()
            self._modbus.disconnect()
        except Exception as exc:
            logger.error(f"Error during Modbus shutdown: {exc}")
        logger.info("Controller shutdown complete")
