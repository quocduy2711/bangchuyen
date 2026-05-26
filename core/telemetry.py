"""
Telemetry Assembler for the Conveyor Belt Sorting System.
Collects data from all modules and formats payloads for ThingsBoard.
"""
import time
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)


class TelemetryAssembler:
    """
    Assembles telemetry data from various system components into
    standardized payloads for HTTP and MQTT transmission to ThingsBoard.
    """

    def __init__(self):
        self._tracker = None
        self._fsm = None
        self._alarm_engine = None
        self._machine_mode = "auto"  # auto or manual
        self._machine_running = False
        logger.info("Telemetry Assembler initialized")

    def set_components(self, tracker, fsm, alarm_engine):
        """
        Set references to system components for data collection.
        
        Args:
            tracker: ProductTracker instance
            fsm: ConveyorFSM instance
            alarm_engine: AlarmEngine instance
        """
        self._tracker = tracker
        self._fsm = fsm
        self._alarm_engine = alarm_engine
        logger.info("Telemetry components linked")

    def set_machine_mode(self, mode: str):
        """Update the current machine mode ('auto' or 'manual')."""
        self._machine_mode = mode

    def set_machine_running(self, running: bool):
        """Update whether the machine is currently running."""
        self._machine_running = running

    def _determine_machine_status(self) -> str:
        """
        Determine the current machine status string based on FSM state.
        Returns one of: 'running', 'stop', 'jam', 'emergency'.
        """
        if self._fsm is None:
            return "stop"
        
        from core.fsm import ConveyorState
        state = self._fsm.current_state
        
        if state == ConveyorState.JAM:
            return "jam"
        elif state == ConveyorState.EMERGENCY:
            return "emergency"
        elif state == ConveyorState.STOPPED:
            return "stop"
        else:
            return "running" if self._machine_running else "stop"

    def build_http_payload(self) -> Dict[str, Any]:
        """
        Build the periodic HTTP telemetry payload.
        Sent every TELEMETRY_INTERVAL seconds.
        
        Returns:
            Dictionary matching ThingsBoard telemetry schema:
            {
                "machine_status": str,
                "mode": str,
                "emergency": bool,
                "counter_1": int,
                "counter_2": int,
                "counter_3": int,
                "products_total": int,
                "jam_alarm": bool,
                "uptime_sec": int
            }
        """
        counters = self._tracker.get_counters() if self._tracker else {
            "counter_1": 0, "counter_2": 0, "counter_3": 0, "products_total": 0
        }
        
        payload = {
            "machine_status": self._determine_machine_status(),
            "mode": self._machine_mode,
            "emergency": self._alarm_engine.is_emergency if self._alarm_engine else False,
            "counter_1": counters["counter_1"],
            "counter_2": counters["counter_2"],
            "counter_3": counters["counter_3"],
            "products_total": counters["products_total"],
            "jam_alarm": self._alarm_engine.jam_alarm_active if self._alarm_engine else False,
            "uptime_sec": self._tracker.get_uptime_seconds() if self._tracker else 0,
        }
        
        logger.debug(f"HTTP telemetry payload built: {payload}")
        return payload

    def build_mqtt_sorting_event(self, product_id: int, sorter_index: int) -> Dict[str, Any]:
        """
        Build MQTT event payload when a product has been successfully sorted.
        
        Args:
            product_id: The classified product ID (1-6).
            sorter_index: The sorter that handled the product (1-3).
        
        Returns:
            Event payload dict.
        """
        payload = {
            "event_type": "product_sorted",
            "current_product_id": product_id,
            "active_sorter": sorter_index,
            "vision_detected": True,
            "timestamp": time.time(),
        }
        logger.debug(f"MQTT sorting event built: {payload}")
        return payload

    def build_mqtt_alarm_event(self, alarm_type: str, active: bool) -> Dict[str, Any]:
        """
        Build MQTT event payload for alarm state changes.
        
        Args:
            alarm_type: The alarm type name (e.g., 'CONVEYOR_JAM', 'EMERGENCY_STOP').
            active: Whether the alarm is now active or cleared.
        
        Returns:
            Event payload dict.
        """
        payload = {
            "event_type": "alarm_change",
            "alarm_type": alarm_type,
            "alarm_active": active,
            "jam_alarm": self._alarm_engine.jam_alarm_active if self._alarm_engine else False,
            "emergency": self._alarm_engine.is_emergency if self._alarm_engine else False,
            "machine_status": self._determine_machine_status(),
            "timestamp": time.time(),
        }
        logger.debug(f"MQTT alarm event built: {payload}")
        return payload

    def build_full_status_payload(self) -> Dict[str, Any]:
        """
        Build a complete status payload combining all data sources.
        Used for RPC get_status responses.
        
        Returns:
            Comprehensive status dictionary.
        """
        counters = self._tracker.get_counters() if self._tracker else {
            "counter_1": 0, "counter_2": 0, "counter_3": 0, "products_total": 0
        }
        product_info = self._tracker.get_current_product_info() if self._tracker else {
            "current_product_id": 0, "active_sorter": 0
        }
        
        payload = {
            "machine_status": self._determine_machine_status(),
            "mode": self._machine_mode,
            "emergency": self._alarm_engine.is_emergency if self._alarm_engine else False,
            "jam_alarm": self._alarm_engine.jam_alarm_active if self._alarm_engine else False,
            "current_product_id": product_info["current_product_id"],
            "active_sorter": product_info["active_sorter"],
            "counter_1": counters["counter_1"],
            "counter_2": counters["counter_2"],
            "counter_3": counters["counter_3"],
            "products_total": counters["products_total"],
            "uptime_sec": self._tracker.get_uptime_seconds() if self._tracker else 0,
            "vision_detected": product_info["current_product_id"] > 0,
            "fsm_state": self._fsm.current_state.name if self._fsm else "UNKNOWN",
        }
        
        logger.debug(f"Full status payload built: {payload}")
        return payload
