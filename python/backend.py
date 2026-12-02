"""PyOtherSide backend for Card Reader.

Polls nfcd for tags in a background thread while the app is active and
sends events to QML:
  ("state", "off" | "waiting" | "reading" | "error")
  ("result", summary_dict)
  ("failed", message)
"""
import threading
import time
import traceback

import pyotherside
from gi.repository import GLib

import emvread

POLL_S = 0.3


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
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()

    def set_active(self, active):
        self.active = bool(active)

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
        ifaces = nfc.call(path, emvread.IF_TAG, "GetInterfaces", reply="(as)")[0]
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
