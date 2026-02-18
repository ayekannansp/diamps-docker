#!/usr/bin/env python3
"""
Hytton MAS BLE Peripheral Service
Version: 1.1 | February 2026 (Docker Edition)

Service UUID: e5a50001-1000-8000-00805f9b34fb
Characteristics:
  - Command Inbox:     e5a50002-... (Write)
  - Telemetry Outbox:  e5a50003-... (Notify)
  - Heartbeat:         e5a50004-... (Notify)
  - Device Info:       e5a50005-... (Read/Write)
  - Command Response:  e5a50006-... (Notify)

Modes:
  --mode ble       Run with real BLE hardware (default)
  --mode simulate  Run BLE simulation over TCP for testing without hardware
"""

import json
import time
import logging
import sys
import signal
import argparse

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('hytton-ble')

# =============================================================================
# BLE UUIDs - Hytton MAS Service
# =============================================================================
SERVICE_UUID = 'e5a50001-1000-8000-00805f9b34fb'
CHAR_COMMAND_INBOX_UUID = 'e5a50002-1000-8000-00805f9b34fb'
CHAR_TELEMETRY_OUTBOX_UUID = 'e5a50003-1000-8000-00805f9b34fb'
CHAR_HEARTBEAT_UUID = 'e5a50004-1000-8000-00805f9b34fb'
CHAR_DEVICE_INFO_UUID = 'e5a50005-1000-8000-00805f9b34fb'
CHAR_COMMAND_RESPONSE_UUID = 'e5a50006-1000-8000-00805f9b34fb'

# Device configuration
DEVICE_CONFIG = {
    'device_id': 'mas-001',
    'device_name': 'HYTTON-MAS',
    'firmware_version': '1.1.0',
    'hardware_version': '1.0',
    'manufacturer': 'Hytton',
    'heartbeat_interval': 60,
}


# =============================================================================
# BLE Mode — all dbus/GLib-dependent code is deferred to avoid import errors
# when running in simulate mode (where dbus is not needed).
# =============================================================================
def run_ble():
    """Run with real BLE hardware via BlueZ D-Bus"""
    import dbus
    import dbus.exceptions
    import dbus.mainloop.glib
    import dbus.service
    from gi.repository import GLib

    # BlueZ D-Bus constants
    BLUEZ_SERVICE_NAME = 'org.bluez'
    GATT_MANAGER_IFACE = 'org.bluez.GattManager1'
    DBUS_OM_IFACE = 'org.freedesktop.DBus.ObjectManager'
    DBUS_PROP_IFACE = 'org.freedesktop.DBus.Properties'
    GATT_SERVICE_IFACE = 'org.bluez.GattService1'
    GATT_CHRC_IFACE = 'org.bluez.GattCharacteristic1'
    LE_ADVERTISING_MANAGER_IFACE = 'org.bluez.LEAdvertisingManager1'
    LE_ADVERTISEMENT_IFACE = 'org.bluez.LEAdvertisement1'

    # --- Exceptions ---
    class InvalidArgsException(dbus.exceptions.DBusException):
        _dbus_error_name = 'org.freedesktop.DBus.Error.InvalidArgs'

    class NotSupportedException(dbus.exceptions.DBusException):
        _dbus_error_name = 'org.bluez.Error.NotSupported'

    # --- BLE Advertisement ---
    class Advertisement(dbus.service.Object):
        PATH_BASE = '/org/bluez/hytton/advertisement'

        def __init__(self, bus, index, advertising_type):
            self.path = self.PATH_BASE + str(index)
            self.bus = bus
            self.ad_type = advertising_type
            self.service_uuids = None
            self.manufacturer_data = None
            self.local_name = None
            self.include_tx_power = False
            dbus.service.Object.__init__(self, bus, self.path)

        def get_properties(self):
            properties = {'Type': self.ad_type}
            if self.service_uuids:
                properties['ServiceUUIDs'] = dbus.Array(self.service_uuids, signature='s')
            if self.manufacturer_data:
                properties['ManufacturerData'] = dbus.Dictionary(self.manufacturer_data, signature='qv')
            if self.local_name:
                properties['LocalName'] = dbus.String(self.local_name)
            if self.include_tx_power:
                properties['IncludeTxPower'] = dbus.Boolean(self.include_tx_power)
            return {LE_ADVERTISEMENT_IFACE: properties}

        def get_path(self):
            return dbus.ObjectPath(self.path)

        @dbus.service.method(DBUS_PROP_IFACE, in_signature='s', out_signature='a{sv}')
        def GetAll(self, interface):
            if interface != LE_ADVERTISEMENT_IFACE:
                raise InvalidArgsException()
            return self.get_properties()[LE_ADVERTISEMENT_IFACE]

        @dbus.service.method(LE_ADVERTISEMENT_IFACE)
        def Release(self):
            logger.info('Advertisement released')

    class HyttonAdvertisement(Advertisement):
        def __init__(self, bus, index):
            Advertisement.__init__(self, bus, index, 'peripheral')
            self.service_uuids = [SERVICE_UUID]
            self.local_name = DEVICE_CONFIG['device_name']
            self.include_tx_power = True
            self.manufacturer_data = {0xFFFF: [0x01, 0x01, 0x00]}

    # --- GATT Application ---
    class Application(dbus.service.Object):
        def __init__(self, bus):
            self.path = '/'
            self.services = []
            dbus.service.Object.__init__(self, bus, self.path)

        def get_path(self):
            return dbus.ObjectPath(self.path)

        def add_service(self, service):
            self.services.append(service)

        @dbus.service.method(DBUS_OM_IFACE, out_signature='a{oa{sa{sv}}}')
        def GetManagedObjects(self):
            response = {}
            for service in self.services:
                response[service.get_path()] = service.get_properties()
                for chrc in service.get_characteristics():
                    response[chrc.get_path()] = chrc.get_properties()
            return response

    # --- GATT Service Base ---
    class Service(dbus.service.Object):
        PATH_BASE = '/org/bluez/hytton/service'

        def __init__(self, bus, index, uuid, primary):
            self.path = self.PATH_BASE + str(index)
            self.bus = bus
            self.uuid = uuid
            self.primary = primary
            self.characteristics = []
            dbus.service.Object.__init__(self, bus, self.path)

        def get_properties(self):
            return {GATT_SERVICE_IFACE: {
                'UUID': self.uuid,
                'Primary': self.primary,
                'Characteristics': dbus.Array([c.get_path() for c in self.characteristics], signature='o')
            }}

        def get_path(self):
            return dbus.ObjectPath(self.path)

        def add_characteristic(self, characteristic):
            self.characteristics.append(characteristic)

        def get_characteristics(self):
            return self.characteristics

        @dbus.service.method(DBUS_PROP_IFACE, in_signature='s', out_signature='a{sv}')
        def GetAll(self, interface):
            if interface != GATT_SERVICE_IFACE:
                raise InvalidArgsException()
            return self.get_properties()[GATT_SERVICE_IFACE]

    # --- GATT Characteristic Base ---
    class Characteristic(dbus.service.Object):
        def __init__(self, bus, index, uuid, flags, service):
            self.path = service.path + '/char' + str(index)
            self.bus = bus
            self.uuid = uuid
            self.service = service
            self.flags = flags
            self.notifying = False
            dbus.service.Object.__init__(self, bus, self.path)

        def get_properties(self):
            return {GATT_CHRC_IFACE: {
                'Service': self.service.get_path(),
                'UUID': self.uuid,
                'Flags': self.flags,
                'Descriptors': dbus.Array([], signature='o')
            }}

        def get_path(self):
            return dbus.ObjectPath(self.path)

        @dbus.service.method(DBUS_PROP_IFACE, in_signature='s', out_signature='a{sv}')
        def GetAll(self, interface):
            if interface != GATT_CHRC_IFACE:
                raise InvalidArgsException()
            return self.get_properties()[GATT_CHRC_IFACE]

        @dbus.service.method(GATT_CHRC_IFACE, in_signature='a{sv}', out_signature='ay')
        def ReadValue(self, options):
            raise NotSupportedException()

        @dbus.service.method(GATT_CHRC_IFACE, in_signature='aya{sv}')
        def WriteValue(self, value, options):
            raise NotSupportedException()

        @dbus.service.method(GATT_CHRC_IFACE)
        def StartNotify(self):
            raise NotSupportedException()

        @dbus.service.method(GATT_CHRC_IFACE)
        def StopNotify(self):
            raise NotSupportedException()

        @dbus.service.signal(DBUS_PROP_IFACE, signature='sa{sv}as')
        def PropertiesChanged(self, interface, changed, invalidated):
            pass

    # --- Characteristic Implementations ---
    class CommandInboxCharacteristic(Characteristic):
        """Receives commands from BACE Plus (Write)"""

        def __init__(self, bus, index, service):
            Characteristic.__init__(self, bus, index, CHAR_COMMAND_INBOX_UUID,
                                    ['write', 'write-without-response'], service)
            self.response_char = None

        def set_response_characteristic(self, response_char):
            self.response_char = response_char

        @dbus.service.method(GATT_CHRC_IFACE, in_signature='aya{sv}')
        def WriteValue(self, value, options):
            try:
                data = bytes(value).decode('utf-8')
                command = json.loads(data)
                logger.info('Command received: %s', command.get('action', 'unknown'))

                response = {
                    'command_id': command.get('command_id', 'unknown'),
                    'status': 'success',
                    'timestamp': int(time.time() * 1000),
                    'result': {}
                }

                action = command.get('action', '')
                if action == 'start_measurement':
                    response['result']['session_id'] = f'sess-{int(time.time())}'
                    logger.info('Measurement started: session %s', response['result']['session_id'])
                elif action == 'stop_measurement':
                    response['result'] = {'status': 'stopped'}
                    logger.info('Measurement stopped')
                elif action == 'get_status':
                    response['result'] = {'status': 'ready', 'battery': 85}
                elif action == 'calibrate':
                    response['result'] = {'calibration': 'complete', 'offset': 0.02}
                    logger.info('Calibration completed')
                elif action == 'get_diagnostics':
                    response['result'] = {
                        'uptime_seconds': int(time.time()) % 86400,
                        'ble_connections': 1,
                        'memory_free_kb': 512000,
                        'cpu_temp_c': 42.5
                    }
                else:
                    response['status'] = 'unknown_command'
                    logger.warning('Unknown command: %s', action)

                if self.response_char and self.response_char.notifying:
                    self.response_char.send_response(response)

            except Exception as e:
                logger.error('Command error: %s', e)

    class TelemetryOutboxCharacteristic(Characteristic):
        """Sends telemetry data to BACE Plus (Notify)"""

        def __init__(self, bus, index, service):
            Characteristic.__init__(self, bus, index, CHAR_TELEMETRY_OUTBOX_UUID,
                                    ['notify'], service)

        @dbus.service.method(GATT_CHRC_IFACE)
        def StartNotify(self):
            self.notifying = True
            logger.info('Telemetry notifications enabled')

        @dbus.service.method(GATT_CHRC_IFACE)
        def StopNotify(self):
            self.notifying = False
            logger.info('Telemetry notifications disabled')

        def send_telemetry(self, data):
            if not self.notifying:
                return
            payload = json.dumps(data).encode('utf-8')
            self.PropertiesChanged(GATT_CHRC_IFACE, {'Value': dbus.Array(payload, signature='y')}, [])

    class HeartbeatCharacteristic(Characteristic):
        """Periodic heartbeat every 60 seconds (Notify)"""

        def __init__(self, bus, index, service):
            Characteristic.__init__(self, bus, index, CHAR_HEARTBEAT_UUID,
                                    ['notify'], service)
            self.heartbeat_timer = None

        @dbus.service.method(GATT_CHRC_IFACE)
        def StartNotify(self):
            self.notifying = True
            logger.info('Heartbeat notifications enabled')
            self.send_heartbeat()
            self.heartbeat_timer = GLib.timeout_add_seconds(
                DEVICE_CONFIG['heartbeat_interval'], self.heartbeat_callback)

        @dbus.service.method(GATT_CHRC_IFACE)
        def StopNotify(self):
            self.notifying = False
            if self.heartbeat_timer:
                GLib.source_remove(self.heartbeat_timer)
                self.heartbeat_timer = None
            logger.info('Heartbeat notifications disabled')

        def heartbeat_callback(self):
            if self.notifying:
                self.send_heartbeat()
                return True
            return False

        def send_heartbeat(self):
            if not self.notifying:
                return
            heartbeat = {
                'type': 'heartbeat',
                'device_id': DEVICE_CONFIG['device_id'],
                'timestamp': int(time.time() * 1000),
                'status': 'online',
                'battery': 85,
                'rssi': -45
            }
            payload = json.dumps(heartbeat).encode('utf-8')
            self.PropertiesChanged(GATT_CHRC_IFACE, {'Value': dbus.Array(payload, signature='y')}, [])
            logger.info('Heartbeat sent')

    class DeviceInfoCharacteristic(Characteristic):
        """Device information (Read/Write)"""

        def __init__(self, bus, index, service):
            Characteristic.__init__(self, bus, index, CHAR_DEVICE_INFO_UUID,
                                    ['read', 'write'], service)
            self.device_info = {
                'device_id': DEVICE_CONFIG['device_id'],
                'firmware_version': DEVICE_CONFIG['firmware_version'],
                'hardware_version': DEVICE_CONFIG['hardware_version'],
                'manufacturer': DEVICE_CONFIG['manufacturer'],
                'config': {'measurement_interval': 1000, 'auto_start': False}
            }

        @dbus.service.method(GATT_CHRC_IFACE, in_signature='a{sv}', out_signature='ay')
        def ReadValue(self, options):
            payload = json.dumps(self.device_info).encode('utf-8')
            logger.info('Device info read')
            return dbus.Array(payload, signature='y')

        @dbus.service.method(GATT_CHRC_IFACE, in_signature='aya{sv}')
        def WriteValue(self, value, options):
            try:
                data = bytes(value).decode('utf-8')
                config_update = json.loads(data)
                if 'config' in config_update:
                    self.device_info['config'].update(config_update['config'])
                    logger.info('Config updated: %s', config_update['config'])
            except Exception as e:
                logger.error('Config write error: %s', e)

    class CommandResponseCharacteristic(Characteristic):
        """Command acknowledgment (Notify)"""

        def __init__(self, bus, index, service):
            Characteristic.__init__(self, bus, index, CHAR_COMMAND_RESPONSE_UUID,
                                    ['notify'], service)

        @dbus.service.method(GATT_CHRC_IFACE)
        def StartNotify(self):
            self.notifying = True
            logger.info('Command response notifications enabled')

        @dbus.service.method(GATT_CHRC_IFACE)
        def StopNotify(self):
            self.notifying = False
            logger.info('Command response notifications disabled')

        def send_response(self, response):
            if not self.notifying:
                return
            payload = json.dumps(response).encode('utf-8')
            self.PropertiesChanged(GATT_CHRC_IFACE, {'Value': dbus.Array(payload, signature='y')}, [])
            logger.info('Command response sent: %s', response.get('status'))

    # --- Hytton MAS Service ---
    class HyttonMASService(Service):
        def __init__(self, bus, index):
            Service.__init__(self, bus, index, SERVICE_UUID, True)

            self.cmd_inbox = CommandInboxCharacteristic(bus, 0, self)
            self.telemetry = TelemetryOutboxCharacteristic(bus, 1, self)
            self.heartbeat = HeartbeatCharacteristic(bus, 2, self)
            self.device_info = DeviceInfoCharacteristic(bus, 3, self)
            self.cmd_response = CommandResponseCharacteristic(bus, 4, self)

            self.cmd_inbox.set_response_characteristic(self.cmd_response)

            self.add_characteristic(self.cmd_inbox)
            self.add_characteristic(self.telemetry)
            self.add_characteristic(self.heartbeat)
            self.add_characteristic(self.device_info)
            self.add_characteristic(self.cmd_response)

            logger.info('HyttonMASService initialized')

    def find_adapter(bus):
        remote_om = dbus.Interface(bus.get_object(BLUEZ_SERVICE_NAME, '/'), DBUS_OM_IFACE)
        for o, props in remote_om.GetManagedObjects().items():
            if GATT_MANAGER_IFACE in props:
                return o
        return None

    # --- Run BLE ---
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()

    adapter = find_adapter(bus)
    if not adapter:
        logger.error('BLE adapter not found')
        sys.exit(1)

    logger.info('Using adapter: %s', adapter)

    service_manager = dbus.Interface(
        bus.get_object(BLUEZ_SERVICE_NAME, adapter), GATT_MANAGER_IFACE)
    ad_manager = dbus.Interface(
        bus.get_object(BLUEZ_SERVICE_NAME, adapter), LE_ADVERTISING_MANAGER_IFACE)

    app = Application(bus)
    app.add_service(HyttonMASService(bus, 0))

    advertisement = HyttonAdvertisement(bus, 0)
    mainloop = GLib.MainLoop()

    ad_manager.RegisterAdvertisement(
        advertisement.get_path(), {},
        reply_handler=lambda: logger.info('Advertisement registered'),
        error_handler=lambda e: logger.error('Advertisement failed: %s', e))

    service_manager.RegisterApplication(
        app.get_path(), {},
        reply_handler=lambda: logger.info('Application registered'),
        error_handler=lambda e: logger.error('Application failed: %s', e))

    signal.signal(signal.SIGINT, lambda s, f: mainloop.quit())
    signal.signal(signal.SIGTERM, lambda s, f: mainloop.quit())

    print('')
    logger.info('=' * 50)
    logger.info('Hytton MAS BLE Service Started (BLE Mode)')
    logger.info('Device Name: %s', DEVICE_CONFIG['device_name'])
    logger.info('Service UUID: %s', SERVICE_UUID)
    logger.info('=' * 50)
    print('')

    mainloop.run()
    logger.info('Service stopped')


# =============================================================================
# Main
# =============================================================================
def main():
    parser = argparse.ArgumentParser(description='Hytton MAS BLE Service')
    parser.add_argument('--mode', choices=['ble', 'simulate'], default='ble',
                        help='ble = real hardware, simulate = TCP simulation server')
    args = parser.parse_args()
    
    if args.mode == 'simulate':
        # Import and run simulation mode
        from ble_simulator import run_simulator
        run_simulator()
    else:
        run_ble()

if __name__ == '__main__':
    main()
