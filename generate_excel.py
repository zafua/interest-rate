#!/usr/bin/env python3
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from xml.sax.saxutils import escape as xml_escape


FILE_NAME_PATTERNS = [
    re.compile(r"(?P<amount>\d+)_(?P<maturity>\d+)$"),
    re.compile(r"(?P<amount>\d+)tl_(?P<maturity>\d+)gun"),
]
RATE_PATTERN = re.compile(r"\d+(?:[.,]\d+)?")
RESET = "\033[0m"
GREEN = "\033[32m"
BLUE = "\033[34m"


def excel_column_name(index: int) -> str:
    if index <= 0:
        raise ValueError("Kolon index'i 1 veya daha buyuk olmali.")
    name = []
    while index > 0:
        index, remainder = divmod(index - 1, 26)
        name.append(chr(65 + remainder))
    return "".join(reversed(name))


def cell_ref(row: int, col: int) -> str:
    return f"{excel_column_name(col)}{row}"


def inline_string_cell(ref: str, value: str) -> str:
    text = xml_escape(value)
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def number_cell(ref: str, value: int | float) -> str:
    return f"<c r=\"{ref}\"><v>{value}</v></c>"


def format_percent(rate: float) -> str:
    if float(rate).is_integer():
        return f"%{int(rate)}"
    normalized = f"{rate:.2f}".rstrip("0").rstrip(".")
    return f"%{normalized}"


def parse_rate(value: object) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        return None
    match = RATE_PATTERN.search(value)
    if not match:
        return None
    try:
        return float(match.group(0).replace(",", "."))
    except ValueError:
        return None


def get_amount_and_maturity(path: Path, payload: object) -> tuple[int | None, int | None]:
    if isinstance(payload, dict):
        query = payload.get("query", {})
        if isinstance(query, dict):
            amount = query.get("amount_try")
            maturity = query.get("maturity_days")
            if isinstance(amount, int) and isinstance(maturity, int):
                return amount, maturity

    for pattern in FILE_NAME_PATTERNS:
        match = pattern.search(path.stem)
        if match:
            return int(match.group("amount")), int(match.group("maturity"))
    return None, None


def get_offers(payload: object) -> list[dict]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        offers = payload.get("offers", [])
        if isinstance(offers, list):
            return [item for item in offers if isinstance(item, dict)]
    return []


def collect_data(input_dir: Path) -> tuple[dict[int, dict[str, dict[int, float]]], dict[int, set[int]]]:
    by_maturity: dict[int, dict[str, dict[int, float]]] = defaultdict(lambda: defaultdict(dict))
    maturity_amounts: dict[int, set[int]] = defaultdict(set)

    json_files = sorted(input_dir.glob("*.json"))
    if not json_files:
        raise FileNotFoundError(f"JSON dosyasi bulunamadi: {input_dir}")

    for json_path in json_files:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        amount, maturity = get_amount_and_maturity(json_path, payload)
        if amount is None or maturity is None:
            continue

        offers = get_offers(payload)
        if not offers:
            continue

        maturity_amounts[maturity].add(amount)
        for offer in offers:
            bank = offer.get("bank_name") or offer.get("bank")
            if not isinstance(bank, str) or not bank.strip():
                continue

            rate = parse_rate(offer.get("interest_rate"))
            if rate is None:
                rate = parse_rate(offer.get("interest_rate_percent"))
            if rate is None:
                continue

            # Ayni banka-tutar-vade icin birden fazla urun varsa en yuksek oran saklanir.
            bank_name = bank.strip()
            existing = by_maturity[maturity][bank_name].get(amount)
            if existing is None or float(rate) > existing:
                by_maturity[maturity][bank_name][amount] = float(rate)

    if not by_maturity:
        raise ValueError("Islenecek gecerli teklif verisi bulunamadi.")

    return by_maturity, maturity_amounts


def build_sheet_xml(
    banks_to_rates: dict[str, dict[int, float]],
    amounts: list[int],
    start_row: int = 1,
    title: str | None = None,
) -> tuple[str, int]:
    rows = []
    current_row = start_row

    if title:
        rows.append(
            f'<row r="{current_row}">{inline_string_cell(cell_ref(current_row, 1), title)}</row>'
        )
        current_row += 1

    header_cells = [inline_string_cell(cell_ref(current_row, 1), "Banka")]
    for col_idx, amount in enumerate(amounts, start=2):
        header_cells.append(number_cell(cell_ref(current_row, col_idx), amount))
    rows.append(f'<row r="{current_row}">{"".join(header_cells)}</row>')
    current_row += 1

    sorted_banks = sorted(banks_to_rates.keys(), key=lambda value: value.casefold())
    for bank in sorted_banks:
        row_cells = [inline_string_cell(cell_ref(current_row, 1), bank)]
        for col_idx, amount in enumerate(amounts, start=2):
            rate = banks_to_rates[bank].get(amount)
            if rate is None:
                continue
            row_cells.append(
                inline_string_cell(cell_ref(current_row, col_idx), format_percent(rate))
            )
        rows.append(f'<row r="{current_row}">{"".join(row_cells)}</row>')
        current_row += 1

    return "".join(rows), current_row


def build_combined_sheet_xml(
    by_maturity: dict[int, dict[str, dict[int, float]]],
    maturity_amounts: dict[int, set[int]],
) -> str:
    all_rows: list[str] = []
    current_row = 1
    maturities = sorted(by_maturity.keys())

    for idx, maturity in enumerate(maturities):
        if idx > 0:
            # Sections are separated by one empty row for readability.
            current_row += 1
        section_rows, next_row = build_sheet_xml(
            by_maturity[maturity],
            sorted(maturity_amounts[maturity]),
            start_row=current_row,
            title=f"{maturity} gun",
        )
        all_rows.append(section_rows)
        current_row = next_row

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(all_rows)}</sheetData>"
        "</worksheet>"
    )


def sanitize_sheet_name(name: str, used_names: set[str]) -> str:
    cleaned = re.sub(r"[:\\\\/?*\\[\\]]", "-", name).strip()
    if not cleaned:
        cleaned = "Sheet"
    cleaned = cleaned[:31]

    if cleaned not in used_names:
        used_names.add(cleaned)
        return cleaned

    base = cleaned[:28]
    counter = 1
    while True:
        candidate = f"{base}_{counter}"
        if candidate not in used_names:
            used_names.add(candidate)
            return candidate
        counter += 1


def build_workbook_xml(sheet_names: list[str]) -> str:
    sheets_xml = []
    for idx, name in enumerate(sheet_names, start=1):
        escaped_name = xml_escape(name, {'"': "&quot;"})
        sheets_xml.append(
            f'<sheet name="{escaped_name}" sheetId="{idx}" r:id="rId{idx}"/>'
        )

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{''.join(sheets_xml)}</sheets>"
        "</workbook>"
    )


def build_workbook_rels_xml(sheet_count: int) -> str:
    rels = []
    for idx in range(1, sheet_count + 1):
        rels.append(
            f'<Relationship Id="rId{idx}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{idx}.xml"/>'
        )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{''.join(rels)}"
        "</Relationships>"
    )


def build_content_types_xml(sheet_count: int) -> str:
    overrides = [
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    ]
    for idx in range(1, sheet_count + 1):
        overrides.append(
            f'<Override PartName="/xl/worksheets/sheet{idx}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )

    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f"{''.join(overrides)}"
        "</Types>"
    )


def write_workbook(output_path: Path, sheets: list[tuple[str, str]]) -> None:
    workbook_xml = build_workbook_xml([sheet_name for sheet_name, _ in sheets])
    workbook_rels_xml = build_workbook_rels_xml(len(sheets))
    content_types_xml = build_content_types_xml(len(sheets))
    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output_path, "w", compression=ZIP_DEFLATED) as workbook:
        workbook.writestr("[Content_Types].xml", content_types_xml)
        workbook.writestr("_rels/.rels", root_rels_xml)
        workbook.writestr("xl/workbook.xml", workbook_xml)
        workbook.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml)
        for idx, (_, sheet_xml) in enumerate(sheets, start=1):
            workbook.writestr(f"xl/worksheets/sheet{idx}.xml", sheet_xml)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "batch_outputs klasorundeki JSON verilerinden vade bazli Excel olusturur."
        )
    )
    parser.add_argument(
        "--input-dir",
        default="batch_outputs",
        help="JSON dosyalarinin bulundugu klasor.",
    )
    parser.add_argument(
        "--output",
        default="batch_outputs/mevduat_faiz_tablosu.xlsx",
        help="Olusturulacak Excel dosya yolu.",
    )
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    output_path = Path(args.output)

    by_maturity, maturity_amounts = collect_data(input_dir)

    sheet_xml = build_combined_sheet_xml(by_maturity, maturity_amounts)
    sheets = [("Tum Vadeler", sheet_xml)]

    write_workbook(output_path, sheets)
    print(f"{BLUE}[INFO]{RESET} Islenen vade bolumu: {len(by_maturity)}", flush=True)
    print(f"{GREEN}[OK]{RESET} Excel dosyasi olusturuldu: {output_path}", flush=True)


if __name__ == "__main__":
    main()
