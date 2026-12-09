"""Registers the remote with BlueZ, tracks the connection to the TV box
and sends key reports."""
import collections
import time

import dbus
import dbus.exceptions
from gi.repository import GLib

from . import hid
from .gatt import (ADV_PATH, AGENT_PATH, APP_PATH, DBUS_OM, DBUS_PROP,
                   Advertisement, Agent, build_application)
from .lemode import le_mode_active

BLUEZ = "org.bluez"
ADAPTER_IFACE = "org.bluez.Adapter1"
DEVICE_IFACE = "org.bluez.Device1"
GATT_MANAGER = "org.bluez.GattManager1"
ADV_MANAGER = "org.bluez.LEAdvertisingManager1"
AGENT_MANAGER = "org.bluez.AgentManager1"

KEY_GAP_MS = 20


class Controller:
    def __init__(self, bus, name="Onn-Remote", appearance=0x03C1,
                 adapter=None, io_cap="NoInputNoOutput", dpad="keyboard",
                 echo_logs=False):
        self.bus = bus
        self.name = name
        self.adapter_hint = adapter
        self.io_cap = io_cap
        self.echo_logs = echo_logs
        self.buttons = hid.buttons_for(dpad)

        self.logs = collections.deque(maxlen=300)
        self.listeners = []
        self.prompt_fn = None
        self.queue = collections.deque()
        self.sending = False

        self.adapter_path = None
        self.adapter_addr = "?"
        self.bluez_up = False
        self.advertising = False
        self.adv_pending = False
        self.device_path = None
        self.device_name = None
        self.connected = False
        self.paired = False
        self.le_ok = le_mode_active()
        self.gatt_mgr = self.adv_mgr = None

        self.app, self.kbd, self.cons = build_application(
            bus, self._on_notify_change)
        self.adv = Advertisement(bus, name, appearance)
        self.agent = Agent(bus, self)

        bus.add_signal_receiver(self._on_props_changed,
                                dbus_interface=DBUS_PROP,
                                signal_name="PropertiesChanged",
                                bus_name=BLUEZ, path_keyword="path")
        bus.add_signal_receiver(self._on_ifaces_added,
                                dbus_interface=DBUS_OM,
                                signal_name="InterfacesAdded", bus_name=BLUEZ)
        # Fires now if bluetoothd is running, and again whenever it restarts.
        bus.watch_name_owner(BLUEZ, self._on_bluez_owner)

    # ---- UI hooks ---------------------------------------------------------

    def log(self, msg):
        stamp = time.strftime("%H:%M:%S")
        self.logs.append((stamp, msg))
        if self.echo_logs:
            print(f"{stamp}  {msg}", flush=True)
        self.changed()

    def changed(self):
        for fn in self.listeners:
            fn()

    def prompt(self, text):
        if self.prompt_fn:
            return self.prompt_fn(text)
        return input(text).strip()

    @property
    def keys_live(self):
        return self.kbd.notifying or self.cons.notifying

    # ---- BlueZ registration -------------------------------------------------

    def _on_notify_change(self, chrc):
        if chrc.notifying:
            self.log(f"Box subscribed to {chrc.name} reports: keys are live")
        self.changed()

    def _on_bluez_owner(self, owner):
        if owner:
            self.bluez_up = True
            GLib.timeout_add(300, self.register)
        else:
            self.bluez_up = False
            self.advertising = self.adv_pending = False
            self.connected = False
            self.kbd.notifying = self.cons.notifying = False
            self.log("bluetoothd stopped; waiting for it to come back")

    def register(self):
        self.le_ok = le_mode_active()
        om = dbus.Interface(self.bus.get_object(BLUEZ, "/"), DBUS_OM)
        objs = om.GetManagedObjects()
        self.adapter_path = None
        for path, ifaces in sorted(objs.items()):
            if GATT_MANAGER in ifaces and ADV_MANAGER in ifaces:
                if self.adapter_hint is None or path.endswith(self.adapter_hint):
                    self.adapter_path = path
                    a = ifaces[ADAPTER_IFACE]
                    self.adapter_addr = (f"{a.get('Address')} "
                                         f"({a.get('AddressType')})")
                    break
        if not self.adapter_path:
            self.log("No Bluetooth LE adapter found")
            return False

        obj = self.bus.get_object(BLUEZ, self.adapter_path)
        props = dbus.Interface(obj, DBUS_PROP)
        props.Set(ADAPTER_IFACE, "Powered", dbus.Boolean(True))
        props.Set(ADAPTER_IFACE, "Pairable", dbus.Boolean(True))
        self.gatt_mgr = dbus.Interface(obj, GATT_MANAGER)
        self.adv_mgr = dbus.Interface(obj, ADV_MANAGER)

        agent_mgr = dbus.Interface(self.bus.get_object(BLUEZ, "/org/bluez"),
                                   AGENT_MANAGER)
        try:
            agent_mgr.RegisterAgent(AGENT_PATH, self.io_cap)
        except dbus.exceptions.DBusException:
            pass  # already registered
        try:
            agent_mgr.RequestDefaultAgent(AGENT_PATH)
        except dbus.exceptions.DBusException as e:
            self.log(f"Could not become the default pairing agent: {e}")

        for path, ifaces in objs.items():
            d = ifaces.get(DEVICE_IFACE)
            if d and path.startswith(self.adapter_path) and d.get("Connected"):
                self._set_device(path, d)

        def ok():
            self.log("Remote registered with BlueZ")
            if not self.connected:
                self.start_advertising()

        def err(e):
            self.log(f"Failed to register the remote with BlueZ: {e}")
        self.gatt_mgr.RegisterApplication(APP_PATH, {}, reply_handler=ok,
                                          error_handler=err)
        return False

    def start_advertising(self):
        if self.advertising or self.adv_pending or not self.adv_mgr:
            return False
        self.adv_pending = True

        def ok():
            self.adv_pending = False
            self.advertising = True
            self.log(f"Advertising as '{self.name}'")
            self.changed()

        def err(e):
            self.adv_pending = False
            if e.get_dbus_name() == "org.bluez.Error.AlreadyExists":
                self.advertising = True
                return
            self.log(f"Advertising failed: {e}")
        self.adv_mgr.RegisterAdvertisement(ADV_PATH, {}, reply_handler=ok,
                                           error_handler=err)
        return False

    def stop_advertising(self):
        if self.advertising and self.adv_mgr:
            try:
                self.adv_mgr.UnregisterAdvertisement(ADV_PATH)
            except dbus.exceptions.DBusException:
                pass
        self.advertising = False

    # ---- connection tracking -----------------------------------------------

    def _set_device(self, path, props):
        self.device_path = path
        self.device_name = str(props.get("Alias") or props.get("Address")
                               or path.rsplit("/", 1)[-1])
        self.connected = bool(props.get("Connected"))
        self.paired = bool(props.get("Paired"))
        if self.connected:
            # BlueZ keeps the advertisement registered while connected; the
            # controller just stops sending it. Don't touch `advertising`.
            self.log(f"Connected: {self.device_name}")

    def _ours(self, path):
        return bool(self.adapter_path) and str(path).startswith(
            self.adapter_path + "/")

    def _on_ifaces_added(self, path, ifaces):
        d = ifaces.get(DEVICE_IFACE)
        if d and self._ours(path) and d.get("Connected"):
            self._set_device(path, d)
            self.changed()

    def _on_props_changed(self, interface, changed, invalidated, path=None):
        if interface != DEVICE_IFACE or not self._ours(path):
            return
        dev = dbus.Interface(self.bus.get_object(BLUEZ, path), DBUS_PROP)
        if "Connected" in changed:
            if changed["Connected"]:
                try:
                    self._set_device(path, dev.GetAll(DEVICE_IFACE))
                except dbus.exceptions.DBusException:
                    self.connected = True
            elif path == self.device_path or self.device_path is None:
                self.connected = False
                self.kbd.notifying = self.cons.notifying = False
                self.log(f"Disconnected: {self.device_name or path}")
                self.stop_advertising()
                GLib.timeout_add(500, self.start_advertising)
        if changed.get("Paired") or changed.get("Bonded"):
            if path == self.device_path:
                self.paired = True
            self.log("Paired; marking the box as trusted")
            try:
                dev.Set(DEVICE_IFACE, "Trusted", dbus.Boolean(True))
            except dbus.exceptions.DBusException as e:
                self.log(f"Could not mark the box as trusted: {e}")
        if "Alias" in changed and path == self.device_path:
            self.device_name = str(changed["Alias"])
        self.changed()

    # ---- sending --------------------------------------------------------------

    def send_action(self, action, hold_ms=0):
        kind, down, up = hid.reports(action)
        chrc = self.kbd if kind == "kbd" else self.cons
        self.queue.append((chrc, down, max(hold_ms, KEY_GAP_MS)))
        self.queue.append((chrc, up, KEY_GAP_MS))
        if not self.sending:
            self._pump()

    def _pump(self):
        if not self.queue:
            self.sending = False
            return False
        self.sending = True
        chrc, value, delay = self.queue.popleft()
        chrc.send(value)
        GLib.timeout_add(delay, self._pump)
        return False

    def press(self, button_id, long=False):
        _, action = self.buttons[button_id]
        if not self.connected:
            self.log(f"{button_id}: no TV box connected yet")
        self.send_action(action, hid.LONG_PRESS_MS if long else 0)

    def type_text(self, text):
        actions, skipped = hid.text_actions(text)
        for action in actions:
            self.send_action(action)
        return skipped

    def type_key(self, usage):
        self.send_action(hid.kbd(usage))

    def shutdown(self):
        self.stop_advertising()
        try:
            if self.gatt_mgr:
                self.gatt_mgr.UnregisterApplication(APP_PATH)
        except dbus.exceptions.DBusException:
            pass
        try:
            dbus.Interface(self.bus.get_object(BLUEZ, "/org/bluez"),
                           AGENT_MANAGER).UnregisterAgent(AGENT_PATH)
        except dbus.exceptions.DBusException:
            pass
