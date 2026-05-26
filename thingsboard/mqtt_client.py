"""
ThingsBoard MQTT Client for real-time event publishing and RPC handling.
Uses paho-mqtt to maintain a persistent connection to ThingsBoard MQTT broker.
"""
import json
import logging
import time
import threading
from typing import Optional, Callable, Dict, Any

import paho.mqtt.client as mqtt

from config.settings import (
    TB_MQTT_HOST, TB_MQTT_PORT, TB_MQTT_ACCESS_TOKEN,
    TB_MQTT_QOS, TB_MQTT_KEEPALIVE,
    MQTT_TOPIC_TELEMETRY, MQTT_TOPIC_RPC_REQUEST, MQTT_TOPIC_RPC_RESPONSE_PREFIX,
)

logger = logging.getLogger(__name__)


class ThingsBoardMQTTClient:
    """
    MQTT client for real-time communication with ThingsBoard.
    
    Responsibilities:
    - Publish real-time events (sorting, alarms) to telemetry topic.
    - Subscribe to RPC requests and dispatch to handler.
    - Auto-reconnect on connection loss.
    """

    def __init__(self, host: Optional[str] = None, port: Optional[int] = None,
                 access_token: Optional[str] = None):
        self._host = host or TB_MQTT_HOST
        self._port = port or TB_MQTT_PORT
        self._access_token = access_token or TB_MQTT_ACCESS_TOKEN

        # Create MQTT client
        self._client = mqtt.Client(
            client_id="conveyor_controller",
            protocol=mqtt.MQTTv311,
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        )
        self._client.username_pw_set(self._access_token)

        # Callbacks
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

        # RPC handler callback
        self._rpc_handler: Optional[Callable] = None

        # State
        self._connected = False
        self._reconnect_delay = 1
        self._max_reconnect_delay = 30
        self._total_published = 0
        self._total_rpc_received = 0

        logger.info(f"ThingsBoard MQTT client created: {self._host}:{self._port}")

    def set_rpc_handler(self, handler: Callable):
        """
        Set the RPC request handler.
        
        Args:
            handler: Callable with signature (request_id: str, method: str, params: dict) -> dict
        """
        self._rpc_handler = handler
        logger.info("RPC handler set")

    def connect(self) -> bool:
        """
        Connect to ThingsBoard MQTT broker.
        
        Returns:
            True if connection initiated successfully.
        """
        try:
            logger.info(f"Connecting to MQTT broker: {self._host}:{self._port}")
            self._client.connect(
                self._host,
                self._port,
                keepalive=TB_MQTT_KEEPALIVE,
            )
            # Start the network loop in a background thread
            self._client.loop_start()
            
            # Wait for connection with timeout
            wait_start = time.time()
            while not self._connected and (time.time() - wait_start) < 10:
                time.sleep(0.1)
            
            if self._connected:
                logger.info("MQTT connected successfully")
                return True
            else:
                logger.warning("MQTT connection timeout (10s)")
                return False

        except Exception as exc:
            logger.error(f"MQTT connection failed: {exc}")
            return False

    def disconnect(self):
        """Disconnect from the MQTT broker."""
        try:
            self._client.loop_stop()
            self._client.disconnect()
            self._connected = False
            logger.info("MQTT client disconnected")
        except Exception as exc:
            logger.error(f"MQTT disconnect error: {exc}")

    def is_connected(self) -> bool:
        """Check if currently connected to the MQTT broker."""
        return self._connected

    def publish_event(self, payload: Dict[str, Any]) -> bool:
        """
        Publish a real-time event to ThingsBoard telemetry topic.
        
        Args:
            payload: Event data dictionary.
            
        Returns:
            True if published successfully.
        """
        if not self._connected:
            logger.warning("MQTT not connected, cannot publish event")
            return False

        try:
            message = json.dumps(payload)
            result = self._client.publish(
                MQTT_TOPIC_TELEMETRY,
                message,
                qos=TB_MQTT_QOS,
            )
            
            if result.rc == mqtt.MQTT_ERR_SUCCESS:
                self._total_published += 1
                logger.debug(f"MQTT event published: {payload.get('event_type', 'unknown')}")
                return True
            else:
                logger.warning(f"MQTT publish failed with rc={result.rc}")
                return False

        except Exception as exc:
            logger.error(f"MQTT publish error: {exc}")
            return False

    def publish_telemetry(self, payload: Dict[str, Any]) -> bool:
        """Alias for publish_event — publishes to the telemetry topic."""
        return self.publish_event(payload)

    # ──────────────────────────────────────────────
    # MQTT Callbacks
    # ──────────────────────────────────────────────

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        """Called when the client connects to the broker."""
        if reason_code == 0:
            self._connected = True
            self._reconnect_delay = 1
            logger.info("MQTT connected to ThingsBoard")
            
            # Subscribe to RPC requests
            client.subscribe(MQTT_TOPIC_RPC_REQUEST, qos=TB_MQTT_QOS)
            logger.info(f"Subscribed to RPC topic: {MQTT_TOPIC_RPC_REQUEST}")
        else:
            self._connected = False
            logger.error(f"MQTT connection refused: reason_code={reason_code}")

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        """Called when the client disconnects from the broker."""
        self._connected = False
        if reason_code != 0:
            logger.warning(f"MQTT unexpected disconnect: reason_code={reason_code}")
            logger.info(f"Will auto-reconnect in {self._reconnect_delay}s")
        else:
            logger.info("MQTT disconnected cleanly")

    def _on_message(self, client, userdata, message):
        """Called when a message is received from a subscribed topic."""
        try:
            topic = message.topic
            payload_str = message.payload.decode("utf-8")
            logger.info(f"MQTT message received: topic={topic}")

            # Check if this is an RPC request
            if topic.startswith("v1/devices/me/rpc/request/"):
                request_id = topic.split("/")[-1]
                payload = json.loads(payload_str)
                method = payload.get("method", "")
                params = payload.get("params", {})

                logger.info(f"RPC request: id={request_id}, method={method}, params={params}")
                self._total_rpc_received += 1

                # Dispatch to RPC handler
                if self._rpc_handler:
                    response = self._rpc_handler(request_id, method, params)
                    self._send_rpc_response(request_id, response)
                else:
                    logger.warning("No RPC handler registered, ignoring request")

        except json.JSONDecodeError as exc:
            logger.error(f"Failed to parse MQTT message JSON: {exc}")
        except Exception as exc:
            logger.error(f"Error processing MQTT message: {exc}", exc_info=True)

    def _send_rpc_response(self, request_id: str, response: dict):
        """
        Send an RPC response back to ThingsBoard.
        
        Args:
            request_id: The RPC request ID from the topic.
            response: Response dictionary.
        """
        topic = f"{MQTT_TOPIC_RPC_RESPONSE_PREFIX}{request_id}"
        try:
            message = json.dumps(response)
            self._client.publish(topic, message, qos=TB_MQTT_QOS)
            logger.info(f"RPC response sent: id={request_id}, response={response}")
        except Exception as exc:
            logger.error(f"Failed to send RPC response: {exc}")

    def get_stats(self) -> Dict[str, Any]:
        """Get MQTT client statistics."""
        return {
            "connected": self._connected,
            "total_published": self._total_published,
            "total_rpc_received": self._total_rpc_received,
        }
