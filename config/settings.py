"""
Central configuration for the Conveyor Belt Sorting System.
All system-wide constants, connection parameters, and I/O mappings.
"""
import os

# ──────────────────────────────────────────────
# Modbus TCP Connection (Factory I/O)
# ──────────────────────────────────────────────
MODBUS_HOST = os.getenv("MODBUS_HOST", "192.168.2.49")
MODBUS_PORT = int(os.getenv("MODBUS_PORT", "502"))
MODBUS_SLAVE_ID = 1
MODBUS_TIMEOUT = 3  # seconds
MODBUS_RETRIES = 3
MODBUS_POLL_INTERVAL = 0.1  # seconds between each scan cycle

# ──────────────────────────────────────────────
# ThingsBoard HTTP API
# ──────────────────────────────────────────────
TB_HTTP_BASE_URL = os.getenv("TB_HTTP_URL", "http://tb-dev.imespro.ai:58090")
TB_ACCESS_TOKEN = os.getenv("TB_ACCESS_TOKEN", "YOUR_DEVICE_TOKEN_HERE")
TB_TELEMETRY_ENDPOINT = f"/api/v1/{TB_ACCESS_TOKEN}/telemetry"
TB_ATTRIBUTES_ENDPOINT = f"/api/v1/{TB_ACCESS_TOKEN}/attributes"
TB_HTTP_TIMEOUT = 5  # seconds
TB_HTTP_RETRIES = 3

# ──────────────────────────────────────────────
# ThingsBoard MQTT
# ──────────────────────────────────────────────
TB_MQTT_HOST = os.getenv("TB_MQTT_HOST", "tb-dev.imespro.ai")
TB_MQTT_PORT = int(os.getenv("TB_MQTT_PORT", "1883"))
TB_MQTT_ACCESS_TOKEN = os.getenv("TB_MQTT_TOKEN", TB_ACCESS_TOKEN)
TB_MQTT_QOS = 1
TB_MQTT_KEEPALIVE = 60

# MQTT Topics (ThingsBoard standard)
MQTT_TOPIC_TELEMETRY = "v1/devices/me/telemetry"
MQTT_TOPIC_ATTRIBUTES = "v1/devices/me/attributes"
MQTT_TOPIC_RPC_REQUEST = "v1/devices/me/rpc/request/+"
MQTT_TOPIC_RPC_RESPONSE_PREFIX = "v1/devices/me/rpc/response/"

# ──────────────────────────────────────────────
# Timing Constants
# ──────────────────────────────────────────────
EMITTER_PULSE_DURATION = 0.3  # seconds - emitter ON time to create one product
VISION_READ_DELAY = 2.0       # seconds - wait after stop blade before reading ID
JAM_TIMEOUT = 8.0             # seconds - max time from vision detect to remover detect
TELEMETRY_INTERVAL = 5.0      # seconds - HTTP telemetry push period
SORTER_RETURN_DELAY = 0.5     # seconds - delay before returning sorter to default position
EMERGENCY_DEBOUNCE = 0.5      # seconds - debounce for emergency stop input

# ──────────────────────────────────────────────
# Product Sorting Map
# Product ID -> Sorter Index (1-based)
# ──────────────────────────────────────────────
SORTING_MAP = {
    1: 1,  # Product ID 1 → Sorter 1
    2: 1,  # Product ID 2 → Sorter 1
    3: 2,  # Product ID 3 → Sorter 2
    4: 2,  # Product ID 4 → Sorter 2
    5: 3,  # Product ID 5 → Sorter 3
    6: 3,  # Product ID 6 → Sorter 3
}

# ──────────────────────────────────────────────
# Modbus I/O Address Map (Factory I/O)
# ──────────────────────────────────────────────

# Discrete Inputs (Read-only sensors)
class InputAddress:
    """Modbus discrete input addresses for Factory I/O sensors."""
    AT_EXIT = 0          # Product reached exit
    START_BUTTON = 1     # Start pushbutton
    STOP_BUTTON = 2      # Stop pushbutton
    EMERGENCY_STOP = 3   # Emergency stop button
    AUTO_MODE = 4        # Auto mode selector
    MANUAL_MODE = 5      # Manual mode selector

# Input Registers (Read-only, integer values)
class InputRegisterAddress:
    """Modbus input register addresses."""
    VISION_SENSOR = 0    # Vision sensor product ID (0 = no product)

# Coils (Read/Write actuators)
class CoilAddress:
    """Modbus coil addresses for Factory I/O actuators."""
    EMITTER = 0           # Product emitter
    ENTRY_CONVEYOR = 1    # Entry conveyor belt
    EXIT_CONVEYOR = 2     # Exit conveyor belt
    STOP_BLADE = 3        # Stop blade (mechanical stop)
    SORTER_1_BELT = 4     # Sorter 1 belt
    SORTER_1_TURN = 5     # Sorter 1 turn direction
    SORTER_2_BELT = 6     # Sorter 2 belt
    SORTER_2_TURN = 7     # Sorter 2 turn direction
    SORTER_3_BELT = 8     # Sorter 3 belt
    SORTER_3_TURN = 9     # Sorter 3 turn direction
    REMOVER_1 = 10        # Remover 1 (detects product drop to bin 1)
    REMOVER_2 = 11        # Remover 2 (detects product drop to bin 2)
    REMOVER_3 = 12        # Remover 3 (detects product drop to bin 3)
    START_LIGHT = 13      # Start indicator light
    STOP_LIGHT = 14       # Stop indicator light
    RESET_LIGHT = 15      # Reset indicator light

# Holding Registers (Read/Write counters)
class HoldingRegisterAddress:
    """Modbus holding register addresses for counters."""
    COUNTER_1 = 0  # Sorted count for sorter 1
    COUNTER_2 = 1  # Sorted count for sorter 2
    COUNTER_3 = 2  # Sorted count for sorter 3

# ──────────────────────────────────────────────
# Sorter Configuration Lookup
# Maps sorter index (1-3) to (belt_coil, turn_coil, remover_coil)
# ──────────────────────────────────────────────
SORTER_CONFIG = {
    1: {
        "belt_coil": CoilAddress.SORTER_1_BELT,
        "turn_coil": CoilAddress.SORTER_1_TURN,
        "remover_coil": CoilAddress.REMOVER_1,
        "counter_register": HoldingRegisterAddress.COUNTER_1,
    },
    2: {
        "belt_coil": CoilAddress.SORTER_2_BELT,
        "turn_coil": CoilAddress.SORTER_2_TURN,
        "remover_coil": CoilAddress.REMOVER_2,
        "counter_register": HoldingRegisterAddress.COUNTER_2,
    },
    3: {
        "belt_coil": CoilAddress.SORTER_3_BELT,
        "turn_coil": CoilAddress.SORTER_3_TURN,
        "remover_coil": CoilAddress.REMOVER_3,
        "counter_register": HoldingRegisterAddress.COUNTER_3,
    },
}

# ──────────────────────────────────────────────
# Logging
# ──────────────────────────────────────────────
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
LOG_FORMAT = "%(asctime)s [%(levelname)-8s] %(name)-25s: %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
