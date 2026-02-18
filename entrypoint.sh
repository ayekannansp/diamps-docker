#!/bin/bash
# =============================================================================
# Hytton MAS BLE Service - Docker Entrypoint
# =============================================================================

set -e

MODE=${BLE_MODE:-simulate}

echo ""
echo "=============================================="
echo "  Hytton MAS BLE Service (Docker)"
echo "  Version 1.1 | February 2026"
echo "  Mode: ${MODE}"
echo "=============================================="
echo ""

if [ "$MODE" = "ble" ]; then
    # Real BLE mode - requires --privileged and host bluetooth
    if [ ! -d /var/run/dbus ]; then
        mkdir -p /var/run/dbus
    fi
    
    # Start D-Bus if not running
    if [ ! -f /var/run/dbus/pid ] || ! kill -0 $(cat /var/run/dbus/pid) 2>/dev/null; then
        dbus-daemon --system --fork
    fi
    
    # Start BlueZ
    bluetoothd &
    sleep 2
    
    # Configure BLE adapter
    hciconfig hci0 up 2>/dev/null || echo "Warning: No BLE adapter found. Use --mode simulate instead."
    
    exec python3 /app/hytton_ble_service.py --mode ble
else
    # Simulation mode - TCP server, no hardware needed
    exec python3 /app/hytton_ble_service.py --mode simulate
fi
