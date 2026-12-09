"""Registers the remote with BlueZ, tracks the connection to the TV box,
sends key reports and recovers from the usual mishaps (adapter turned off
or unplugged, bluetoothd restarts, dropped advertisements)."""
import collections
import time

import dbus
import dbus.exceptions
from gi.repository import GLib

from . import hid, state, system
from .gatt import (ADV_PATH, AGENT_PATH, APP_PATH, DBUS_OM, DBUS_PROP,
                   Advertisement, Agent, build_application)
from .lemode import le_mode_state

BLUEZ = "org.bluez"
ADAPTER_IFACE = "org.bluez.Adapter1"
DEVICE_IFACE = "org.bluez.Device1"
GATT_MANAGER = "org.bluez.GattManager1"
ADV_MANAGER = "org.bluez.LEAdvertisingManager1"
AGENT_MANAGER = "org.bluez.AgentManager1"

KEY_GAP_MS = 20
SUBSCRIBE_TIMEOUT_S = 20

HINT_NO_SUBSCRIBE = ("The box is connected but hasn't turned on key reports. "
                     "If keys don't work, quit and run `onn-remote reset`, "
                     "then pair again.")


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
        self.hint = None          # most important thing for the user to do
        self.warned_not_live = False

        self.adapter_path = None
        self.adapter_addr = "?"
        self.bluez_up = False
        self.registering = False
        self.advertising = False
        self.adv_pending = False
        self.device_path = None
        self.device_name = None
        self.connected = False
        self.paired = False
        self.le_state = le_mode_state()
        self.gatt_mgr = self.adv_mgr = None
        self.repower_pending = False
        self.conn_generation = 0  # bumps on every (re)connection

        self.app, self.kbd, self.cons = build_application(
            bus, self._on_notify_change)
        self.adv = Advertisement(bus, name, appearance,
                                 on_release=self._on_adv_released)
        self.agent = Agent(bus, self)

        bus.add_signal_receiver(self._on_props_changed,
                                dbus_interface=DBUS_PROP,
                                signal_name="PropertiesChanged",
                                bus_name=BLUEZ, path_keyword="path")
        bus.add_signal_receiver(self._on_ifaces_added,
                                dbus_interface=DBUS_OM,
                                signal_name="InterfacesAdded", bus_name=BLUEZ)
        bus.add_signal_receiver(self._on_ifaces_removed,
                                dbus_interface=DBUS_OM,
                                signal_name="InterfacesRemoved",
                                bus_name=BLUEZ)
        # Fires now if bluetoothd is running, and again whenever it restarts.
        bus.watch_name_owner(BLUEZ, self._on_bluez_owner)

    # ---- UI hooks ---------------------------------------------------------

    def log(self, msg):
        stamp = time.strftime("%H:%M:%S")
        self.logs.append((stamp, msg))
        if self.echo_logs:
            print(f"{stamp}  {msg}", flush=True)
        self.changed()

    def set_hint(self, hint):
        if hint != self.hint:
            self.hint = hint
            if hint:
                self.log(hint)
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

    # ---- BlueZ lifecycle ------------------------------------------------------

    def _on_notify_change(self, chrc):
        if chrc.notifying:
            self.log(f"Box subscribed to {chrc.name} reports: keys are live")
            if self.hint == HINT_NO_SUBSCRIBE:
                self.set_hint(None)
        self.changed()

    def _reset_link_state(self):
        self.advertising = self.adv_pending = False
        self.connected = False
        self.kbd.notifying = self.cons.notifying = False

    def _on_bluez_owner(self, owner):
        if owner:
            self.bluez_up = True
            self.set_hint(None)
            GLib.timeout_add(300, self.register)
        else:
            self.bluez_up = False
            self.adapter_path = None
            self._reset_link_state()
            self.set_hint("bluetoothd isn't running. Start it with "
                          "`sudo systemctl start bluetooth`; the remote "
                          "will reconnect by itself.")

    def _pick_adapter(self, objs):
        for path, ifaces in sorted(objs.items()):
            if GATT_MANAGER in ifaces and ADV_MANAGER in ifaces:
                if self.adapter_hint is None or path.endswith(self.adapter_hint):
                    return path, ifaces[ADAPTER_IFACE]
        return None, None

    def register(self):
        if self.registering or self.adapter_path:
            return False
        self.registering = True
        try:
            self._register()
        except dbus.exceptions.DBusException as e:
            self.log(f"BlueZ error while registering: {e.get_dbus_message()}")
            self.adapter_path = None
            GLib.timeout_add_seconds(3, self.register)
        finally:
            self.registering = False
        return False

    def _register(self):
        self.le_state = le_mode_state()
        om = dbus.Interface(self.bus.get_object(BLUEZ, "/"), DBUS_OM)
        objs = om.GetManagedObjects()
        path, props = self._pick_adapter(objs)
        if not path:
            self.set_hint("No Bluetooth LE adapter found. Plug one in or turn "
                          "Bluetooth on; the remote starts as soon as one "
                          "appears.")
            return
        self.adapter_path = path
        self.adapter_addr = f"{props.get('Address')} ({props.get('AddressType')})"
        obj = self.bus.get_object(BLUEZ, path)
        self.gatt_mgr = dbus.Interface(obj, GATT_MANAGER)
        self.adv_mgr = dbus.Interface(obj, ADV_MANAGER)

        if not self._ensure_powered(props):
            return  # will retry from the Powered property change
        dbus.Interface(obj, DBUS_PROP).Set(ADAPTER_IFACE, "Pairable",
                                           dbus.Boolean(True))

        agent_mgr = dbus.Interface(self.bus.get_object(BLUEZ, "/org/bluez"),
                                   AGENT_MANAGER)
        try:
            agent_mgr.RegisterAgent(AGENT_PATH, self.io_cap)
        except dbus.exceptions.DBusException:
            pass  # already registered
        try:
            agent_mgr.RequestDefaultAgent(AGENT_PATH)
        except dbus.exceptions.DBusException as e:
            self.log(f"Could not become the default pairing agent: "
                     f"{e.get_dbus_message()}")

        for dpath, ifaces in objs.items():
            d = ifaces.get(DEVICE_IFACE)
            if d and self._ours(dpath) and d.get("Connected"):
                self._set_device(dpath, d)

        def ok():
            self.log("Remote registered with BlueZ")
            if self.hint and "adapter" in self.hint.lower():
                self.set_hint(None)
            # After a power cycle BlueZ may still hold our old advertisement
            # without the controller sending it: always re-add it.
            self.start_advertising(fresh=True)

        def err(e):
            name = e.get_dbus_name()
            if name == "org.bluez.Error.AlreadyExists":
                ok()
                return
            self.log(f"Failed to register the remote with BlueZ: "
                     f"{e.get_dbus_message()}")
            GLib.timeout_add_seconds(3, self._retry_register)
        self.gatt_mgr.RegisterApplication(APP_PATH, {}, reply_handler=ok,
                                          error_handler=err)

    def _retry_register(self):
        self.adapter_path = None
        self.register()
        return False

    def _ensure_powered(self, props):
        if props.get("Powered"):
            return True
        blocks = system.rfkill_bluetooth()
        if any(hard for _, _, hard in blocks):
            self.set_hint("Bluetooth is switched off by a hardware switch or "
                          "key (rfkill hard block). Turn it on to continue.")
            return False
        if any(soft for _, soft, _ in blocks):
            self.log("Bluetooth is blocked (rfkill); unblocking it")
            if not system.rfkill_unblock():
                self.set_hint("Bluetooth is turned off. Turn it on in your "
                              "system settings or run `rfkill unblock "
                              "bluetooth`.")
                return False
        try:
            dbus.Interface(self.bus.get_object(BLUEZ, self.adapter_path),
                           DBUS_PROP).Set(ADAPTER_IFACE, "Powered",
                                          dbus.Boolean(True))
            self.log("Turned the Bluetooth adapter on")
            return True
        except dbus.exceptions.DBusException as e:
            self.set_hint("Couldn't turn the Bluetooth adapter on "
                          f"({e.get_dbus_message()}). Turn Bluetooth on in "
                          "your system settings.")
            return False

    def _on_adv_released(self):
        # BlueZ dropped our advertisement (adapter reset, etc.): re-add it.
        self.advertising = False
        if not self.connected:
            GLib.timeout_add_seconds(1, self.start_advertising)

    def start_advertising(self, fresh=False):
        if self.adv_pending or not self.adv_mgr:
            return False
        if fresh:
            try:
                self.adv_mgr.UnregisterAdvertisement(ADV_PATH)
            except dbus.exceptions.DBusException:
                pass
            self.advertising = False
        if self.advertising:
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
            self.log(f"Advertising failed: {e.get_dbus_message()}; "
                     "retrying")
            self.advertising = False
            GLib.timeout_add_seconds(3, self.start_advertising)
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

    # ---- adapter / device tracking --------------------------------------------

    def _ours(self, path):
        return bool(self.adapter_path) and str(path).startswith(
            self.adapter_path + "/")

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
            self.conn_generation += 1
            GLib.timeout_add_seconds(SUBSCRIBE_TIMEOUT_S,
                                     self._check_subscribed,
                                     self.conn_generation)

    def _check_subscribed(self, generation):
        # Only warn if this very connection has lasted the whole timeout.
        if (generation == self.conn_generation and self.connected
                and not self.keys_live):
            self.set_hint(HINT_NO_SUBSCRIBE)
        return False

    def _on_ifaces_added(self, path, ifaces):
        if ADAPTER_IFACE in ifaces and not self.adapter_path:
            self.log(f"Bluetooth adapter appeared: {path}")
            GLib.timeout_add(500, self.register)
            return
        d = ifaces.get(DEVICE_IFACE)
        if d and self._ours(path) and d.get("Connected"):
            self._set_device(path, d)
            self.changed()

    def _on_ifaces_removed(self, path, interfaces):
        if ADAPTER_IFACE in interfaces and path == self.adapter_path:
            self.adapter_path = None
            self.gatt_mgr = self.adv_mgr = None
            self._reset_link_state()
            self.set_hint("The Bluetooth adapter went away. Plug it back in "
                          "or turn Bluetooth on; the remote resumes by itself.")

    def _on_props_changed(self, interface, changed, invalidated, path=None):
        if interface == ADAPTER_IFACE and path == self.adapter_path:
            self._on_adapter_changed(changed)
            return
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
                self.log(f"Disconnected: {self.device_name or path}. "
                         "It reconnects by itself while this is running.")
                if self.hint == HINT_NO_SUBSCRIBE:
                    self.set_hint(None)
                self.stop_advertising()
                GLib.timeout_add(500, self.start_advertising)
        if changed.get("Paired") or changed.get("Bonded"):
            if path == self.device_path:
                self.paired = True
            self.log("Paired; marking the box as trusted")
            try:
                dev.Set(DEVICE_IFACE, "Trusted", dbus.Boolean(True))
                props = dev.GetAll(DEVICE_IFACE)
                state.remember_box(str(props.get("Address")),
                                   str(props.get("Alias") or ""))
            except (dbus.exceptions.DBusException, OSError) as e:
                self.log(f"Could not record the box: {e}")
        if "Alias" in changed and path == self.device_path:
            self.device_name = str(changed["Alias"])
        self.changed()

    def _on_adapter_changed(self, changed):
        if "Powered" not in changed:
            return
        if changed["Powered"]:
            self.log("Bluetooth adapter is on")
            if self.hint and ("turned off" in self.hint or "adapter" in self.hint):
                self.set_hint(None)
            self.adapter_path = None
            GLib.timeout_add(500, self.register)
        else:
            self._reset_link_state()
            self.log("Bluetooth adapter was turned off; turning it back on")
            if not self.repower_pending:
                self.repower_pending = True
                GLib.timeout_add_seconds(2, self._repower)
        self.changed()

    def _repower(self):
        self.repower_pending = False
        if not self.adapter_path:
            return False
        try:
            props = dbus.Interface(self.bus.get_object(BLUEZ, self.adapter_path),
                                   DBUS_PROP).GetAll(ADAPTER_IFACE)
        except dbus.exceptions.DBusException:
            return False
        self._ensure_powered(props)
        return False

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
            if not self.warned_not_live:
                self.log("No TV box connected yet: key presses go nowhere "
                         "until it pairs or reconnects")
                self.warned_not_live = True
        else:
            self.warned_not_live = False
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
