"""Test doubles for the unit tests (not shipped in the RPM).

install() puts minimal fake `gi.repository` (Gio, GLib) and `pyotherside`
modules into sys.modules so emvread and backend import on any machine,
without PyGObject, PyOtherSide, nfcd or NFC hardware. FakeNfc and
FakeCard stand in for nfcd's D-Bus API and a contactless card.
"""
import sys
import types


class GLibError(Exception):
    def __init__(self, message=""):
        super().__init__(message)
        self.message = message


class Variant:
    def __init__(self, fmt, value):
        self.fmt, self.value = fmt, value

    def unpack(self):
        return self.value


def install():
    if getattr(sys.modules.get("gi.repository"), "IS_FAKE", False):
        return
    glib = types.SimpleNamespace(
        Error=GLibError,
        Variant=Variant,
        VariantType=types.SimpleNamespace(new=lambda s: s),
        MainLoop=object,
        idle_add=lambda fn, *a: fn(*a),
    )
    gio = types.SimpleNamespace(
        BusType=types.SimpleNamespace(SYSTEM=1),
        DBusCallFlags=types.SimpleNamespace(NONE=0),
        DBusSignalFlags=types.SimpleNamespace(NONE=0),
        bus_get_sync=lambda *a: None,
    )
    repo = types.ModuleType("gi.repository")
    repo.IS_FAKE = True
    repo.GLib, repo.Gio = glib, gio
    gi = types.ModuleType("gi")
    gi.repository = repo
    sys.modules["gi"] = gi
    sys.modules["gi.repository"] = repo

    pyotherside = types.ModuleType("pyotherside")
    pyotherside.sent = []
    pyotherside.send = lambda *args: pyotherside.sent.append(args)
    sys.modules["pyotherside"] = pyotherside


def tlv(tag, value):
    """Encode one BER-TLV (tag given as hex string, value as bytes)."""
    n = len(value)
    if n < 0x80:
        length = bytes([n])
    elif n <= 0xFF:
        length = bytes([0x81, n])
    else:
        length = bytes([0x82, n >> 8, n & 0xFF])
    return bytes.fromhex(tag) + length + value


class FakeCard:
    """A card that answers APDUs from a handler table.

    responses maps (ins, p1, p2) -> (data, sw1, sw2) or a callable taking
    the command data and returning that tuple. Anything else is 6A82.
    """

    def __init__(self, responses):
        self.responses = responses
        self.apdus = []

    def transmit(self, cla, ins, p1, p2, data, le):
        self.apdus.append((cla, ins, p1, p2, bytes(data), le))
        r = self.responses.get((ins, p1, p2))
        if r is None and ins == 0xA4:
            r = self.responses.get((ins, bytes(data)))
        if callable(r):
            r = r(bytes(data))
        return r if r is not None else (b"", 0x6A, 0x82)


class FakeNfc:
    """Stands in for emvread.Nfc: answers the nfcd D-Bus calls used."""

    def __init__(self, card=None, enabled=True, tags=("/nfc0/tag0",),
                 interfaces=("org.sailfishos.nfc.IsoDep",)):
        self.card = card
        self.is_enabled = enabled
        self.tags = list(tags)
        self.interfaces = list(interfaces)
        self.debug = False
        self.calls = []
        self.fail = {}          # method name -> GLibError to raise

    def enabled(self):
        return self.is_enabled

    def adapter(self):
        return "/nfc0"

    def call(self, path, iface, method, args=None, reply=None, timeout=None):
        self.calls.append(method)
        if method in self.fail:
            raise self.fail[method]
        if method == "GetTags":
            return (self.tags,)
        if method == "GetInterfaces":
            return (self.interfaces,)
        if method == "Transmit":
            return self.card.transmit(*args.unpack())
        return None


VISA_AID = bytes.fromhex("A0000000031010")
# Public VISA test number; not anyone's card.
TEST_PAN = "4111111111111111"


def sample_card_responses():
    """APDU answers of a sample Visa card with a two-entry transaction log."""
    ppse = tlv("6F", tlv("84", b"2PAY.SYS.DDF01") + tlv("A5", tlv("BF0C", tlv(
        "61", tlv("4F", VISA_AID) + tlv("50", b"VISA") + tlv("87", b"\x01")))))
    fci = tlv("6F", tlv("84", VISA_AID) + tlv("A5", (
        tlv("50", b"VISA DEBIT") +
        tlv("9F38", bytes.fromhex("9F66049F02069F37045F2A02")) +
        tlv("BF0C", tlv("9F4D", bytes([11, 3]))))))
    gpo = tlv("77", tlv("82", b"\x20\x00") + tlv("94", bytes.fromhex("08010100")))
    record = tlv("70", (
        tlv("5A", bytes.fromhex(TEST_PAN)) +
        tlv("5F24", bytes.fromhex("301231")) +
        tlv("5F25", bytes.fromhex("250101")) +
        tlv("5F20", b"TESTCARD/VISA") +
        tlv("5F28", bytes.fromhex("0246")) +
        tlv("9F42", bytes.fromhex("0978")) +
        tlv("5F34", b"\x01")))
    return {
        (0xA4, b"2PAY.SYS.DDF01"): (ppse, 0x90, 0x00),
        (0xA4, VISA_AID): (fci, 0x90, 0x00),
        (0xA8, 0x00, 0x00): (gpo, 0x90, 0x00),
        (0xB2, 1, (1 << 3) | 4): (record, 0x90, 0x00),
        (0xCA, 0x9F, 0x36): (tlv("9F36", b"\x00\x11"), 0x90, 0x00),
        (0xCA, 0x9F, 0x17): (b"", 0x6A, 0x88),
        (0xCA, 0x9F, 0x4F): (tlv("9F4F", bytes.fromhex("9A039F02065F2A029F4E05")),
                             0x90, 0x00),
        (0xB2, 1, (11 << 3) | 4): (bytes.fromhex("250115000000001234097853484F5031"),
                                   0x90, 0x00),
        (0xB2, 2, (11 << 3) | 4): (bytes.fromhex("251201000000000500075253484F5032"),
                                   0x90, 0x00),
    }
