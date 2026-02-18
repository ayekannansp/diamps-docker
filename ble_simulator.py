#!/usr/bin/env python3
"""
Hytton MAS BLE Simulator
Simulates the BLE GATT service over TCP for integration testing
without requiring physical BLE hardware.

Connect via TCP on port 9001 and exchange JSON messages that mirror
the BLE characteristic behavior.

Usage:
  python3 ble_simulator.py              # standalone
  python3 hytton_ble_service.py --mode simulate  # via main entry

Test with:
  python3 ble_test_client.py            # automated test suite
  nc localhost 9001                     # manual testing
"""

import json
import time
import logging
import signal
import sys
import socket
import threading
import select

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('hytton-ble-sim')

# =============================================================================
# BLE UUIDs (same as real service)
# =============================================================================
SERVICE_UUID = 'e5a50001-1000-8000-00805f9b34fb'
CHARACTERISTICS = {
    'command_inbox':     'e5a50002-1000-8000-00805f9b34fb',
    'telemetry_outbox':  'e5a50003-1000-8000-00805f9b34fb',
    'heartbeat':         'e5a50004-1000-8000-00805f9b34fb',
    'device_info':       'e5a50005-1000-8000-00805f9b34fb',
    'command_response':  'e5a50006-1000-8000-00805f9b34fb',
}

DEVICE_CONFIG = {
    'device_id': 'mas-001',
    'device_name': 'HYTTON-MAS',
    'firmware_version': '1.1.0',
    'hardware_version': '1.0',
    'manufacturer': 'Hytton',
    'heartbeat_interval': 60,
}


class BLESimulator:
    """Simulates BLE GATT service behavior over TCP."""

    def __init__(self, host='0.0.0.0', port=9001):
        self.host = host
        self.port = port
        self.running = False
        self.clients = []
        self.heartbeat_enabled = False
        self.telemetry_enabled = False
        self.device_info = {
            'device_id': DEVICE_CONFIG['device_id'],
            'firmware_version': DEVICE_CONFIG['firmware_version'],
            'hardware_version': DEVICE_CONFIG['hardware_version'],
            'manufacturer': DEVICE_CONFIG['manufacturer'],
            'config': {'measurement_interval': 1000, 'auto_start': False}
        }
        self.scan_session = None

    def handle_message(self, data_str):
        """Process incoming message and return response(s)."""
        try:
            msg = json.loads(data_str)
        except json.JSONDecodeError:
            return [{'error': 'invalid_json', 'message': 'Could not parse JSON'}]

        msg_type = msg.get('type', msg.get('action', ''))
        responses = []

        # --- READ: device_info ---
        if msg_type == 'read_device_info':
            responses.append({
                'characteristic': 'device_info',
                'uuid': CHARACTERISTICS['device_info'],
                'data': self.device_info
            })

        # --- WRITE: command_inbox ---
        elif msg_type in ('command', 'write_command') or 'action' in msg:
            action = msg.get('action', msg.get('command', ''))
            response = {
                'characteristic': 'command_response',
                'uuid': CHARACTERISTICS['command_response'],
                'data': {
                    'command_id': msg.get('command_id', f'cmd-{int(time.time())}'),
                    'status': 'success',
                    'timestamp': int(time.time() * 1000),
                    'result': {}
                }
            }

            if action == 'start_measurement':
                self.scan_session = f'sess-{int(time.time())}'
                response['data']['result']['session_id'] = self.scan_session
                logger.info('Measurement started: session %s', self.scan_session)

            elif action == 'stop_measurement':
                response['data']['result'] = {'status': 'stopped', 'session_id': self.scan_session}
                self.scan_session = None
                logger.info('Measurement stopped')

            elif action == 'get_status':
                response['data']['result'] = {
                    'status': 'scanning' if self.scan_session else 'ready',
                    'battery': 85,
                    'session_id': self.scan_session
                }

            elif action == 'calibrate':
                response['data']['result'] = {'calibration': 'complete', 'offset': 0.02}
                logger.info('Calibration completed')

            elif action == 'get_diagnostics':
                response['data']['result'] = {
                    'uptime_seconds': int(time.time()) % 86400,
                    'ble_connections': len(self.clients),
                    'memory_free_kb': 512000,
                    'cpu_temp_c': 42.5
                }

            else:
                response['data']['status'] = 'unknown_command'
                logger.warning('Unknown command: %s', action)

            responses.append(response)

        # --- WRITE: device_info config update ---
        elif msg_type == 'write_config':
            if 'config' in msg:
                self.device_info['config'].update(msg['config'])
                logger.info('Config updated: %s', msg['config'])
                responses.append({
                    'characteristic': 'device_info',
                    'uuid': CHARACTERISTICS['device_info'],
                    'status': 'config_updated',
                    'data': self.device_info
                })

        # --- NOTIFY: enable/disable heartbeat ---
        elif msg_type == 'start_heartbeat':
            self.heartbeat_enabled = True
            logger.info('Heartbeat notifications enabled')
            responses.append({'status': 'heartbeat_enabled'})

        elif msg_type == 'stop_heartbeat':
            self.heartbeat_enabled = False
            logger.info('Heartbeat notifications disabled')
            responses.append({'status': 'heartbeat_disabled'})

        # --- NOTIFY: enable/disable telemetry ---
        elif msg_type == 'start_telemetry':
            self.telemetry_enabled = True
            logger.info('Telemetry notifications enabled')
            responses.append({'status': 'telemetry_enabled'})

        elif msg_type == 'stop_telemetry':
            self.telemetry_enabled = False
            logger.info('Telemetry notifications disabled')
            responses.append({'status': 'telemetry_disabled'})

        # --- LIST: available characteristics ---
        elif msg_type == 'list_characteristics':
            responses.append({
                'service_uuid': SERVICE_UUID,
                'device_name': DEVICE_CONFIG['device_name'],
                'characteristics': CHARACTERISTICS
            })

        # --- HELP ---
        elif msg_type == 'help':
            responses.append({
                'available_commands': [
                    {'type': 'list_characteristics', 'desc': 'List all GATT characteristics'},
                    {'type': 'read_device_info', 'desc': 'Read device info characteristic'},
                    {'action': 'start_measurement', 'desc': 'Start a scan measurement'},
                    {'action': 'stop_measurement', 'desc': 'Stop current measurement'},
                    {'action': 'get_status', 'desc': 'Get device status'},
                    {'action': 'calibrate', 'desc': 'Run calibration'},
                    {'action': 'get_diagnostics', 'desc': 'Get diagnostic info'},
                    {'type': 'write_config', 'config': {'measurement_interval': 2000}, 'desc': 'Update config'},
                    {'type': 'start_heartbeat', 'desc': 'Enable heartbeat notifications'},
                    {'type': 'stop_heartbeat', 'desc': 'Disable heartbeat notifications'},
                    {'type': 'start_telemetry', 'desc': 'Enable telemetry notifications'},
                    {'type': 'stop_telemetry', 'desc': 'Disable telemetry notifications'},
                ]
            })

        else:
            responses.append({
                'error': 'unknown_type',
                'message': f'Unknown message type: {msg_type}',
                'hint': 'Send {\"type\": \"help\"} for available commands'
            })

        return responses

    def heartbeat_loop(self):
        """Send periodic heartbeat to all connected clients."""
        while self.running:
            time.sleep(DEVICE_CONFIG['heartbeat_interval'])
            if self.heartbeat_enabled and self.clients:
                heartbeat = {
                    'characteristic': 'heartbeat',
                    'uuid': CHARACTERISTICS['heartbeat'],
                    'notification': True,
                    'data': {
                        'type': 'heartbeat',
                        'device_id': DEVICE_CONFIG['device_id'],
                        'timestamp': int(time.time() * 1000),
                        'status': 'online',
                        'battery': 85,
                        'rssi': -45
                    }
                }
                self.broadcast(heartbeat)

    def broadcast(self, data):
        """Send data to all connected clients."""
        msg = json.dumps(data) + '\n'
        for client in self.clients[:]:
            try:
                client.sendall(msg.encode('utf-8'))
            except (BrokenPipeError, ConnectionResetError):
                self.clients.remove(client)

    def handle_client(self, client_socket, addr):
        """Handle a single client connection."""
        logger.info('Client connected: %s:%d', addr[0], addr[1])
        self.clients.append(client_socket)

        # Send connection info
        welcome = {
            'event': 'connected',
            'service_uuid': SERVICE_UUID,
            'device_name': DEVICE_CONFIG['device_name'],
            'firmware_version': DEVICE_CONFIG['firmware_version'],
            'hint': 'Send {"type": "help"} for available commands'
        }
        try:
            client_socket.sendall((json.dumps(welcome) + '\n').encode('utf-8'))
        except Exception:
            pass

        buffer = ''
        while self.running:
            try:
                ready = select.select([client_socket], [], [], 1.0)
                if not ready[0]:
                    continue
                data = client_socket.recv(4096)
                if not data:
                    break
                buffer += data.decode('utf-8')
                while '\n' in buffer:
                    line, buffer = buffer.split('\n', 1)
                    line = line.strip()
                    if not line:
                        continue
                    responses = self.handle_message(line)
                    for resp in responses:
                        client_socket.sendall((json.dumps(resp) + '\n').encode('utf-8'))
            except (ConnectionResetError, BrokenPipeError):
                break
            except Exception as e:
                logger.error('Client error: %s', e)
                break

        if client_socket in self.clients:
            self.clients.remove(client_socket)
        client_socket.close()
        logger.info('Client disconnected: %s:%d', addr[0], addr[1])

    def start(self):
        """Start the TCP simulation server."""
        self.running = True
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind((self.host, self.port))
        server.listen(5)
        server.settimeout(1.0)

        # Start heartbeat thread
        heartbeat_thread = threading.Thread(target=self.heartbeat_loop, daemon=True)
        heartbeat_thread.start()

        print('')
        logger.info('=' * 55)
        logger.info('Hytton MAS BLE Simulator Started (TCP Mode)')
        logger.info('Device Name: %s', DEVICE_CONFIG['device_name'])
        logger.info('Service UUID: %s', SERVICE_UUID)
        logger.info('Listening on: %s:%d', self.host, self.port)
        logger.info('')
        logger.info('Connect with:')
        logger.info('  nc localhost %d', self.port)
        logger.info('  python3 ble_test_client.py')
        logger.info('=' * 55)
        print('')

        def shutdown(signum, frame):
            logger.info('Shutting down...')
            self.running = False

        signal.signal(signal.SIGINT, shutdown)
        signal.signal(signal.SIGTERM, shutdown)

        while self.running:
            try:
                client_socket, addr = server.accept()
                thread = threading.Thread(target=self.handle_client,
                                         args=(client_socket, addr), daemon=True)
                thread.start()
            except socket.timeout:
                continue
            except Exception as e:
                if self.running:
                    logger.error('Accept error: %s', e)

        server.close()
        logger.info('Simulator stopped')


def run_simulator():
    """Entry point for simulation mode."""
    sim = BLESimulator()
    sim.start()


if __name__ == '__main__':
    run_simulator()
