
import unittest

from web.gs1_parser import parse_gs1_datamatrix, BarcodeError


GTIN = "12345678901231"
VALID = f"(01){GTIN}(17)281231(10)LOT001(21)SER001"


class GS1ParserTests(unittest.TestCase):

    def test_01_readable_format(self):
        result = parse_gs1_datamatrix(VALID)

        self.assertEqual(result["gtin"], GTIN)
        self.assertEqual(result["expiry_date"], "2028-12-31")
        self.assertEqual(result["lot_number"], "LOT001")
        self.assertEqual(result["serial_number"], "SER001")

    def test_02_scanner_format(self):
        raw = f"]d201{GTIN}1728123110LOT001\x1d21SER001"

        self.assertEqual(
            parse_gs1_datamatrix(raw),
            parse_gs1_datamatrix(VALID)
        )

    def test_03_different_field_order(self):
        raw = f"(21)SER001(10)LOT001(01){GTIN}(17)281231"

        self.assertEqual(
            parse_gs1_datamatrix(raw),
            parse_gs1_datamatrix(VALID)
        )

    def test_04_leading_zero(self):
        raw = "(01)07046261398572(17)281231(10)LOT001(21)SER001"

        self.assertEqual(
            parse_gs1_datamatrix(raw)["gtin"],
            "07046261398572"
        )

    def test_05_invalid_gtin(self):
        with self.assertRaises(BarcodeError):
            parse_gs1_datamatrix(
                VALID.replace(GTIN, "12345678901232")
            )

    def test_06_missing_field(self):
        with self.assertRaises(BarcodeError):
            parse_gs1_datamatrix(
                f"(01){GTIN}(17)281231(10)LOT001"
            )

    def test_07_duplicate_field(self):
        with self.assertRaises(BarcodeError):
            parse_gs1_datamatrix(VALID + "(21)SER002")

    def test_08_invalid_expiry(self):
        with self.assertRaises(BarcodeError):
            parse_gs1_datamatrix(
                VALID.replace("281231", "280231")
            )

    def test_09_missing_separator(self):
        with self.assertRaises(BarcodeError):
            parse_gs1_datamatrix(
                f"01{GTIN}1728123110LOT00121SER001"
            )

    def test_10_oversized_lot(self):
        with self.assertRaises(BarcodeError):
            parse_gs1_datamatrix(
                VALID.replace("LOT001", "A" * 21)
            )

    def test_11_unknown_field(self):
        with self.assertRaises(BarcodeError):
            parse_gs1_datamatrix(VALID + "(99)UNKNOWN")

    def test_12_empty_barcode(self):
        with self.assertRaises(BarcodeError):
            parse_gs1_datamatrix("")


if __name__ == "__main__":
    unittest.main()
