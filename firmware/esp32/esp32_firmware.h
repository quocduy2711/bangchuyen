/*
 * esp32_firmware.h
 * 
 * Header file for the ESP32 supplementary controller.
 * The ESP32 acts as a lightweight edge device that:
 *   - Publishes secondary telemetry to ThingsBoard (WiFi RSSI, uptime, free heap).
 *   - Receives RPC commands from ThingsBoard and relays status via LED indicators.
 *   - Does NOT perform product classification logic (handled by Python runtime).
 * 
 * Hardware: ESP32 DevKit V1
 * Protocol: MQTT (ThingsBoard)
 */

#ifndef ESP32_FIRMWARE_H
#define ESP32_FIRMWARE_H

#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>

// ──────────────────────────────────────────────
// WiFi Configuration
// ──────────────────────────────────────────────
const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// ──────────────────────────────────────────────
// ThingsBoard MQTT Configuration
// ──────────────────────────────────────────────
const char* TB_MQTT_SERVER       = "tb-dev.imespro.ai";
const int   TB_MQTT_PORT         = 1883;
const char* TB_DEVICE_TOKEN      = "YOUR_ESP32_DEVICE_TOKEN";

// MQTT Topics (ThingsBoard standard)
const char* TOPIC_TELEMETRY      = "v1/devices/me/telemetry";
const char* TOPIC_ATTRIBUTES     = "v1/devices/me/attributes";
const char* TOPIC_RPC_REQUEST    = "v1/devices/me/rpc/request/+";
const char* TOPIC_RPC_RESPONSE   = "v1/devices/me/rpc/response/";

// ──────────────────────────────────────────────
// Hardware Pin Definitions
// ──────────────────────────────────────────────
const int PIN_STATUS_LED         = 2;    // Built-in LED (GPIO2)
const int PIN_ALARM_LED          = 4;    // External alarm indicator LED
const int PIN_RUNNING_LED        = 5;    // Running status LED

// ──────────────────────────────────────────────
// Timing Constants
// ──────────────────────────────────────────────
const unsigned long TELEMETRY_PUBLISH_INTERVAL_MS = 10000;  // 10 seconds
const unsigned long WIFI_RECONNECT_INTERVAL_MS    = 5000;   // 5 seconds
const unsigned long MQTT_RECONNECT_INTERVAL_MS    = 5000;   // 5 seconds
const unsigned long HEARTBEAT_BLINK_INTERVAL_MS   = 1000;   // 1 second

// ──────────────────────────────────────────────
// RPC Method Names
// ──────────────────────────────────────────────
const char* RPC_SET_MODE       = "set_mode";
const char* RPC_START_MACHINE  = "start_machine";
const char* RPC_STOP_MACHINE   = "stop_machine";
const char* RPC_RESET_ALARM    = "reset_alarm";
const char* RPC_GET_STATUS     = "get_status";

// ──────────────────────────────────────────────
// Device State Structure
// ──────────────────────────────────────────────
struct DeviceState {
    bool machine_running;
    bool alarm_active;
    bool emergency_active;
    String current_mode;       // "auto" or "manual"
    unsigned long uptime_ms;
    int wifi_rssi;
    unsigned long free_heap;
    unsigned long last_rpc_timestamp;
};

// ──────────────────────────────────────────────
// Function Declarations
// ──────────────────────────────────────────────

// WiFi functions
void setup_wifi();
void check_wifi_connection();

// MQTT functions
void setup_mqtt();
void mqtt_reconnect();
void mqtt_callback(char* topic, byte* payload, unsigned int length);

// RPC handling
void handle_rpc_request(const String& request_id, const String& method, const JsonDocument& params);
void send_rpc_response(const String& request_id, const JsonDocument& response);

// Telemetry
void publish_telemetry();

// Hardware
void setup_pins();
void update_status_leds();
void heartbeat_blink();

// Utility
String get_uptime_string();

#endif // ESP32_FIRMWARE_H
