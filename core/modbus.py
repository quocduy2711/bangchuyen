"""
Modbus TCP communication wrapper for Factory I/O conveyor belt system.
Provides a clean interface to read sensors and control actuators via Modbus TCP.
Uses pymodbus library for all Modbus operations.
"""
import logging
from typing import Dict, Optional

from pymodbus.client import ModbusTcpClient
from pymodbus.exceptions import ModbusException, ConnectionException

from config.settings import (
    InputAddress,
    InputRegisterAddress,
    CoilAddress,
    HoldingRegisterAddress,
)

logger = logging.getLogger(__name__)


class ModbusInterface:
    """
    High-level Modbus TCP interface for Factory I/O conveyor belt system.

    Wraps pymodbus ModbusTcpClient to provide convenient methods for
    reading sensors, writing actuators, and performing bulk I/O operations.
    All methods include error handling with logging and safe default returns.
    """

    def __init__(self, host: str, port: int, slave_id: int) -> None:
        """
        Initialize ModbusInterface with connection parameters.

        Args:
            host: IP address or hostname of the Modbus TCP server (Factory I/O).
            port: TCP port number for Modbus communication (default 502).
            slave_id: Modbus slave/unit ID for addressing the target device.
        """
        self._host = host
        self._port = port
        self._slave_id = slave_id
        self._client: Optional[ModbusTcpClient] = None

        logger.info(
            "ModbusInterface initialized: host=%s, port=%d, slave_id=%d",
            self._host, self._port, self._slave_id,
        )

    # ──────────────────────────────────────────
    # Connection Management
    # ──────────────────────────────────────────

    def connect(self) -> bool:
        """
        Establish a Modbus TCP connection to Factory I/O.

        Creates a new ModbusTcpClient instance and attempts to connect.
        Logs the connection result for diagnostics.

        Returns:
            True if the connection was established successfully, False otherwise.
        """
        try:
            self._client = ModbusTcpClient(
                host=self._host,
                port=self._port,
            )
            connection_result = self._client.connect()

            if connection_result:
                logger.info(
                    "Modbus connection established to %s:%d",
                    self._host, self._port,
                )
            else:
                logger.error(
                    "Modbus connection FAILED to %s:%d",
                    self._host, self._port,
                )

            return connection_result

        except ConnectionException as connection_error:
            logger.error(
                "Modbus ConnectionException during connect: %s",
                connection_error,
            )
            return False
        except Exception as unexpected_error:
            logger.error(
                "Unexpected error during Modbus connect: %s",
                unexpected_error,
            )
            return False

    def disconnect(self) -> None:
        """
        Close the Modbus TCP connection gracefully.

        Safely closes the underlying client socket if connected.
        Logs the disconnection event.
        """
        if self._client is not None:
            try:
                self._client.close()
                logger.info("Modbus connection closed.")
            except Exception as close_error:
                logger.error(
                    "Error while closing Modbus connection: %s",
                    close_error,
                )
        else:
            logger.warning("Disconnect called but no client exists.")

    def is_connected(self) -> bool:
        """
        Check if the Modbus TCP client is currently connected.

        Returns:
            True if the client exists and reports an active connection.
        """
        if self._client is not None:
            return self._client.connected
        return False

    # ──────────────────────────────────────────
    # Read Operations
    # ──────────────────────────────────────────

    def read_discrete_input(self, address: int) -> bool:
        """
        Read a single discrete input (read-only boolean sensor) from Factory I/O.

        Discrete inputs represent physical sensors like pushbuttons, proximity
        sensors, and limit switches.

        Args:
            address: Modbus discrete input address (0-based).

        Returns:
            The boolean value of the discrete input. Returns False on any error.
        """
        try:
            response = self._client.read_discrete_inputs(
                address, 1, slave=self._slave_id
            )

            if response.isError():
                logger.error(
                    "Error reading discrete input at address %d: %s",
                    address, response,
                )
                return False

            value = response.bits[0]
            logger.debug(
                "Read discrete input [%d] = %s", address, value
            )
            return value

        except ModbusException as modbus_error:
            logger.error(
                "ModbusException reading discrete input [%d]: %s",
                address, modbus_error,
            )
            return False
        except ConnectionException as connection_error:
            logger.error(
                "ConnectionException reading discrete input [%d]: %s",
                address, connection_error,
            )
            return False
        except Exception as unexpected_error:
            logger.error(
                "Unexpected error reading discrete input [%d]: %s",
                address, unexpected_error,
            )
            return False

    def read_input_register(self, address: int) -> int:
        """
        Read a single input register (read-only 16-bit integer) from Factory I/O.

        Input registers hold analog sensor values or encoded data such as
        vision sensor product IDs.

        Args:
            address: Modbus input register address (0-based).

        Returns:
            The integer value of the input register. Returns 0 on any error.
        """
        try:
            response = self._client.read_input_registers(
                address, 1, slave=self._slave_id
            )

            if response.isError():
                logger.error(
                    "Error reading input register at address %d: %s",
                    address, response,
                )
                return 0

            value = response.registers[0]
            logger.debug(
                "Read input register [%d] = %d", address, value
            )
            return value

        except ModbusException as modbus_error:
            logger.error(
                "ModbusException reading input register [%d]: %s",
                address, modbus_error,
            )
            return 0
        except ConnectionException as connection_error:
            logger.error(
                "ConnectionException reading input register [%d]: %s",
                address, connection_error,
            )
            return 0
        except Exception as unexpected_error:
            logger.error(
                "Unexpected error reading input register [%d]: %s",
                address, unexpected_error,
            )
            return 0

    def read_holding_register(self, address: int) -> int:
        """
        Read a single holding register (read/write 16-bit integer) from Factory I/O.

        Holding registers store persistent values like sorted product counters.

        Args:
            address: Modbus holding register address (0-based).

        Returns:
            The integer value of the holding register. Returns 0 on any error.
        """
        try:
            response = self._client.read_holding_registers(
                address, 1, slave=self._slave_id
            )

            if response.isError():
                logger.error(
                    "Error reading holding register at address %d: %s",
                    address, response,
                )
                return 0

            value = response.registers[0]
            logger.debug(
                "Read holding register [%d] = %d", address, value
            )
            return value

        except ModbusException as modbus_error:
            logger.error(
                "ModbusException reading holding register [%d]: %s",
                address, modbus_error,
            )
            return 0
        except ConnectionException as connection_error:
            logger.error(
                "ConnectionException reading holding register [%d]: %s",
                address, connection_error,
            )
            return 0
        except Exception as unexpected_error:
            logger.error(
                "Unexpected error reading holding register [%d]: %s",
                address, unexpected_error,
            )
            return 0

    # ──────────────────────────────────────────
    # Write Operations
    # ──────────────────────────────────────────

    def write_coil(self, address: int, value: bool) -> bool:
        """
        Write a single coil (boolean output/actuator) in Factory I/O.

        Coils control physical actuators like conveyor motors, sorter belts,
        emitters, and indicator lights.

        Args:
            address: Modbus coil address (0-based).
            value: Boolean value to write (True = ON, False = OFF).

        Returns:
            True if the write operation succeeded, False otherwise.
        """
        try:
            response = self._client.write_coil(
                address, value, slave=self._slave_id
            )

            if response.isError():
                logger.error(
                    "Error writing coil at address %d: %s",
                    address, response,
                )
                return False

            logger.debug(
                "Wrote coil [%d] = %s", address, value
            )
            return True

        except ModbusException as modbus_error:
            logger.error(
                "ModbusException writing coil [%d]: %s",
                address, modbus_error,
            )
            return False
        except ConnectionException as connection_error:
            logger.error(
                "ConnectionException writing coil [%d]: %s",
                address, connection_error,
            )
            return False
        except Exception as unexpected_error:
            logger.error(
                "Unexpected error writing coil [%d]: %s",
                address, unexpected_error,
            )
            return False

    def write_holding_register(self, address: int, value: int) -> bool:
        """
        Write a single holding register (16-bit integer) in Factory I/O.

        Holding registers store persistent values such as sorted product counters.

        Args:
            address: Modbus holding register address (0-based).
            value: Integer value to write (0-65535 for unsigned 16-bit).

        Returns:
            True if the write operation succeeded, False otherwise.
        """
        try:
            response = self._client.write_register(
                address, value, slave=self._slave_id
            )

            if response.isError():
                logger.error(
                    "Error writing holding register at address %d: %s",
                    address, response,
                )
                return False

            logger.debug(
                "Wrote holding register [%d] = %d", address, value
            )
            return True

        except ModbusException as modbus_error:
            logger.error(
                "ModbusException writing holding register [%d]: %s",
                address, modbus_error,
            )
            return False
        except ConnectionException as connection_error:
            logger.error(
                "ConnectionException writing holding register [%d]: %s",
                address, connection_error,
            )
            return False
        except Exception as unexpected_error:
            logger.error(
                "Unexpected error writing holding register [%d]: %s",
                address, unexpected_error,
            )
            return False

    # ──────────────────────────────────────────
    # Bulk Read Operations
    # ──────────────────────────────────────────

    def read_all_sensors(self) -> Dict[str, object]:
        """
        Read ALL discrete inputs (addresses 0-5) and the vision sensor
        input register (address 0) in a single call batch.

        This method provides a snapshot of all Factory I/O sensor states
        for the main control loop to process.

        Returns:
            Dictionary containing all sensor values:
            {
                "at_exit": bool,
                "start_button": bool,
                "stop_button": bool,
                "emergency_stop": bool,
                "auto_mode": bool,
                "manual_mode": bool,
                "vision_sensor_id": int
            }
            Returns safe default values (False/0) on any communication error.
        """
        # Default safe values in case of read failure
        sensor_data = {
            "at_exit": False,
            "start_button": False,
            "stop_button": False,
            "emergency_stop": False,
            "auto_mode": False,
            "manual_mode": False,
            "vision_sensor_id": 0,
        }

        try:
            # Bulk read all 6 discrete inputs (addresses 0-5) in one request
            discrete_response = self._client.read_discrete_inputs(
                InputAddress.AT_EXIT, 6, slave=self._slave_id
            )

            if not discrete_response.isError():
                sensor_data["at_exit"] = discrete_response.bits[InputAddress.AT_EXIT]
                sensor_data["start_button"] = discrete_response.bits[InputAddress.START_BUTTON]
                sensor_data["stop_button"] = discrete_response.bits[InputAddress.STOP_BUTTON]
                sensor_data["emergency_stop"] = discrete_response.bits[InputAddress.EMERGENCY_STOP]
                sensor_data["auto_mode"] = discrete_response.bits[InputAddress.AUTO_MODE]
                sensor_data["manual_mode"] = discrete_response.bits[InputAddress.MANUAL_MODE]
            else:
                logger.error(
                    "Error bulk-reading discrete inputs: %s",
                    discrete_response,
                )

            # Read the vision sensor input register
            vision_response = self._client.read_input_registers(
                InputRegisterAddress.VISION_SENSOR, 1, slave=self._slave_id
            )

            if not vision_response.isError():
                sensor_data["vision_sensor_id"] = vision_response.registers[0]
            else:
                logger.error(
                    "Error reading vision sensor register: %s",
                    vision_response,
                )

        except ModbusException as modbus_error:
            logger.error(
                "ModbusException in read_all_sensors: %s", modbus_error
            )
        except ConnectionException as connection_error:
            logger.error(
                "ConnectionException in read_all_sensors: %s", connection_error
            )
        except Exception as unexpected_error:
            logger.error(
                "Unexpected error in read_all_sensors: %s", unexpected_error
            )

        return sensor_data

    def read_all_remover_states(self) -> Dict[str, bool]:
        """
        Read the state of all three remover coils (addresses 10, 11, 12).

        Remover sensors detect when a product has been successfully dropped
        into its designated sorting bin.

        Returns:
            Dictionary with remover states:
            {
                "remover_1": bool,
                "remover_2": bool,
                "remover_3": bool
            }
            Returns False for all removers on any communication error.
        """
        remover_data = {
            "remover_1": False,
            "remover_2": False,
            "remover_3": False,
        }

        try:
            # Read 3 coils starting from REMOVER_1 address (10)
            response = self._client.read_coils(
                CoilAddress.REMOVER_1, 3, slave=self._slave_id
            )

            if not response.isError():
                remover_data["remover_1"] = response.bits[0]
                remover_data["remover_2"] = response.bits[1]
                remover_data["remover_3"] = response.bits[2]
            else:
                logger.error(
                    "Error reading remover coils: %s", response
                )

        except ModbusException as modbus_error:
            logger.error(
                "ModbusException in read_all_remover_states: %s",
                modbus_error,
            )
        except ConnectionException as connection_error:
            logger.error(
                "ConnectionException in read_all_remover_states: %s",
                connection_error,
            )
        except Exception as unexpected_error:
            logger.error(
                "Unexpected error in read_all_remover_states: %s",
                unexpected_error,
            )

        return remover_data

    # ──────────────────────────────────────────
    # Safety Operations
    # ──────────────────────────────────────────

    def shutdown_all_actuators(self) -> None:
        """
        Emergency shutdown: write False (OFF) to all coils (addresses 0-15).

        This method is called during emergency stop or system shutdown to ensure
        all actuators (conveyors, sorters, emitters, lights) are turned off.
        Errors are logged but do not raise exceptions to ensure best-effort shutdown.
        """
        logger.warning("SHUTDOWN: Turning OFF all actuators (coils 0-15).")

        for coil_address in range(16):
            try:
                response = self._client.write_coil(
                    coil_address, False, slave=self._slave_id
                )

                if response.isError():
                    logger.error(
                        "Failed to turn OFF coil [%d] during shutdown: %s",
                        coil_address, response,
                    )

            except ModbusException as modbus_error:
                logger.error(
                    "ModbusException shutting down coil [%d]: %s",
                    coil_address, modbus_error,
                )
            except ConnectionException as connection_error:
                logger.error(
                    "ConnectionException shutting down coil [%d]: %s",
                    coil_address, connection_error,
                )
            except Exception as unexpected_error:
                logger.error(
                    "Unexpected error shutting down coil [%d]: %s",
                    coil_address, unexpected_error,
                )

        logger.info("Shutdown of all actuators complete.")
