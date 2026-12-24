"""Unit tests for emvread: BER-TLV, DOLs, APDU handling, EMV flow, output.

Run from the repo root: python3 -m unittest discover -s python
"""
import unittest

import fakes
fakes.install()

import emvread  # noqa: E402
from fakes import FakeCard, FakeNfc, TEST_PAN, VISA_AID, tlv  # noqa: E402


class ParseTlvTest(unittest.TestCase):
    def test_primitive(self):
        self.assertEqual(emvread.parse_tlv(bytes.fromhex("5A024000")),
                         [(0x5A, b"\x40\x00", None)])

    def test_two_byte_tag(self):
        tlvs = emvread.parse_tlv(bytes.fromhex("9F360200079F170103"))
        self.assertEqual([(t, v) for t, v, _ in tlvs],
                         [(0x9F36, b"\x00\x07"), (0x9F17, b"\x03")])

    def test_three_byte_tag(self):
        tlvs = emvread.parse_tlv(bytes.fromhex("DF810101AA"))
        self.assertEqual(tlvs[0][:2], (0xDF8101, b"\xAA"))

    def test_constructed_children(self):
        data = tlv("70", tlv("5A", b"\x12") + tlv("A5", tlv("50", b"AB")))
        tlvs = emvread.parse_tlv(data)
        self.assertEqual(tlvs[0][0], 0x70)
        self.assertEqual(emvread.find(tlvs, 0x50), b"AB")
        self.assertEqual([t for t, _ in emvread.walk(tlvs)],
                         [0x70, 0x5A, 0xA5, 0x50])

    def test_long_form_lengths(self):
        value = bytes(range(200))
        self.assertEqual(emvread.parse_tlv(tlv("50", value))[0][1], value)
        value = bytes(300)
        self.assertEqual(emvread.parse_tlv(tlv("50", value))[0][1], value)

    def test_padding_skipped(self):
        tlvs = emvread.parse_tlv(b"\x00\xFF" + tlv("50", b"X") + b"\x00\x00")
        self.assertEqual([(t, v) for t, v, _ in tlvs], [(0x50, b"X")])

    def test_truncated_input_does_not_raise(self):
        for data in (b"\x9F", b"\x5A", b"\x5A\x08\x40", b"\x5A\x82\x01",
                     b"\x70\x05\x5A\x08"):
            emvread.parse_tlv(data)

    def test_find_missing(self):
        self.assertIsNone(emvread.find(emvread.parse_tlv(b""), 0x5A))


class DolTest(unittest.TestCase):
    PDOL = bytes.fromhex("9F66049F02069F37045F2A02")

    def test_parse_dol(self):
        self.assertEqual(emvread.parse_dol(self.PDOL),
                         [(0x9F66, 4), (0x9F02, 6), (0x9F37, 4), (0x5F2A, 2)])

    def test_parse_dol_truncated(self):
        self.assertEqual(emvread.parse_dol(bytes.fromhex("9F6604 9F02")),
                         [(0x9F66, 4)])

    def test_build_dol_data_pads_truncates_and_zero_fills(self):
        values = {0x9F66: b"\xF0\x20\x40\x00\xFF", 0x5F2A: b"\x09"}
        data = emvread.build_dol_data(self.PDOL, values)
        self.assertEqual(len(data), 16)
        self.assertEqual(data[:4], b"\xF0\x20\x40\x00")        # truncated
        self.assertEqual(data[4:14], bytes(10))                 # missing tags
        self.assertEqual(data[14:], b"\x09\x00")                # padded

    def test_terminal_data_fills_pdol_exactly(self):
        dol = bytes.fromhex("9F6604 9F0206 9F0306 9F1A02 5F2A02 9505 9A03 9F2103"
                            " 9C01 9F3704 9F3501 9F3303 9F4005 9F0902")
        expected = sum(length for _, length in emvread.parse_dol(dol))
        values = emvread.terminal_data()
        for tag, length in emvread.parse_dol(dol):
            self.assertEqual(len(values[tag]), length, hex(tag))
        self.assertEqual(len(emvread.build_dol_data(dol, values)), expected)

    def test_gpo_command_data(self):
        self.assertEqual(emvread.gpo_command_data(b""), b"\x83\x00")
        self.assertEqual(emvread.gpo_command_data(b"\x01\x02"),
                         b"\x83\x02\x01\x02")
        long_ = bytes(200)
        self.assertEqual(emvread.gpo_command_data(long_),
                         b"\x83\x81\xC8" + long_)
        self.assertEqual(len(emvread.gpo_command_data(bytes(252))), 255)
        with self.assertRaises(emvread.CardError):
            emvread.gpo_command_data(bytes(253))


class CardTransmitTest(unittest.TestCase):
    def test_get_response_is_appended(self):
        card = FakeCard({(0xB2, 1, 0x0C): (b"\x01", 0x61, 0x02),
                         (0xC0, 0, 0): (b"\x02\x03", 0x90, 0x00)})
        c = emvread.Card(FakeNfc(card), "/tag")
        self.assertEqual(c.read_record(1, 1), b"\x01\x02\x03")
        self.assertEqual(card.apdus[-1][5], 2)               # Le from SW2

    def test_wrong_le_retried_with_exact_le(self):
        answers = iter([(b"", 0x6C, 0x10), (b"OK", 0x90, 0x00)])
        card = FakeCard({(0xB2, 1, 0x0C): lambda data: next(answers)})
        c = emvread.Card(FakeNfc(card), "/tag")
        self.assertEqual(c.read_record(1, 1), b"OK")
        self.assertEqual([a[5] for a in card.apdus], [256, 0x10])

    def test_endless_retry_raises_card_error(self):
        card = FakeCard({(0xB2, 1, 0x0C): (b"", 0x6C, 0x10)})
        c = emvread.Card(FakeNfc(card), "/tag")
        with self.assertRaises(emvread.CardError):
            c.read_record(1, 1)

    def test_dbus_error_becomes_card_error(self):
        nfc = FakeNfc(FakeCard({}))
        nfc.fail["Transmit"] = fakes.GLibError("tag gone")
        with self.assertRaises(emvread.CardError) as cm:
            emvread.Card(nfc, "/tag").select(VISA_AID)
        self.assertIn("tag gone", str(cm.exception))

    def test_error_status_returns_none(self):
        c = emvread.Card(FakeNfc(FakeCard({})), "/tag")
        self.assertIsNone(c.select(VISA_AID))

    def test_read_record_out_of_range_not_sent(self):
        card = FakeCard({})
        c = emvread.Card(FakeNfc(card), "/tag")
        for sfi, rec in ((0, 1), (31, 1), (255, 1), (1, 0), (1, 256)):
            self.assertIsNone(c.read_record(sfi, rec))
        self.assertEqual(card.apdus, [])

    def test_get_data(self):
        card = FakeCard({(0xCA, 0x9F, 0x36): (tlv("9F36", b"\x00\x05"), 0x90, 0)})
        c = emvread.Card(FakeNfc(card), "/tag")
        self.assertEqual(c.get_data(0x9F36), b"\x00\x05")
        self.assertEqual(card.apdus[0][0], 0x80)
        self.assertIsNone(c.get_data(0x9F17))


class ReadCardTest(unittest.TestCase):
    def read(self, responses):
        card = FakeCard(responses)
        return emvread.read_card(emvread.Card(FakeNfc(card), "/tag")), card

    def test_full_read(self):
        info, card = self.read(fakes.sample_card_responses())
        self.assertEqual(info["apps"], [("A0000000031010", "VISA")])
        self.assertEqual(info["tags"][0x5A], bytes.fromhex(TEST_PAN))
        self.assertEqual(info["tags"][0x9F36], b"\x00\x11")
        self.assertNotIn(0x9F17, info["tags"])
        self.assertEqual(len(info["log"]), 2)
        self.assertEqual(info["log"][0][0x9F4E], b"SHOP1")
        gpo = [a for a in card.apdus if a[1] == 0xA8][0]
        self.assertEqual(gpo[4][:2], b"\x83\x10")          # 16 bytes of PDOL
        self.assertEqual(gpo[4][2 + 4:2 + 10], bytes(6))    # amount zero

    def test_gpo_format_1(self):
        r = fakes.sample_card_responses()
        r[(0xA8, 0, 0)] = (tlv("80", bytes.fromhex("2000" "08010100")), 0x90, 0)
        info, _ = self.read(r)
        self.assertEqual(info["tags"][0x82], b"\x20\x00")
        self.assertEqual(info["tags"][0x5A], bytes.fromhex(TEST_PAN))

    def test_no_ppse_falls_back_to_known_aids(self):
        r = fakes.sample_card_responses()
        del r[(0xA4, b"2PAY.SYS.DDF01")]
        info, _ = self.read(r)
        self.assertEqual(info["apps"], [("A0000000031010", "Visa")])

    def test_no_application_raises(self):
        with self.assertRaises(emvread.CardError):
            self.read({})

    def test_application_select_refused_raises(self):
        r = fakes.sample_card_responses()
        # PPSE lists the app, but selecting it fails.
        r[(0xA4, VISA_AID)] = (b"", 0x6A, 0x82)
        with self.assertRaises(emvread.CardError):
            self.read(r)

    def test_bad_log_sfi_is_ignored(self):
        r = fakes.sample_card_responses()
        fci = tlv("6F", tlv("84", VISA_AID) + tlv("A5", tlv("BF0C", tlv(
            "9F4D", bytes([0xFF, 5])))))
        r[(0xA4, VISA_AID)] = (fci, 0x90, 0x00)
        info, _ = self.read(r)
        self.assertEqual(info["log"], [])

    def test_gpo_failure_probes_records(self):
        r = fakes.sample_card_responses()
        r[(0xA8, 0, 0)] = (b"", 0x69, 0x85)
        info, _ = self.read(r)
        self.assertEqual(info["tags"][0x5A], bytes.fromhex(TEST_PAN))


class FormattingTest(unittest.TestCase):
    def test_luhn(self):
        for pan in ("4111111111111111", "4000000000000002", "5555555555554444",
                    "378282246310005"):
            self.assertTrue(emvread.luhn_ok(pan), pan)
        self.assertFalse(emvread.luhn_ok("4111111111111112"))
        self.assertFalse(emvread.luhn_ok("41111111111111A1"))
        self.assertFalse(emvread.luhn_ok(""))

    def test_mask_and_group(self):
        self.assertEqual(emvread.mask(TEST_PAN), "411111******1111")
        self.assertEqual(emvread.mask("1234567890"), "1234567890")
        self.assertEqual(emvread.group(TEST_PAN), "4111 1111 1111 1111")
        self.assertEqual(emvread.group("378282246310005"), "3782 8224 6310 005")

    def test_brand(self):
        self.assertEqual(emvread.brand("", "A0000000043060"), "Maestro")
        self.assertEqual(emvread.brand("", "A000000003101001"), "Visa")
        self.assertEqual(emvread.brand("5555555555554444", ""), "Mastercard")
        self.assertEqual(emvread.brand("2221000000000009", ""), "Mastercard")
        self.assertEqual(emvread.brand("378282246310005", ""), "American Express")
        self.assertEqual(emvread.brand("9999", ""), "unknown")
        self.assertEqual(emvread.brand("", ""), "unknown")

    def test_num_and_bcd(self):
        self.assertEqual(emvread.num(b"\x09\x78"), 978)
        self.assertIsNone(emvread.num(b"\xAB"))
        self.assertIsNone(emvread.num(b""))
        self.assertEqual(emvread.bcd(None), "")


class SummarizeTest(unittest.TestCase):
    def sample(self):
        card = FakeCard(fakes.sample_card_responses())
        return emvread.read_card(emvread.Card(FakeNfc(card), "/tag"))

    def test_sample_card(self):
        s = emvread.summarize(self.sample())
        self.assertEqual(s["pan"], "4111 1111 1111 1111")
        self.assertEqual(s["pan_masked"], "4111 11** **** 1111")
        self.assertTrue(s["pan_valid"])
        fields = dict(s["fields"])
        self.assertEqual(fields["Brand"], "Visa")
        self.assertEqual(fields["Application"], "VISA DEBIT")
        self.assertEqual(fields["Expires"], "12/30")
        self.assertEqual(fields["Valid from"], "01/25")
        self.assertEqual(fields["Name"], "TESTCARD/VISA")
        self.assertEqual(fields["Issuer country"], "Finland")
        self.assertEqual(fields["Currency"], "EUR")
        self.assertEqual(fields["Transaction counter"], "17")
        self.assertEqual(fields["Sequence number"], "01")
        self.assertEqual(fields["AID"], "A0000000031010")
        self.assertNotIn("PIN tries left", fields)
        self.assertEqual(s["log"], [
            {"date": "2025-01-15", "amount": "12.34", "currency": "EUR",
             "merchant": "SHOP1"},
            {"date": "2025-12-01", "amount": "5.00", "currency": "SEK",
             "merchant": "SHOP2"}])

    def test_amount_uses_the_currency_exponent(self):
        self.assertEqual(emvread.format_amount(1234, 392), "1234")
        self.assertEqual(emvread.format_amount(1234, 978), "12.34")
        self.assertEqual(emvread.format_amount(1234, None), "12.34")

    def test_other_application_label_cannot_start_rich_text(self):
        info = {"apps": [("A0000000031010", "VISA"), ("A0000000032010", "<b>X")],
                "log": [], "tags": {}}
        fields = emvread.summarize(info)["fields"]
        self.assertIn(["Other application", "\ufffdb>X A0000000032010"], fields)

    def test_card_text_cannot_start_rich_text(self):
        self.assertEqual(emvread.ascii_(b"<b>x"), "\ufffdb>x")

    def test_fields_never_contain_full_number(self):
        s = emvread.summarize(self.sample())
        for label, value in s["fields"]:
            self.assertNotIn(TEST_PAN, value.replace(" ", ""), label)

    def test_track2_fallback(self):
        info = {"apps": [], "log": [], "tags": {
            0x57: bytes.fromhex("4000000000000002D34122010000000000000F")}}
        s = emvread.summarize(info)
        self.assertEqual(s["pan"], "4000 0000 0000 0002")
        self.assertEqual(dict(s["fields"])["Expires"], "12/34")

    def test_empty_card(self):
        s = emvread.summarize({"apps": [], "log": [], "tags": {}})
        self.assertEqual(s["pan"], "")
        self.assertFalse(s["pan_valid"])
        self.assertEqual(dict(s["fields"])["Brand"], "unknown")

    def test_malformed_values_are_dropped_not_raised(self):
        info = {"apps": [("A0000000031010", "VISA"), ("A0000000032010", "")],
                "log": [{0x9A: b"\x25", 0x5F2A: b"\x09\x99"}],
                "tags": {0x57: bytes.fromhex("4000D3"),
                         0x5F25: b"\x25",
                         0x5A: bytes.fromhex("41111111AB11FFFF"),
                         0x5F28: b"\x09\x99", 0x9F42: b"\xAA\xAA"}}
        s = emvread.summarize(info)
        fields = dict(s["fields"])
        self.assertNotIn("Expires", fields)
        self.assertNotIn("Valid from", fields)
        self.assertNotIn("Currency", fields)
        self.assertEqual(fields["Issuer country"], "999")
        self.assertFalse(s["pan_valid"])
        self.assertEqual(fields["Other application"], "A0000000032010")
        self.assertEqual(s["log"], [{"date": "", "amount": "",
                                     "currency": "999", "merchant": ""}])

    def test_blank_name_hidden(self):
        info = {"apps": [], "log": [], "tags": {0x5F20: b" /"}}
        self.assertNotIn("Name", dict(emvread.summarize(info)["fields"]))


if __name__ == "__main__":
    unittest.main()
