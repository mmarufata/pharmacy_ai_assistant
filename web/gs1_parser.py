
import re
from datetime import date


class BarcodeError(ValueError):
    pass


def validate_gtin(gtin):

    if not re.fullmatch(r"[0-9]{14}", gtin):
        return False

    total = sum(
        int(digit) * (3 if i % 2 == 0 else 1)
        for i, digit in enumerate(reversed(gtin[:-1]))
    )

    return (10 - total % 10) % 10 == int(gtin[-1])


def parse_gs1_datamatrix(raw):

    if not isinstance(raw, str) or not raw.strip():
        raise BarcodeError("Empty barcode.")

    raw = raw.strip(" \r\n\t")

    if raw.startswith("]d2"):
        raw = raw[3:]

    fields = {}

    def add_field(ai, value):

        if ai not in {"01", "17", "10", "21"}:
            raise BarcodeError("Unsupported GS1 field.")

        if ai in fields:
            raise BarcodeError("Duplicate GS1 field.")

        fields[ai] = value

    # Human-readable format: (01)...(17)...(10)...(21)...
    if raw.startswith("("):

        parts = re.split(r"\(([0-9]{2,4})\)", raw)

        if parts[0] or len(parts) % 2 == 0:
            raise BarcodeError("Invalid GS1 format.")

        for i in range(1, len(parts), 2):
            add_field(parts[i], parts[i + 1])

    # Scanner format with ASCII 29 field separators.
    else:

        pos = 0

        while pos < len(raw):

            ai = raw[pos:pos + 2]
            pos += 2

            if ai in {"01", "17"}:

                length = 14 if ai == "01" else 6
                value = raw[pos:pos + length]

                if len(value) != length:
                    raise BarcodeError("Incomplete field.")

                pos += length

            elif ai in {"10", "21"}:

                end = raw.find("\x1d", pos)

                if end == -1:
                    end = len(raw)

                value = raw[pos:end]
                pos = end + 1

            else:
                raise BarcodeError("Unsupported GS1 field.")

            add_field(ai, value)

    if set(fields) != {"01", "17", "10", "21"}:
        raise BarcodeError("Required GS1 fields are missing.")

    if not validate_gtin(fields["01"]):
        raise BarcodeError("Invalid GTIN check digit.")

    for ai in ["10", "21"]:

        if not re.fullmatch(r"[!-~]{1,20}", fields[ai]):
            raise BarcodeError("Invalid lot or serial number.")

    expiry = fields["17"]

    if not re.fullmatch(r"[0-9]{6}", expiry):
        raise BarcodeError("Invalid expiry format.")

    try:
        expiry_date = date(
            2000 + int(expiry[:2]),
            int(expiry[2:4]),
            int(expiry[4:6])
        )

    except ValueError:
        raise BarcodeError("Unsupported or invalid expiry date.")

    return {
        "gtin": fields["01"],
        "expiry_date": expiry_date.isoformat(),
        "lot_number": fields["10"],
        "serial_number": fields["21"]
    }
