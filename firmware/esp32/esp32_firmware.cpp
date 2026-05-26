/*
 * esp32_firmware.cpp
 * 
 * Implementation of ESP32 supplementary controller functions.
 * Contains WiFi management, MQTT communication, RPC handling,
 * telemetry publishing, and LED status indication logic.
 */

#include "esp32_firmware.h"

// ──────────────────────────────────────────────
// Global Objects
// ──────────────────────────────────────────────
WiFiClient wifi_client;
PubSubClient mqtt_client(wifi_client);
DeviceState device_state;

// ──────────────────────────────────────────────
// Timing Trackers
// ──────────────────────────────────────────────
unsigned long last_telemetry_publish_ms = 0;
unsigned long last_wifi_check_ms        = 0;
unsigned long last_mqtt_reconnect_ms    = 0;
unsigned long last_heartbeat_ms         = 0;
bool heartbeat_led_state                = false;

// ══════════════════════════════════════════════
// WiFi Functions
// ══════════════════════════════════════════════

void setup_wifi() {
    Serial.println("[WiFi] Connecting to WiFi network...");
    Serial.print("[WiFi] SSID: ");
    Serial.println(WIFI_SSID);

    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    int retry_count = 0;
    const int max_retries = 40;  // 20 seconds total

    while (WiFi.status() != WL_CONNECTED && retry_count < max_retries) {
        delay(500);
        Serial.print(".");
        retry_count++;
    }

    if (WiFi.status() == WL_CONNECTED) {
        Serial.println();
        Serial.println("[WiFi] Connected successfully!");
        Serial.print("[WiFi] IP Address: ");
        Serial.println(WiFi.localIP());
        Serial.print("[WiFi] RSSI: ");
        Serial.print(WiFi.RSSI());
        Serial.println(" dBm");
    } else {
        Serial.println();
        Serial.println("[WiFi] ERROR: Connection failed after maximum retries");
    }
}

void check_wifi_connection() {
    unsigned long current_ms = millis();
    if (current_ms - last_wifi_check_ms < WIFI_RECONNECT_INTERVAL_MS) {
        return;
    }
    last_wifi_check_ms = current_ms;

    if (WiFi.status() != WL_CONNECTED) {
        Serial.println("[WiFi] Connection lost! Attempting reconnection...");
        WiFi.disconnect();
        WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

        int retry_count = 0;
        while (WiFi.status() != WL_CONNECTED && retry_count < 10) {
            delay(500);
            Serial.print(".");
            retry_count++;
        }

        if (WiFi.status() == WL_CONNECTED) {
            Serial.println();
            Serial.println("[WiFi] Reconnected successfully");
        } else {
            Serial.println();
            Serial.println("[WiFi] Reconnection failed, will retry later");
        }
    }
}

// ══════════════════════════════════════════════
// MQTT Functions
// ══════════════════════════════════════════════

void setup_mqtt() {
    mqtt_client.setServer(TB_MQTT_SERVER, TB_MQTT_PORT);
    mqtt_client.setCallback(mqtt_callback);
    mqtt_client.setBufferSize(512);  // Increase buffer for larger payloads
    Serial.println("[MQTT] Client configured");
}

void mqtt_reconnect() {
    unsigned long current_ms = millis();
    if (current_ms - last_mqtt_reconnect_ms < MQTT_RECONNECT_INTERVAL_MS) {
        return;
    }
    last_mqtt_reconnect_ms = current_ms;

    if (mqtt_client.connected()) {
        return;
    }

    Serial.println("[MQTT] Attempting connection to ThingsBoard...");
    Serial.print("[MQTT] Server: ");
    Serial.print(TB_MQTT_SERVER);
    Serial.print(":");
    Serial.println(TB_MQTT_PORT);

    // Connect using device token as username (ThingsBoard standard)
    if (mqtt_client.connect("ESP32_ConveyorDevice", TB_DEVICE_TOKEN, NULL)) {
        Serial.println("[MQTT] Connected to ThingsBoard!");

        // Subscribe to RPC requests
        bool sub_result = mqtt_client.subscribe(TOPIC_RPC_REQUEST);
        if (sub_result) {
            Serial.println("[MQTT] Subscribed to RPC request topic");
        } else {
            Serial.println("[MQTT] ERROR: Failed to subscribe to RPC topic");
        }

        // Publish initial attributes
        JsonDocument attributes_doc;
        attributes_doc["firmware_version"] = "1.0.0";
        attributes_doc["device_type"] = "ESP32_EdgeController";
        attributes_doc["sdk_version"] = "PubSubClient";

        char attributes_buffer[256];
        serializeJson(attributes_doc, attributes_buffer, sizeof(attributes_buffer));
        mqtt_client.publish(TOPIC_ATTRIBUTES, attributes_buffer);
        Serial.println("[MQTT] Initial attributes published");

    } else {
        Serial.print("[MQTT] Connection failed, rc=");
        Serial.println(mqtt_client.state());
    }
}

void mqtt_callback(char* topic, byte* payload, unsigned int length) {
    // Convert payload to string
    String payload_str;
    payload_str.reserve(length + 1);
    for (unsigned int i = 0; i < length; i++) {
        payload_str += (char)payload[i];
    }

    Serial.print("[MQTT] Message received on topic: ");
    Serial.println(topic);
    Serial.print("[MQTT] Payload: ");
    Serial.println(payload_str);

    // Parse the topic to extract RPC request ID
    String topic_str = String(topic);
    if (topic_str.startsWith("v1/devices/me/rpc/request/")) {
        String request_id = topic_str.substring(strlen("v1/devices/me/rpc/request/"));

        // Parse JSON payload
        JsonDocument request_doc;
        DeserializationError error = deserializeJson(request_doc, payload_str);

        if (error) {
            Serial.print("[MQTT] JSON parse error: ");
            Serial.println(error.c_str());
            return;
        }

        String method = request_doc["method"].as<String>();
        JsonDocument params_doc;
        if (request_doc.containsKey("params")) {
            params_doc.set(request_doc["params"]);
        }

        handle_rpc_request(request_id, method, params_doc);
    }
}

// ══════════════════════════════════════════════
// RPC Handling
// ══════════════════════════════════════════════

void handle_rpc_request(const String& request_id, const String& method, const JsonDocument& params) {
    Serial.print("[RPC] Processing request: method=");
    Serial.print(method);
    Serial.print(", id=");
    Serial.println(request_id);

    JsonDocument response_doc;

    if (method == RPC_SET_MODE) {
        // Set operating mode (auto/manual)
        String mode = "auto";
        if (params.containsKey("mode")) {
            mode = params["mode"].as<String>();
        }
        device_state.current_mode = mode;
        response_doc["success"] = true;
        response_doc["message"] = "Mode set to " + mode;
        Serial.print("[RPC] Mode set to: ");
        Serial.println(mode);

    } else if (method == RPC_START_MACHINE) {
        // Start machine
        device_state.machine_running = true;
        device_state.alarm_active = false;
        response_doc["success"] = true;
        response_doc["message"] = "Machine started";
        Serial.println("[RPC] Machine START command received");

    } else if (method == RPC_STOP_MACHINE) {
        // Stop machine
        device_state.machine_running = false;
        response_doc["success"] = true;
        response_doc["message"] = "Machine stopped";
        Serial.println("[RPC] Machine STOP command received");

    } else if (method == RPC_RESET_ALARM) {
        // Reset alarms
        device_state.alarm_active = false;
        device_state.emergency_active = false;
        response_doc["success"] = true;
        response_doc["message"] = "Alarms reset";
        Serial.println("[RPC] Alarm RESET command received");

    } else if (method == RPC_GET_STATUS) {
        // Return current device status
        response_doc["success"] = true;
        response_doc["machine_running"] = device_state.machine_running;
        response_doc["alarm_active"] = device_state.alarm_active;
        response_doc["emergency_active"] = device_state.emergency_active;
        response_doc["mode"] = device_state.current_mode;
        response_doc["uptime_ms"] = millis();
        response_doc["wifi_rssi"] = WiFi.RSSI();
        response_doc["free_heap"] = ESP.getFreeHeap();
        Serial.println("[RPC] Status requested");

    } else {
        // Unknown method
        response_doc["success"] = false;
        response_doc["error"] = "Unknown RPC method: " + method;
        Serial.print("[RPC] Unknown method: ");
        Serial.println(method);
    }

    device_state.last_rpc_timestamp = millis();
    send_rpc_response(request_id, response_doc);
}

void send_rpc_response(const String& request_id, const JsonDocument& response) {
    String response_topic = String(TOPIC_RPC_RESPONSE) + request_id;

    char response_buffer[512];
    serializeJson(response, response_buffer, sizeof(response_buffer));

    bool publish_result = mqtt_client.publish(response_topic.c_str(), response_buffer);

    if (publish_result) {
        Serial.print("[RPC] Response sent to: ");
        Serial.println(response_topic);
    } else {
        Serial.println("[RPC] ERROR: Failed to send response");
    }
}

// ══════════════════════════════════════════════
// Telemetry Publishing
// ══════════════════════════════════════════════

void publish_telemetry() {
    unsigned long current_ms = millis();
    if (current_ms - last_telemetry_publish_ms < TELEMETRY_PUBLISH_INTERVAL_MS) {
        return;
    }
    last_telemetry_publish_ms = current_ms;

    if (!mqtt_client.connected()) {
        Serial.println("[Telemetry] MQTT not connected, skipping publish");
        return;
    }

    // Update device state
    device_state.uptime_ms = current_ms;
    device_state.wifi_rssi = WiFi.RSSI();
    device_state.free_heap = ESP.getFreeHeap();

    // Build telemetry JSON
    JsonDocument telemetry_doc;
    telemetry_doc["esp32_uptime_sec"] = current_ms / 1000;
    telemetry_doc["wifi_rssi"]        = device_state.wifi_rssi;
    telemetry_doc["free_heap_bytes"]  = device_state.free_heap;
    telemetry_doc["machine_running"]  = device_state.machine_running;
    telemetry_doc["alarm_active"]     = device_state.alarm_active;
    telemetry_doc["emergency_active"] = device_state.emergency_active;
    telemetry_doc["mode"]             = device_state.current_mode;

    // Serialize and publish
    char telemetry_buffer[512];
    size_t json_length = serializeJson(telemetry_doc, telemetry_buffer, sizeof(telemetry_buffer));

    bool publish_result = mqtt_client.publish(TOPIC_TELEMETRY, telemetry_buffer);

    if (publish_result) {
        Serial.print("[Telemetry] Published (");
        Serial.print(json_length);
        Serial.println(" bytes)");
    } else {
        Serial.println("[Telemetry] ERROR: Publish failed");
    }
}

// ══════════════════════════════════════════════
// Hardware Functions
// ══════════════════════════════════════════════

void setup_pins() {
    pinMode(PIN_STATUS_LED, OUTPUT);
    pinMode(PIN_ALARM_LED, OUTPUT);
    pinMode(PIN_RUNNING_LED, OUTPUT);

    // Initial state: all LEDs off
    digitalWrite(PIN_STATUS_LED, LOW);
    digitalWrite(PIN_ALARM_LED, LOW);
    digitalWrite(PIN_RUNNING_LED, LOW);

    Serial.println("[Hardware] Pin configuration complete");
}

void update_status_leds() {
    // Running LED: ON when machine is running
    digitalWrite(PIN_RUNNING_LED, device_state.machine_running ? HIGH : LOW);

    // Alarm LED: ON when alarm or emergency is active
    if (device_state.alarm_active || device_state.emergency_active) {
        // Blink alarm LED rapidly
        static unsigned long last_alarm_blink_ms = 0;
        static bool alarm_led_state = false;
        unsigned long current_ms = millis();

        if (current_ms - last_alarm_blink_ms >= 250) {  // 4 Hz blink
            last_alarm_blink_ms = current_ms;
            alarm_led_state = !alarm_led_state;
            digitalWrite(PIN_ALARM_LED, alarm_led_state ? HIGH : LOW);
        }
    } else {
        digitalWrite(PIN_ALARM_LED, LOW);
    }
}

void heartbeat_blink() {
    unsigned long current_ms = millis();
    if (current_ms - last_heartbeat_ms >= HEARTBEAT_BLINK_INTERVAL_MS) {
        last_heartbeat_ms = current_ms;
        heartbeat_led_state = !heartbeat_led_state;
        digitalWrite(PIN_STATUS_LED, heartbeat_led_state ? HIGH : LOW);
    }
}

// ══════════════════════════════════════════════
// Utility Functions
// ══════════════════════════════════════════════

String get_uptime_string() {
    unsigned long total_seconds = millis() / 1000;
    unsigned long hours   = total_seconds / 3600;
    unsigned long minutes = (total_seconds % 3600) / 60;
    unsigned long seconds = total_seconds % 60;

    char buffer[32];
    snprintf(buffer, sizeof(buffer), "%02lu:%02lu:%02lu", hours, minutes, seconds);
    return String(buffer);
}
