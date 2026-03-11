#!/usr/bin/env python3
import argparse
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path

from crawl_site import DEFAULT_URL, build_source_url

DEFAULT_AMOUNTS = [100000, 500000, 1000000, 5000000]
DEFAULT_MATURITIES = [1, 32]

RESET = "\033[0m"
BLUE = "\033[34m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
BOLD = "\033[1m"


def color(text: str, code: str) -> str:
    return f"{code}{text}{RESET}"


def log_info(message: str) -> None:
    print(f"{color('[INFO]', BLUE)} {message}", flush=True)


def log_ok(message: str) -> None:
    print(f"{color('[OK]', GREEN)} {message}", flush=True)


def log_warn(message: str) -> None:
    print(f"{color('[WARN]', YELLOW)} {message}", flush=True)


def log_err(message: str) -> None:
    print(f"{color('[ERR]', RED)} {message}", flush=True)


def parse_int_list(value: str) -> list[int]:
    items = [item.strip() for item in value.split(",") if item.strip()]
    if not items:
        raise argparse.ArgumentTypeError("Liste bos olamaz.")

    parsed: list[int] = []
    for item in items:
        if not item.isdigit():
            raise argparse.ArgumentTypeError(
                f"Gecersiz sayi: '{item}'. Virgulle ayrilmis pozitif tam sayilar bekleniyor."
            )
        number = int(item)
        if number <= 0:
            raise argparse.ArgumentTypeError("Tum degerler pozitif olmali.")
        parsed.append(number)
    return parsed


def parse_positive_int(value: str) -> int:
    if not value.isdigit():
        raise argparse.ArgumentTypeError("Pozitif bir tam sayi bekleniyor.")
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError("Deger 0'dan buyuk olmali.")
    return parsed


def run_command(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        check=True,
        capture_output=True,
        text=True,
    )


def prepare_dated_output_dir(output_root: Path, run_date: str, dry_run: bool) -> Path:
    dated_dir = output_root / run_date
    if dry_run:
        log_info(f"Dry-run: '{dated_dir}' klasoru silinip yeniden olusturulacak.")
        return dated_dir

    if dated_dir.exists():
        log_warn(f"Mevcut klasor siliniyor: {dated_dir}")
        shutil.rmtree(dated_dir)

    dated_dir.mkdir(parents=True, exist_ok=True)
    log_ok(f"Cikti klasoru hazirlandi: {dated_dir}")
    return dated_dir


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Belirlenen tutar/vade kombinasyonlari icin URL'i degistirerek "
            "crawl_site.py scriptini tekrarli calistirir."
        )
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help="Baz kaynak URL veya URL sablonu.",
    )
    parser.add_argument(
        "--fetch-script",
        default=str(Path(__file__).with_name("crawl_site.py")),
        help="Cagrilacak fetch script yolu.",
    )
    parser.add_argument(
        "--output-dir",
        default="batch_outputs",
        help="Tarih klasorlerinin olusturulacagi ana klasor.",
    )
    parser.add_argument(
        "--amounts",
        type=parse_int_list,
        default=DEFAULT_AMOUNTS,
        help="Virgulle ayrilmis tutarlar. Varsayilan: 100000,500000,1000000,5000000",
    )
    parser.add_argument(
        "--maturities",
        type=parse_int_list,
        default=DEFAULT_MATURITIES,
        help="Virgulle ayrilmis vadeler (gun). Varsayilan: 1,32",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Komutlari calistirmadan sadece ekrana yazar.",
    )
    parser.add_argument(
        "--workers",
        type=parse_positive_int,
        default=4,
        help="Paralel calisacak is sayisi. Varsayilan: 4",
    )
    args = parser.parse_args()

    fetch_script = Path(args.fetch_script).resolve()
    if not fetch_script.exists():
        parser.error(f"Fetch script bulunamadi: {fetch_script}")

    output_root = Path(args.output_dir)
    run_date = date.today().isoformat()
    dated_output_dir = prepare_dated_output_dir(output_root, run_date, args.dry_run)

    jobs: list[tuple[int, int, int, str, list[str], Path]] = []
    total_runs = 0
    for amount in args.amounts:
        for maturity in args.maturities:
            total_runs += 1
            resolved_url = build_source_url(args.url, amount, maturity)
            output_file = dated_output_dir / f"{amount}_{maturity}.json"
            cmd = [
                sys.executable,
                str(fetch_script),
                "--url",
                resolved_url,
                "--output",
                str(output_file),
            ]
            jobs.append((total_runs, amount, maturity, resolved_url, cmd, output_file))

    log_info(
        f"Batch hazir. Tarih klasoru={dated_output_dir} | Toplam kombinasyon={total_runs}"
    )
    for index, amount, maturity, resolved_url, cmd, output_file in jobs:
        print(
            f"{color(f'[{index}]', BOLD)} amount={amount} maturity={maturity} "
            f"url={resolved_url} -> {output_file.name}"
        )
        print(" ", " ".join(cmd))

    if args.dry_run:
        log_ok(f"Dry-run tamamlandi. Toplam kombinasyon: {total_runs}")
        return

    worker_count = min(args.workers, total_runs) if total_runs > 0 else 1
    log_info(f"Paralel calisma basladi. workers={worker_count}")

    failures: list[tuple[int, int, int, str]] = []
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        future_to_job = {
            executor.submit(run_command, cmd): (index, amount, maturity)
            for index, amount, maturity, _, cmd, _ in jobs
        }
        for future in as_completed(future_to_job):
            index, amount, maturity = future_to_job[future]
            try:
                completed = future.result()
                log_ok(f"[{index}] amount={amount} maturity={maturity} tamamlandi")
                stdout = completed.stdout.strip()
                if stdout:
                    print(stdout)
            except subprocess.CalledProcessError as exc:
                stderr = (exc.stderr or "").strip()
                failures.append((index, amount, maturity, stderr))
                log_err(f"[{index}] amount={amount} maturity={maturity} basarisiz")
                if stderr:
                    print(stderr)

    if failures:
        log_err(f"Hata olustu. Basarisiz kombinasyon sayisi: {len(failures)}")
        sys.exit(1)

    log_ok(f"Tum kombinasyonlar tamamlandi. JSON klasoru: {dated_output_dir}")


if __name__ == "__main__":
    main()
