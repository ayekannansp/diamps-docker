#!/usr/bin/env python3
"""
Hytton MAS BLE Test Client
Tests all GATT characteristics via the TCP simulator.

Usage:
  python3 ble_test_client.py                    # test against localhost:9001
  python3 ble_test_client.py --host 192.168.1.5 # test against remote host
  python3 ble_test_client.py --port 9001        # custom port
"""

import json
import socket
import sys
import time
import argparse

GREEN = '\033[0;32m'
RED = '\033[0;31m'
YELLOW = '\033[1;33m'
CYAN = '\033[0;36m'
NC = '\033[0m'

class BLETestClient:
    def __init__(self, host='localhost', port=9001):
        self.host = host
        self.port = port
        self.sock = None
        self.buffer = ''
        self.passed = 0
        self.failed = 0

    def connect(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(5.0)
        self.sock.connect((self.host, self.port))
        # Read welcome message
        welcome = self.recv()
        return welcome

    def send(self, data):
        msg = json.dumps(data) + '\n'
        self.sock.sendall(msg.encode('utf-8'))

    def recv(self):
        while '\n' not in self.buffer:
            chunk = self.sock.recv(4096).decode('utf-8')
            if not chunk:
                raise ConnectionError('Server closed connection')
            self.buffer += chunk
        line, self.buffer = self.buffer.split('\n', 1)
        return json.loads(line.strip())

    def send_recv(self, data):
        self.send(data)
        return self.recv()

    def check(self, test_name, condition, detail=''):
        if condition:
            print(f'  {GREEN}✓ PASS{NC}: {test_name}')
            self.passed += 1
        else:
            print(f'  {RED}✗ FAIL{NC}: {test_name}' + (f' ({detail})' if detail else ''))
            self.failed += 1

    def close(self):
        if self.sock:
            self.sock.close()

    def run_tests(self):
        print(f'\n{CYAN}{"=" * 60}')
        print('  Hytton MAS BLE Service — Integration Test Suite')
        print(f'  Target: {self.host}:{self.port}')
        print(f'{"=" * 60}{NC}\n')

        # --- Test 1: Connection ---
        print(f'{YELLOW}[1/8] Connection & Discovery{NC}')
        try:
            welcome = self.connect()
            self.check('TCP connection established', True)
            self.check('Welcome message received', 'event' in welcome and welcome['event'] == 'connected')
            self.check('Service UUID present', welcome.get('service_uuid') == 'e5a50001-1000-8000-00805f9b34fb')
            self.check('Device name is HYTTON-MAS', welcome.get('device_name') == 'HYTTON-MAS')
        except Exception as e:
            self.check('TCP connection', False, str(e))
            print(f'\n{RED}Cannot continue without connection.{NC}')
            return

        # --- Test 2: List Characteristics ---
        print(f'\n{YELLOW}[2/8] List Characteristics{NC}')
        resp = self.send_recv({'type': 'list_characteristics'})
        self.check('Service UUID matches', resp.get('service_uuid') == 'e5a50001-1000-8000-00805f9b34fb')
        chars = resp.get('characteristics', {})
        self.check('command_inbox present', 'command_inbox' in chars)
        self.check('telemetry_outbox present', 'telemetry_outbox' in chars)
        self.check('heartbeat present', 'heartbeat' in chars)
        self.check('device_info present', 'device_info' in chars)
        self.check('command_response present', 'command_response' in chars)

        # --- Test 3: Read Device Info ---
        print(f'\n{YELLOW}[3/8] Read Device Info (device_info characteristic){NC}')
        resp = self.send_recv({'type': 'read_device_info'})
        data = resp.get('data', {})
        self.check('Device ID is mas-001', data.get('device_id') == 'mas-001')
        self.check('Firmware version present', 'firmware_version' in data)
        self.check('Manufacturer is Hytton', data.get('manufacturer') == 'Hytton')
        self.check('Config object present', 'config' in data)

        # --- Test 4: Write Command — start_measurement ---
        print(f'\n{YELLOW}[4/8] Write Command: start_measurement{NC}')
        resp = self.send_recv({
            'action': 'start_measurement',
            'command_id': 'test-cmd-001'
        })
        cmd_data = resp.get('data', {})
        self.check('Command acknowledged', cmd_data.get('status') == 'success')
        self.check('Command ID echoed back', cmd_data.get('command_id') == 'test-cmd-001')
        session_id = cmd_data.get('result', {}).get('session_id', '')
        self.check('Session ID returned', session_id.startswith('sess-'))

        # --- Test 5: Write Command — get_status ---
        print(f'\n{YELLOW}[5/8] Write Command: get_status{NC}')
        resp = self.send_recv({'action': 'get_status', 'command_id': 'test-cmd-002'})
        result = resp.get('data', {}).get('result', {})
        self.check('Status is scanning', result.get('status') == 'scanning')
        self.check('Battery level present', 'battery' in result)
        self.check('Session ID matches', result.get('session_id') == session_id)

        # --- Test 6: Write Command — stop_measurement ---
        print(f'\n{YELLOW}[6/8] Write Command: stop_measurement{NC}')
        resp = self.send_recv({'action': 'stop_measurement', 'command_id': 'test-cmd-003'})
        cmd_data = resp.get('data', {})
        self.check('Stop acknowledged', cmd_data.get('status') == 'success')

        # --- Test 7: Write Command — calibrate & diagnostics ---
        print(f'\n{YELLOW}[7/8] Write Commands: calibrate & get_diagnostics{NC}')
        resp = self.send_recv({'action': 'calibrate', 'command_id': 'test-cmd-004'})
        self.check('Calibration complete', resp.get('data', {}).get('result', {}).get('calibration') == 'complete')

        resp = self.send_recv({'action': 'get_diagnostics', 'command_id': 'test-cmd-005'})
        diag = resp.get('data', {}).get('result', {})
        self.check('Uptime returned', 'uptime_seconds' in diag)
        self.check('Memory info returned', 'memory_free_kb' in diag)
        self.check('CPU temp returned', 'cpu_temp_c' in diag)

        # --- Test 8: Write Config ---
        print(f'\n{YELLOW}[8/8] Write Config (device_info characteristic){NC}')
        resp = self.send_recv({
            'type': 'write_config',
            'config': {'measurement_interval': 2000, 'auto_start': True}
        })
        updated = resp.get('data', {}).get('config', {})
        self.check('Measurement interval updated', updated.get('measurement_interval') == 2000)
        self.check('Auto-start updated', updated.get('auto_start') is True)

        # --- Summary ---
        total = self.passed + self.failed
        print(f'\n{CYAN}{"=" * 60}')
        print(f'  TEST RESULTS: {self.passed}/{total} passed', end='')
        if self.failed > 0:
            print(f', {RED}{self.failed} failed{NC}')
        else:
            print(f' — {GREEN}ALL PASSED{NC}')
        print(f'{CYAN}{"=" * 60}{NC}\n')

        self.close()
        return self.failed == 0


def main():
    parser = argparse.ArgumentParser(description='Hytton MAS BLE Test Client')
    parser.add_argument('--host', default='localhost', help='Simulator host (default: localhost)')
    parser.add_argument('--port', type=int, default=9001, help='Simulator port (default: 9001)')
    args = parser.parse_args()

    client = BLETestClient(host=args.host, port=args.port)
    success = client.run_tests()
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
