#!/usr/bin/env python3
import argparse
import subprocess
import sys
from datetime import date
from pathlib import Path

RESET = "\033[0m"
BLUE = "\033[34m"
GREEN = "\033[32m"
RED = "\033[31m"


def color(text: str, code: str) -> str:
    return f"{code}{text}{RESET}"


def log_info(message: str) -> None:
    print(f"{color('[INFO]', BLUE)} {message}", flush=True)


def log_ok(message: str) -> None:
    print(f"{color('[OK]', GREEN)} {message}", flush=True)


def log_err(message: str) -> None:
    print(f"{color('[ERR]', RED)} {message}", flush=True)


def has_json_files(path: Path) -> bool:
    return path.exists() and any(path.glob("*.json"))


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Batch JSON verilerini tarih klasorunde uretir, sonra ayni klasorden Excel olusturur."
        )
    )
    parser.add_argument(
        "--input-dir",
        default="batch_outputs",
        help="Tarih klasorlerinin olusturulacagi ana klasor.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help=(
            "Olusturulacak Excel dosya yolu. Verilmezse tarih klasorune "
            "YYYY-MM-DD-faiz-oranlari.xlsx olarak yazilir."
        ),
    )
    parser.add_argument(
        "--batch-script",
        default=str(Path(__file__).with_name("batch_operation.py")),
        help="Cagrilacak batch script yolu.",
    )
    parser.add_argument(
        "--excel-script",
        default=str(Path(__file__).with_name("generate_excel.py")),
        help="Excel olusturan script yolu.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Batch paralel is sayisi. Varsayilan: 4",
    )
    args = parser.parse_args()

    if args.workers <= 0:
        parser.error("--workers 0'dan buyuk olmali")

    root_dir = Path(args.input_dir)
    run_date = date.today().isoformat()
    dated_dir = root_dir / run_date

    batch_script = Path(args.batch_script).resolve()
    excel_script = Path(args.excel_script).resolve()

    if not batch_script.exists():
        parser.error(f"Batch script bulunamadi: {batch_script}")
    if not excel_script.exists():
        parser.error(f"Excel script bulunamadi: {excel_script}")

    log_info(f"Batch baslatiliyor. Tarih klasoru: {dated_dir}")
    batch_cmd = [
        sys.executable,
        str(batch_script),
        "--output-dir",
        str(root_dir),
        "--workers",
        str(args.workers),
    ]
    subprocess.run(batch_cmd, check=True)

    if not has_json_files(dated_dir):
        log_err(f"Batch tamamlandi ama JSON bulunamadi: {dated_dir}")
        sys.exit(1)

    output_path = (
        Path(args.output)
        if args.output
        else dated_dir / f"{run_date}-faiz-oranlari.xlsx"
    )
    log_info(f"Excel olusturuluyor. Kaynak: {dated_dir}")
    excel_cmd = [
        sys.executable,
        str(excel_script),
        "--input-dir",
        str(dated_dir),
        "--output",
        str(output_path),
    ]
    subprocess.run(excel_cmd, check=True)

    log_ok(f"Islem tamamlandi. Excel: {output_path}")


if __name__ == "__main__":
    main()
