# DIAMPS BLE — Hytton MAS Sensor (Docker Edition)

**Version 1.1 | February 2026**

Docker-packaged BLE service for the Hytton MAS sensor device, supporting both real BLE hardware on Raspberry Pi and a TCP-based simulation mode for integration testing without physical hardware.

---

## Quick Start (Simulation Mode — No Hardware Required)

### Option A: Docker Compose (recommended)

```bash
# Start the simulator
docker compose up -d

# Run the test suite
docker compose --profile test run test

# Connect manually
nc localhost 9001
```

### Option B: Docker Run

```bash
# Build
docker build -t hytton-mas-ble .

# Run
docker run -d -p 9001:9001 --name hytton-mas-ble hytton-mas-ble

# Test
python3 ble_test_client.py
```

### Option C: Without Docker (Python only)

```bash
python3 ble_simulator.py

# In another terminal:
python3 ble_test_client.py
```

---

## Real BLE Mode (Raspberry Pi)

For running with actual BLE hardware on a Raspberry Pi:

```bash
docker run --privileged --net=host \
  -v /var/run/dbus:/var/run/dbus \
  -e BLE_MODE=ble \
  hytton-mas-ble
```

Or use the original one-line install (no Docker):

```bash
curl -sSL https://raw.githubusercontent.com/kpandian-star/uppsala-diamps-device/main/setup.sh | sudo bash
```

---

## BLE Service Details

| Property | Value |
|----------|-------|
| **Service UUID** | `e5a50001-1000-8000-00805f9b34fb` |
| **Device Name** | HYTTON-MAS |
| **Firmware Version** | 1.1.0 |
| **Heartbeat Interval** | 60 seconds |
| **Simulator Port** | TCP 9001 |

### GATT Characteristics

| Name | UUID | Properties | Description |
|------|------|------------|-------------|
| Command Inbox | `e5a50002-...-00805f9b34fb` | Write | Receive commands (start scan, calibrate) |
| Telemetry Outbox | `e5a50003-...-00805f9b34fb` | Notify | Send scan data, status, results |
| Heartbeat | `e5a50004-...-00805f9b34fb` | Notify | Periodic heartbeat (60s) |
| Device Info | `e5a50005-...-00805f9b34fb` | Read/Write | Firmware, device ID, config |
| Command Response | `e5a50006-...-00805f9b34fb` | Notify | Command acknowledgement |

---

## Testing with the Simulator

The simulator exposes the same GATT service behavior over TCP (port 9001), allowing you to test all BLE interactions without physical hardware.

### Automated Test Suite

```bash
python3 ble_test_client.py
python3 ble_test_client.py --host 192.168.1.5  # remote host
```

### Manual Testing (netcat)

```bash
nc localhost 9001
```

Then send JSON commands:

```json
{"type": "help"}
{"type": "list_characteristics"}
{"type": "read_device_info"}
{"action": "start_measurement", "command_id": "cmd-001"}
{"action": "get_status", "command_id": "cmd-002"}
{"action": "stop_measurement", "command_id": "cmd-003"}
{"action": "calibrate", "command_id": "cmd-004"}
{"action": "get_diagnostics", "command_id": "cmd-005"}
{"type": "write_config", "config": {"measurement_interval": 2000}}
{"type": "start_heartbeat"}
{"type": "stop_heartbeat"}
```

### Example Session

```
$ nc localhost 9001
{"event":"connected","service_uuid":"e5a50001-1000-8000-00805f9b34fb","device_name":"HYTTON-MAS",...}

> {"action": "start_measurement", "command_id": "cmd-001"}
{"characteristic":"command_response","data":{"command_id":"cmd-001","status":"success","result":{"session_id":"sess-1739880123"}}}

> {"action": "get_status", "command_id": "cmd-002"}
{"characteristic":"command_response","data":{"command_id":"cmd-002","status":"success","result":{"status":"scanning","battery":85}}}
```

---

## Supported Commands

| Command | JSON | Response |
|---------|------|----------|
| Start measurement | `{"action": "start_measurement"}` | Session ID |
| Stop measurement | `{"action": "stop_measurement"}` | Confirmation |
| Get status | `{"action": "get_status"}` | Status, battery, session |
| Calibrate | `{"action": "calibrate"}` | Calibration result |
| Get diagnostics | `{"action": "get_diagnostics"}` | Uptime, memory, CPU temp |
| Read device info | `{"type": "read_device_info"}` | Device ID, firmware, config |
| Update config | `{"type": "write_config", "config": {...}}` | Updated config |
| Enable heartbeat | `{"type": "start_heartbeat"}` | Periodic heartbeat notifications |

---

## Data Formats

### Command Payload (→ command_inbox)
```json
{
  "action": "start_measurement",
  "command_id": "unique-id-001"
}
```

### Command Response (← command_response)
```json
{
  "command_id": "unique-id-001",
  "status": "success",
  "timestamp": 1739880123000,
  "result": {"session_id": "sess-1739880123"}
}
```

### Heartbeat (← heartbeat)
```json
{
  "type": "heartbeat",
  "device_id": "mas-001",
  "timestamp": 1739880123000,
  "status": "online",
  "battery": 85,
  "rssi": -45
}
```

### Device Info (← device_info)
```json
{
  "device_id": "mas-001",
  "firmware_version": "1.1.0",
  "hardware_version": "1.0",
  "manufacturer": "Hytton",
  "config": {
    "measurement_interval": 1000,
    "auto_start": false
  }
}
```

---

## File Structure

```
├── Dockerfile              # Docker image definition
├── docker-compose.yml      # Compose config (sim + test)
├── entrypoint.sh           # Container entrypoint (mode selection)
├── hytton_ble_service.py   # Main BLE service (real + simulation)
├── ble_simulator.py        # TCP-based BLE simulator
├── ble_test_client.py      # Automated test suite
├── DIAMPS_BLE_Specification_v1.0.docx  # Full BLE specification
└── README.md               # This file
```

---

## Requirements

**Simulation mode (Docker):** Any machine with Docker installed.

**Real BLE mode:** Raspberry Pi 3/4/5 with Bluetooth, running Raspberry Pi OS.

---

## Support

- **Kannan Sivasankara Pandian** — k.pandian@hytton.com
- **Siju John** — s.john@hytton.com
