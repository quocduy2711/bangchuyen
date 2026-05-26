"""
Main Entry Point for the Conveyor Belt Sorting System.

Initializes all components and starts the main control loop.
Usage: python main.py
"""
import sys
import signal
import logging
import argparse
from typing import Optional

from config.settings import (
    LOG_LEVEL, LOG_FORMAT, LOG_DATE_FORMAT,
    MODBUS_HOST, MODBUS_PORT,
    TB_HTTP_BASE_URL, TB_MQTT_HOST, TB_MQTT_PORT,
)
from core.controller import ConveyorController
from thingsboard.http_client import ThingsBoardHTTPClient
from thingsboard.mqtt_client import ThingsBoardMQTTClient

logger = logging.getLogger(__name__)


def configure_logging(level: str = LOG_LEVEL):
    """
    Configure the root logger with the specified level and format.
    
    Args:
        level: Logging level string (DEBUG, INFO, WARNING, ERROR, CRITICAL).
    """
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format=LOG_FORMAT,
        datefmt=LOG_DATE_FORMAT,
        handlers=[
            logging.StreamHandler(sys.stdout),
        ],
    )
    # Reduce noise from third-party libraries
    logging.getLogger("pymodbus").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("paho").setLevel(logging.WARNING)


def parse_arguments() -> argparse.Namespace:
    """
    Parse command-line arguments for optional overrides.
    
    Returns:
        Parsed arguments namespace.
    """
    parser = argparse.ArgumentParser(
        description="Conveyor Belt Sorting System - Factory I/O + ThingsBoard",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py
  python main.py --log-level DEBUG
  python main.py --modbus-host 192.168.1.100 --no-mqtt
  python main.py --no-http --no-mqtt  (Modbus only, no cloud)
        """,
    )
    parser.add_argument(
        "--log-level",
        type=str,
        default=LOG_LEVEL,
        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
        help=f"Logging level (default: {LOG_LEVEL})",
    )
    parser.add_argument(
        "--modbus-host",
        type=str,
        default=None,
        help=f"Override Modbus host (default: {MODBUS_HOST})",
    )
    parser.add_argument(
        "--modbus-port",
        type=int,
        default=None,
        help=f"Override Modbus port (default: {MODBUS_PORT})",
    )
    parser.add_argument(
        "--no-http",
        action="store_true",
        help="Disable HTTP telemetry to ThingsBoard",
    )
    parser.add_argument(
        "--no-mqtt",
        action="store_true",
        help="Disable MQTT connection to ThingsBoard",
    )
    return parser.parse_args()


def main():
    """
    Main function: wire up components and run the control loop.
    """
    args = parse_arguments()
    configure_logging(args.log_level)

    logger.info("═" * 60)
    logger.info("  CONVEYOR BELT SORTING SYSTEM")
    logger.info("  Factory I/O + ThingsBoard Integration")
    logger.info("═" * 60)

    # ── Override settings if CLI args provided ──
    if args.modbus_host:
        import config.settings as cfg
        cfg.MODBUS_HOST = args.modbus_host
        logger.info(f"Modbus host overridden: {args.modbus_host}")
    if args.modbus_port:
        import config.settings as cfg
        cfg.MODBUS_PORT = args.modbus_port
        logger.info(f"Modbus port overridden: {args.modbus_port}")

    # ── Create Controller ──
    controller = ConveyorController()

    # ── Setup HTTP Client ──
    http_client: Optional[ThingsBoardHTTPClient] = None
    if not args.no_http:
        http_client = ThingsBoardHTTPClient()
        controller.set_http_client(http_client)
        logger.info(f"HTTP telemetry enabled → {TB_HTTP_BASE_URL}")
    else:
        logger.info("HTTP telemetry DISABLED")

    # ── Setup MQTT Client ──
    mqtt_client: Optional[ThingsBoardMQTTClient] = None
    if not args.no_mqtt:
        mqtt_client = ThingsBoardMQTTClient()
        rpc_handler = controller.get_rpc_handler()
        mqtt_client.set_rpc_handler(rpc_handler.process_request)
        controller.set_mqtt_client(mqtt_client)
        logger.info(f"MQTT events enabled → {TB_MQTT_HOST}:{TB_MQTT_PORT}")
    else:
        logger.info("MQTT events DISABLED")

    # ── Signal Handlers for Graceful Shutdown ──
    def signal_handler(signum, frame):
        sig_name = signal.Signals(signum).name
        logger.info(f"Received {sig_name}, initiating graceful shutdown...")
        controller.request_shutdown()

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # ── Initialize ──
    logger.info("Initializing system components...")

    # Connect Modbus
    if not controller.initialize():
        logger.critical("Failed to initialize Modbus connection. Exiting.")
        sys.exit(1)

    # Connect MQTT
    if mqtt_client:
        if mqtt_client.connect():
            logger.info("MQTT connection established")
        else:
            logger.warning("MQTT connection failed, continuing without MQTT")

    # Check HTTP connectivity
    if http_client:
        if http_client.check_connection():
            logger.info("HTTP connection to ThingsBoard verified")
        else:
            logger.warning("HTTP connection check failed, will retry during operation")

    # ── Run Main Loop ──
    logger.info("System initialization complete. Starting main control loop...")
    logger.info(f"  Modbus: {MODBUS_HOST}:{MODBUS_PORT}")
    logger.info(f"  HTTP:   {'Enabled' if http_client else 'Disabled'}")
    logger.info(f"  MQTT:   {'Enabled' if mqtt_client else 'Disabled'}")
    logger.info("Press Ctrl+C to stop.")
    logger.info("─" * 60)

    try:
        controller.run()
    finally:
        # ── Cleanup ──
        logger.info("Cleaning up...")
        if mqtt_client:
            mqtt_client.disconnect()
        if http_client:
            http_client.close()
        logger.info("System shutdown complete. Goodbye!")


if __name__ == "__main__":
    main()
