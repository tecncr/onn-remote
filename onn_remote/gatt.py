"""BlueZ D-Bus objects: the GATT application (HID over GATT), the LE
advertisement and the pairing agent."""
import dbus
import dbus.exceptions
import dbus.service

from .hid import CONSUMER_REPORT_ID, KBD_REPORT_ID, REPORT_MAP

DBUS_OM = "org.freedesktop.DBus.ObjectManager"
DBUS_PROP = "org.freedesktop.DBus.Properties"
SERVICE_IFACE = "org.bluez.GattService1"
CHRC_IFACE = "org.bluez.GattCharacteristic1"
DESC_IFACE = "org.bluez.GattDescriptor1"
ADV_IFACE = "org.bluez.LEAdvertisement1"
AGENT_IFACE = "org.bluez.Agent1"

APP_PATH = "/io/github/tecncr/onnremote"
ADV_PATH = APP_PATH + "/adv0"
AGENT_PATH = APP_PATH + "/agent"

# PnP ID of the onn remote as seen by Linux (HID 0005:0957:0005).
PNP_VENDOR_ID = 0x0957
PNP_PRODUCT_ID = 0x0005

APPEARANCE_KEYBOARD = 0x03C1


def uuid16(short):
    return f"0000{short:04x}-0000-1000-8000-00805f9b34fb"


def read_slice(value, options):
    """Honor BlueZ's `offset` read option. Long values such as the HID
    report map are read in chunks (ATT Read Blob); ignoring the offset makes
    the box receive the first chunk over and over."""
    offset = int(options.get("offset", 0)) if options else 0
    return dbus.Array(bytes(value)[offset:], signature="y")


class InvalidArgs(dbus.exceptions.DBusException):
    _dbus_error_name = "org.freedesktop.DBus.Error.InvalidArgs"


class Application(dbus.service.Object):
    def __init__(self, bus):
        self.path = APP_PATH
        self.services = []
        super().__init__(bus, self.path)

    @dbus.service.method(DBUS_OM, out_signature="a{oa{sa{sv}}}")
    def GetManagedObjects(self):
        resp = {}
        for s in self.services:
            resp[s.get_path()] = s.get_properties()
            for c in s.characteristics:
                resp[c.get_path()] = c.get_properties()
                for d in c.descriptors:
                    resp[d.get_path()] = d.get_properties()
        return resp


class Service(dbus.service.Object):
    def __init__(self, bus, index, uuid):
        self.path = f"{APP_PATH}/service{index}"
        self.uuid = uuid
        self.characteristics = []
        super().__init__(bus, self.path)

    def get_path(self):
        return dbus.ObjectPath(self.path)

    def add(self, chrc):
        self.characteristics.append(chrc)
        return chrc

    def get_properties(self):
        return {SERVICE_IFACE: {
            "UUID": self.uuid,
            "Primary": True,
            "Characteristics": dbus.Array(
                [c.get_path() for c in self.characteristics], signature="o"),
        }}

    @dbus.service.method(DBUS_PROP, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface):
        if interface != SERVICE_IFACE:
            raise InvalidArgs()
        return self.get_properties()[SERVICE_IFACE]


class Characteristic(dbus.service.Object):
    def __init__(self, bus, index, uuid, flags, service, value=b"", name="",
                 on_notify_change=None):
        self.path = f"{service.path}/char{index}"
        self.uuid = uuid
        self.flags = flags
        self.service = service
        self.descriptors = []
        self.value = bytes(value)
        self.notifying = False
        self.name = name or uuid
        self.on_notify_change = on_notify_change
        super().__init__(bus, self.path)

    def get_path(self):
        return dbus.ObjectPath(self.path)

    def get_properties(self):
        return {CHRC_IFACE: {
            "Service": self.service.get_path(),
            "UUID": self.uuid,
            "Flags": self.flags,
            "Descriptors": dbus.Array(
                [d.get_path() for d in self.descriptors], signature="o"),
        }}

    @dbus.service.method(DBUS_PROP, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface):
        if interface != CHRC_IFACE:
            raise InvalidArgs()
        return self.get_properties()[CHRC_IFACE]

    @dbus.service.method(CHRC_IFACE, in_signature="a{sv}", out_signature="ay")
    def ReadValue(self, options):
        return read_slice(self.value, options)

    @dbus.service.method(CHRC_IFACE, in_signature="aya{sv}")
    def WriteValue(self, value, options):
        self.value = bytes(value)

    @dbus.service.method(CHRC_IFACE)
    def StartNotify(self):
        self.notifying = True
        if self.on_notify_change:
            self.on_notify_change(self)

    @dbus.service.method(CHRC_IFACE)
    def StopNotify(self):
        self.notifying = False
        if self.on_notify_change:
            self.on_notify_change(self)

    @dbus.service.signal(DBUS_PROP, signature="sa{sv}as")
    def PropertiesChanged(self, interface, changed, invalidated):
        pass

    def send(self, value):
        # BlueZ keeps each bonded client's CCC state itself and only notifies
        # subscribed clients, so always emit: after a reconnect the box may
        # not trigger StartNotify on our side again.
        self.value = bytes(value)
        self.PropertiesChanged(
            CHRC_IFACE, {"Value": dbus.Array(self.value, signature="y")}, [])


class Descriptor(dbus.service.Object):
    def __init__(self, bus, index, uuid, chrc, value):
        self.path = f"{chrc.path}/desc{index}"
        self.uuid = uuid
        self.chrc = chrc
        self.value = bytes(value)
        super().__init__(bus, self.path)
        chrc.descriptors.append(self)

    def get_path(self):
        return dbus.ObjectPath(self.path)

    def get_properties(self):
        return {DESC_IFACE: {
            "Characteristic": self.chrc.get_path(),
            "UUID": self.uuid,
            "Flags": ["read"],
        }}

    @dbus.service.method(DBUS_PROP, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface):
        if interface != DESC_IFACE:
            raise InvalidArgs()
        return self.get_properties()[DESC_IFACE]

    @dbus.service.method(DESC_IFACE, in_signature="a{sv}", out_signature="ay")
    def ReadValue(self, options):
        return read_slice(self.value, options)


def build_application(bus, on_notify_change=None):
    """Device Information, Battery and HID services.

    Returns (application, keyboard_report_chrc, consumer_report_chrc).
    """
    app = Application(bus)

    dis = Service(bus, 0, uuid16(0x180A))
    dis.add(Characteristic(bus, 0, uuid16(0x2A29), ["read"], dis, b"onn",
                           "Manufacturer Name"))
    pnp = bytes([0x01]) + PNP_VENDOR_ID.to_bytes(2, "little") \
        + PNP_PRODUCT_ID.to_bytes(2, "little") + (0x0001).to_bytes(2, "little")
    dis.add(Characteristic(bus, 1, uuid16(0x2A50), ["read"], dis, pnp,
                           "PnP ID"))

    bas = Service(bus, 1, uuid16(0x180F))
    bas.add(Characteristic(bus, 0, uuid16(0x2A19), ["read", "notify"], bas,
                           b"\x64", "Battery Level"))

    hid = Service(bus, 2, uuid16(0x1812))
    hid.add(Characteristic(bus, 0, uuid16(0x2A4A), ["read"], hid,
                           bytes([0x11, 0x01, 0x00, 0x02]), "HID Information"))
    # encrypt-read makes the box bond before it can read the report map.
    hid.add(Characteristic(bus, 1, uuid16(0x2A4B), ["encrypt-read"], hid,
                           REPORT_MAP, "Report Map"))
    hid.add(Characteristic(bus, 2, uuid16(0x2A4C), ["write-without-response"],
                           hid, b"\x00", "HID Control Point"))
    hid.add(Characteristic(bus, 3, uuid16(0x2A4E),
                           ["read", "write-without-response"], hid, b"\x01",
                           "Protocol Mode"))
    kbd = hid.add(Characteristic(bus, 4, uuid16(0x2A4D),
                                 ["encrypt-read", "notify"], hid, bytes(8),
                                 "keyboard", on_notify_change))
    Descriptor(bus, 0, uuid16(0x2908), kbd, bytes([KBD_REPORT_ID, 0x01]))
    cons = hid.add(Characteristic(bus, 5, uuid16(0x2A4D),
                                  ["encrypt-read", "notify"], hid, bytes(2),
                                  "consumer", on_notify_change))
    Descriptor(bus, 0, uuid16(0x2908), cons, bytes([CONSUMER_REPORT_ID, 0x01]))

    app.services = [dis, bas, hid]
    return app, kbd, cons


class Advertisement(dbus.service.Object):
    def __init__(self, bus, name, appearance=APPEARANCE_KEYBOARD,
                 on_release=None):
        self.path = ADV_PATH
        self.name = name
        self.appearance = appearance
        self.on_release = on_release
        super().__init__(bus, self.path)

    def props(self):
        return {
            "Type": "peripheral",
            "ServiceUUIDs": dbus.Array([uuid16(0x1812), uuid16(0x180F)],
                                       signature="s"),
            "Appearance": dbus.UInt16(self.appearance),
            "LocalName": dbus.String(self.name),
            "Discoverable": dbus.Boolean(True),
            "MinInterval": dbus.UInt32(30),
            "MaxInterval": dbus.UInt32(50),
        }

    @dbus.service.method(DBUS_PROP, in_signature="s", out_signature="a{sv}")
    def GetAll(self, interface):
        if interface != ADV_IFACE:
            raise InvalidArgs()
        return self.props()

    @dbus.service.method(ADV_IFACE)
    def Release(self):
        if self.on_release:
            self.on_release()


class Agent(dbus.service.Object):
    """Pairing agent: accepts Just Works pairing and only asks for a code
    if the box insists on one. `ui` needs log(msg) and prompt(text)."""

    def __init__(self, bus, ui):
        self.ui = ui
        super().__init__(bus, AGENT_PATH)

    @dbus.service.method(AGENT_IFACE)
    def Release(self):
        pass

    @dbus.service.method(AGENT_IFACE, in_signature="os")
    def AuthorizeService(self, device, uuid):
        pass

    @dbus.service.method(AGENT_IFACE, in_signature="o", out_signature="s")
    def RequestPinCode(self, device):
        return self.ui.prompt("PIN shown on the TV: ")

    @dbus.service.method(AGENT_IFACE, in_signature="o", out_signature="u")
    def RequestPasskey(self, device):
        value = self.ui.prompt("Passkey shown on the TV: ")
        return dbus.UInt32(int(value) if value.isdigit() else 0)

    @dbus.service.method(AGENT_IFACE, in_signature="ouq")
    def DisplayPasskey(self, device, passkey, entered):
        self.ui.log(f"Passkey: {passkey:06d}")

    @dbus.service.method(AGENT_IFACE, in_signature="os")
    def DisplayPinCode(self, device, pincode):
        self.ui.log(f"PIN: {pincode}")

    @dbus.service.method(AGENT_IFACE, in_signature="ou")
    def RequestConfirmation(self, device, passkey):
        self.ui.log(f"Accepted pairing (code {passkey:06d})")

    @dbus.service.method(AGENT_IFACE, in_signature="o")
    def RequestAuthorization(self, device):
        self.ui.log("Accepted pairing request")

    @dbus.service.method(AGENT_IFACE)
    def Cancel(self):
        self.ui.log("Pairing cancelled")
