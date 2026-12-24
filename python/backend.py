"""PyOtherSide backend for Card Reader.

Polls nfcd for tags in a background thread while the app is active and
sends events to QML:
  ("state", "off" | "waiting" | "reading" | "error")
  ("result", summary_dict)
  ("failed", message)
"""
import os
import threading
import time
import traceback

import pyotherside
from gi.repository import GLib

import emvread

POLL_S = 0.3

# Sample card for screenshots and UI testing (see DEMO file below). Real BER-TLV
# from a card that no one owns: PAN 4000 0000 0000 0002 is the published VISA
# test number, the name is TESTCARD. Nothing here is anyone's card.
DEMO_TLV = ("5A0840000000000000024F08A0000000031010019F120A56697361204465626974"
            "5F240234125F200854455354434152445F280202469F420209789F360200079F1701"
            "035F340400001200")
DEMO_LOG = {0x9A: bytes.fromhex("250115"), 0x9F02: bytes.fromhex("1234"),
            0x5F2A: bytes.fromhex("0978"), 0x9F4E: b"BOOKSHOP"}


def demo_dir():
    return os.path.join(os.environ.get("XDG_DATA_HOME") or
                        os.path.join(os.path.expanduser("~/.local/share")),
                        "harbour-cardreader", "harbour-cardreader")


def demo_mode():
    return bool(os.environ.get("CARDREADER_DEMO")) or os.path.exists(
        os.path.join(demo_dir(), "DEMO"))


def demo_info():
    tags = {}
    for tag, value in emvread.walk(emvread.parse_tlv(bytes.fromhex(DEMO_TLV))):
        tags.setdefault(tag, value)
    return {"apps": [], "tags": tags, "log": [DEMO_LOG]}


class Backend:
    def __init__(self):
        self.nfc = None
        self.active = True
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.thread = None
        self.last_tag = None
        self.state = None

    def start(self):
        if demo_mode():
            self._set_state("reading")
            pyotherside.send("result", emvread.summarize(demo_info()))
            self._set_state("waiting")
            return
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def set_active(self, active):
        self.active = bool(active)

    def reset(self):
        """Forget the last tag so a card still in the field is read again."""
        self.last_tag = None

    def enable_nfc(self):
        """Try to switch NFC on. Returns an error string, or "" on success."""
        try:
            self._nfc().call("/", emvread.IF_SETTINGS, "SetEnabled",
                             GLib.Variant("(b)", (True,)))
            return ""
        except GLib.Error as e:
            return e.message

    # ---------------------------------------------------------------- internals

    def _nfc(self):
        if self.nfc is None:
            self.nfc = emvread.Nfc()
        return self.nfc

    def _set_state(self, state):
        if state != self.state:
            self.state = state
            pyotherside.send("state", state)

    def _run(self):
        while not self.stop.is_set():
            if self.active:
                try:
                    self._poll()
                except GLib.Error:
                    self.nfc = None
                    self._set_state("error")
                    time.sleep(2)
                except Exception as e:
                    # Any other bug: report it and keep polling instead of
                    # letting the thread die silently.
                    traceback.print_exc()
                    pyotherside.send("failed", "Internal error: %s" % e)
                    self._set_state("waiting")
            time.sleep(POLL_S)

    def _poll(self):
        nfc = self._nfc()
        if nfc.enabled() is False:
            self.last_tag = None
            self._set_state("off")
            return
        adapter = nfc.adapter()
        tags = nfc.call(adapter, emvread.IF_ADAPTER, "GetTags", reply="(ao)")[0]
        if not tags:
            self.last_tag = None
            self._set_state("waiting")
            return
        path = tags[0]
        if path == self.last_tag:
            return
        self.last_tag = path
        try:
            ifaces = nfc.call(path, emvread.IF_TAG, "GetInterfaces",
                              reply="(as)")[0]
        except GLib.Error:
            # The tag left the field between GetTags and now; not an nfcd
            # failure, so try again on the next poll.
            self.last_tag = None
            return
        if emvread.IF_ISODEP not in ifaces:
            pyotherside.send("failed", "That is not a bank card.")
            return
        self._set_state("reading")
        acquired = False
        try:
            try:
                nfc.call(path, emvread.IF_TAG, "Acquire",
                         GLib.Variant("(b)", (True,)))
                acquired = True
            except GLib.Error:
                pass
            info = emvread.read_card(emvread.Card(nfc, path))
            pyotherside.send("result", emvread.summarize(info))
        except emvread.CardError as e:
            pyotherside.send("failed", str(e))
        finally:
            if acquired:
                try:
                    nfc.call(path, emvread.IF_TAG, "Release")
                except GLib.Error:
                    pass
            self._set_state("waiting")


backend = Backend()
