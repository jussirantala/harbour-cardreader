"""Unit tests for the PyOtherSide backend: demo mode and the poll loop.

Run from the repo root: python3 -m unittest discover -s python
"""
import os
import tempfile
import unittest
from unittest import mock

import fakes
fakes.install()

import backend  # noqa: E402
import emvread  # noqa: E402
import pyotherside  # noqa: E402  (the fake from fakes.install)
from fakes import FakeCard, FakeNfc  # noqa: E402


class DemoModeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = {"XDG_DATA_HOME": self.tmp.name}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("CARDREADER_DEMO", None)
        del pyotherside.sent[:]

    def test_off_by_default(self):
        self.assertFalse(backend.demo_mode())

    def test_env_variable(self):
        os.environ["CARDREADER_DEMO"] = "1"
        self.assertTrue(backend.demo_mode())

    def test_demo_file(self):
        os.makedirs(backend.demo_dir())
        open(os.path.join(backend.demo_dir(), "DEMO"), "w").close()
        self.assertEqual(backend.demo_dir(), os.path.join(
            self.tmp.name, "harbour-cardreader", "harbour-cardreader"))
        self.assertTrue(backend.demo_mode())

    def test_demo_card_uses_public_test_values(self):
        s = emvread.summarize(backend.demo_info())
        self.assertEqual(s["pan"], "4000 0000 0000 0002")
        self.assertTrue(s["pan_valid"])
        fields = dict(s["fields"])
        self.assertEqual(fields["Name"], "TESTCARD")
        self.assertEqual(fields["Brand"], "Visa")
        self.assertEqual(fields["Expires"], "12/34")
        self.assertEqual(s["log"][0]["merchant"], "BOOKSHOP")
        self.assertEqual(s["log"][0]["amount"], "12.34")

    def test_start_in_demo_mode_sends_sample_without_nfc(self):
        os.environ["CARDREADER_DEMO"] = "1"
        b = backend.Backend()
        b.start()
        self.assertIsNone(b.thread)
        self.assertIsNone(b.nfc)
        kinds = [e[0] for e in pyotherside.sent]
        self.assertEqual(kinds, ["state", "result", "state"])
        self.assertEqual(pyotherside.sent[1][1]["pan"], "4000 0000 0000 0002")
        self.assertEqual(pyotherside.sent[-1], ("state", "waiting"))


class PollTest(unittest.TestCase):
    def setUp(self):
        del pyotherside.sent[:]
        self.b = backend.Backend()

    def poll(self, nfc):
        self.b.nfc = nfc
        self.b._poll()
        return pyotherside.sent

    def test_nfc_off(self):
        self.assertEqual(self.poll(FakeNfc(enabled=False)), [("state", "off")])

    def test_no_tag_waits(self):
        self.assertEqual(self.poll(FakeNfc(tags=())), [("state", "waiting")])

    def test_not_a_bank_card(self):
        sent = self.poll(FakeNfc(interfaces=("org.sailfishos.nfc.Tag",)))
        self.assertEqual(sent, [("failed", "That is not a bank card.")])

    def test_tag_gone_before_get_interfaces(self):
        nfc = FakeNfc()
        nfc.fail["GetInterfaces"] = fakes.GLibError("no such object")
        self.assertEqual(self.poll(nfc), [])
        self.assertIsNone(self.b.last_tag)
        self.assertIs(self.b.nfc, nfc)          # nfcd connection kept

    def test_reset_makes_a_present_card_readable_again(self):
        nfc = FakeNfc(FakeCard(fakes.sample_card_responses()))
        self.poll(nfc)
        del pyotherside.sent[:]
        self.assertEqual(self.poll(nfc), [])    # same tag: not read twice
        self.b.reset()
        self.assertEqual(self.poll(nfc)[0], ("state", "reading"))

    def test_reads_card_once_and_releases_it(self):
        nfc = FakeNfc(FakeCard(fakes.sample_card_responses()))
        sent = self.poll(nfc)
        self.assertEqual(sent[0], ("state", "reading"))
        self.assertEqual(sent[1][0], "result")
        self.assertEqual(sent[1][1]["pan"], "4111 1111 1111 1111")
        self.assertEqual(sent[2], ("state", "waiting"))
        self.assertIn("Acquire", nfc.calls)
        self.assertEqual(nfc.calls[-1], "Release")
        del sent[:]
        self.b._poll()                           # same tag still present
        self.assertEqual(pyotherside.sent, [])

    def test_card_error_reported_and_back_to_waiting(self):
        nfc = FakeNfc(FakeCard({}))
        sent = self.poll(nfc)
        self.assertEqual(sent[0], ("state", "reading"))
        self.assertEqual(sent[1][0], "failed")
        self.assertIn("no payment application", sent[1][1])
        self.assertEqual(sent[2], ("state", "waiting"))
        self.assertEqual(nfc.calls[-1], "Release")

    def test_acquire_failure_still_reads(self):
        nfc = FakeNfc(FakeCard(fakes.sample_card_responses()))
        nfc.fail["Acquire"] = fakes.GLibError("not supported")
        sent = self.poll(nfc)
        self.assertEqual(sent[1][0], "result")
        self.assertNotIn("Release", nfc.calls)


class EnableNfcTest(unittest.TestCase):
    def test_success(self):
        b = backend.Backend()
        b.nfc = FakeNfc()
        self.assertEqual(b.enable_nfc(), "")
        self.assertIn("SetEnabled", b.nfc.calls)

    def test_error_message_returned(self):
        b = backend.Backend()
        b.nfc = FakeNfc()
        b.nfc.fail["SetEnabled"] = fakes.GLibError("access denied")
        self.assertEqual(b.enable_nfc(), "access denied")


if __name__ == "__main__":
    unittest.main()
