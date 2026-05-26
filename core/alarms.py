"""
Alarm Engine for the Conveyor Belt Sorting System.
Detects and manages jam conditions, emergency stops, and other faults.
"""
import time
import logging
from enum import Enum, auto
from typing import Optional, Callable, List, Dict

from config.settings import JAM_TIMEOUT

logger = logging.getLogger(__name__)


class AlarmType(Enum):
    """Types of alarms the system can generate."""
    CONVEYOR_JAM = auto()
    EMERGENCY_STOP = auto()
    MODBUS_DISCONNECT = auto()
    THINGSBOARD_DISCONNECT = auto()


class AlarmSeverity(Enum):
    """Severity levels for alarms."""
    WARNING = "warning"
    CRITICAL = "critical"


class Alarm:
    """Represents a single alarm instance."""
    def __init__(self, alarm_type: AlarmType, severity: AlarmSeverity, message: str):
        self.alarm_type = alarm_type
        self.severity = severity
        self.message = message
        self.triggered_at = time.time()
        self.acknowledged = False
        self.cleared = False
        self.cleared_at: Optional[float] = None

    def acknowledge(self):
        self.acknowledged = True

    def clear(self):
        self.cleared = True
        self.cleared_at = time.time()

    def to_dict(self) -> dict:
        return {
            "type": self.alarm_type.name,
            "severity": self.severity.value,
            "message": self.message,
            "triggered_at": self.triggered_at,
            "acknowledged": self.acknowledged,
            "cleared": self.cleared,
        }


class AlarmEngine:
    def __init__(self):
        self._active_alarms: Dict[AlarmType, Alarm] = {}
        self._alarm_history: List[Alarm] = []
        self._on_alarm_triggered_callback: Optional[Callable] = None
        self._on_alarm_cleared_callback: Optional[Callable] = None
        
        # Jam detection state
        self._vision_detect_timestamp: Optional[float] = None
        self._jam_watchdog_active = False
        
        # Emergency state
        self._emergency_active = False

    def set_on_alarm_triggered(self, callback: Callable):
        """Register callback for when an alarm is triggered. Signature: callback(alarm: Alarm)"""
        self._on_alarm_triggered_callback = callback

    def set_on_alarm_cleared(self, callback: Callable):
        """Register callback for when an alarm is cleared. Signature: callback(alarm: Alarm)"""
        self._on_alarm_cleared_callback = callback

    def start_jam_watchdog(self):
        """Start the jam detection watchdog timer. Called when vision sensor detects a product."""
        self._vision_detect_timestamp = time.time()
        self._jam_watchdog_active = True
        logger.debug("Jam watchdog started")

    def reset_jam_watchdog(self):
        """Reset the jam watchdog. Called when a remover successfully detects a product."""
        self._vision_detect_timestamp = None
        self._jam_watchdog_active = False
        logger.debug("Jam watchdog reset")

    def check_jam_timeout(self) -> bool:
        """Check if the jam watchdog has timed out. Returns True if jam detected.
        Should be called every scan cycle."""
        if not self._jam_watchdog_active or self._vision_detect_timestamp is None:
            return False
        
        elapsed = time.time() - self._vision_detect_timestamp
        if elapsed >= JAM_TIMEOUT:
            logger.warning(f"JAM DETECTED! No remover response in {elapsed:.1f}s (timeout={JAM_TIMEOUT}s)")
            self._trigger_alarm(
                AlarmType.CONVEYOR_JAM,
                AlarmSeverity.CRITICAL,
                f"Conveyor jam detected: no product removal within {JAM_TIMEOUT}s of vision detection"
            )
            self._jam_watchdog_active = False
            return True
        return False

    def set_emergency(self, active: bool):
        """Set or clear emergency stop state."""
        if active and not self._emergency_active:
            self._emergency_active = True
            self._trigger_alarm(
                AlarmType.EMERGENCY_STOP,
                AlarmSeverity.CRITICAL,
                "Emergency stop activated"
            )
        elif not active and self._emergency_active:
            self._emergency_active = False
            self.clear_alarm(AlarmType.EMERGENCY_STOP)

    @property
    def is_emergency(self) -> bool:
        return self._emergency_active

    @property
    def is_jam(self) -> bool:
        return AlarmType.CONVEYOR_JAM in self._active_alarms

    def _trigger_alarm(self, alarm_type: AlarmType, severity: AlarmSeverity, message: str):
        """Create and register a new alarm."""
        if alarm_type in self._active_alarms:
            logger.debug(f"Alarm {alarm_type.name} already active, skipping")
            return
        
        alarm = Alarm(alarm_type, severity, message)
        self._active_alarms[alarm_type] = alarm
        self._alarm_history.append(alarm)
        
        # Trim history
        if len(self._alarm_history) > 200:
            self._alarm_history = self._alarm_history[-200:]
        
        logger.warning(f"ALARM TRIGGERED: [{severity.value.upper()}] {alarm_type.name} - {message}")
        
        if self._on_alarm_triggered_callback:
            try:
                self._on_alarm_triggered_callback(alarm)
            except Exception as exc:
                logger.error(f"Alarm triggered callback error: {exc}")

    def clear_alarm(self, alarm_type: AlarmType):
        """Clear a specific alarm."""
        if alarm_type in self._active_alarms:
            alarm = self._active_alarms.pop(alarm_type)
            alarm.clear()
            logger.info(f"ALARM CLEARED: {alarm_type.name}")
            if self._on_alarm_cleared_callback:
                try:
                    self._on_alarm_cleared_callback(alarm)
                except Exception as exc:
                    logger.error(f"Alarm cleared callback error: {exc}")

    def clear_all_alarms(self):
        """Clear all active alarms."""
        for alarm_type in list(self._active_alarms.keys()):
            self.clear_alarm(alarm_type)

    def get_active_alarms(self) -> List[Dict]:
        """Get list of all active alarm dictionaries."""
        return [alarm.to_dict() for alarm in self._active_alarms.values()]

    def has_active_alarms(self) -> bool:
        return len(self._active_alarms) > 0

    def get_alarm_history(self, count: int = 20) -> List[Dict]:
        """Get last N alarm history entries."""
        return [alarm.to_dict() for alarm in self._alarm_history[-count:]]

    @property
    def jam_alarm_active(self) -> bool:
        return AlarmType.CONVEYOR_JAM in self._active_alarms

    @property
    def emergency_alarm_active(self) -> bool:
        return AlarmType.EMERGENCY_STOP in self._active_alarms
