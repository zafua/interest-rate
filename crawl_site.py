#!/usr/bin/env python3
import argparse
import html
import json
import re
import subprocess
from pathlib import Path
from urllib.error import URLError
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
from urllib.request import Request, urlopen

DEFAULT_URL = (
    "https://www.hangikredi.com/yatirim-araclari/mevduat-faiz-oranlari/"
    "hesaplama?amount=100000&currencyType=1&maturity=1"
)
RESET = "\033[0m"
GREEN = "\033[32m"
BLUE = "\033[34m"
YELLOW = "\033[33m"
PLACEHOLDER_VALUES = {
    "{amount}": "amount_try",
    "{maturity}": "maturity_days",
    "{amount_try}": "amount_try",
    "{maturity_days}": "maturity_days",
}

NEXT_DATA_PATTERN = re.compile(
    r'<script id="__NEXT_DATA__" type="application/json">(?P<data>.*?)</script>',
    re.S,
)

CARD_PATTERN = re.compile(
    r'data-testid="depositcard-list-banks".*?'
    r'<img[^>]*alt="(?P<bank>[^"]+)".*?'
    r'data-test-id="card-data-item"><p[^>]*>(?P<rate>[^<]+)</p>.*?Faiz Oran[ıi].*?'
    r'(?:</div>|<a|\Z)',
    re.S,
)


def parse_rate(value: object) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        return None

    match = re.search(r"\d+(?:[.,]\d+)?", value)
    if not match:
        return None

    try:
        return float(match.group(0).replace(",", "."))
    except ValueError:
        return None


def build_source_url(url: str, amount_try: int | None, maturity_days: int | None) -> str:
    if amount_try is None and maturity_days is None:
        return url
    if amount_try is None or maturity_days is None:
        raise ValueError("`--amount` ve `--maturity` birlikte verilmelidir.")
    if amount_try <= 0 or maturity_days <= 0:
        raise ValueError("`--amount` ve `--maturity` pozitif sayı olmalıdır.")

    rendered = url
    values = {
        "amount_try": str(amount_try),
        "maturity_days": str(maturity_days),
    }
    for placeholder, key in PLACEHOLDER_VALUES.items():
        rendered = rendered.replace(placeholder, values[key])
    if rendered != url:
        return rendered

    slug = f"{amount_try}-tl-{maturity_days}-gunde-ne-kadar-faiz-getirir"
    if "/hesaplama/" in url:
        return re.sub(r"/hesaplama/[^/?#]*", f"/hesaplama/{slug}", url, count=1)

    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    query["amount"] = [str(amount_try)]
    query["maturity"] = [str(maturity_days)]
    return urlunparse(parsed._replace(query=urlencode(query, doseq=True)))


def fetch_html(url: str) -> str:
    user_agent = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0 Safari/537.36"
    )
    request = Request(url, headers={"User-Agent": user_agent})

    try:
        with urlopen(request, timeout=30) as response:
            return response.read().decode("utf-8", errors="replace")
    except URLError:
        try:
            completed = subprocess.run(
                ["curl", "-L", url],
                check=True,
                capture_output=True,
                text=True,
            )
            return completed.stdout
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(
                "Sayfa indirilemedi. Önce `curl -L <url> -o page.html` çalıştırıp "
                "`--html-file page.html` ile tekrar deneyin."
            ) from exc


def extract_next_data(html_text: str) -> dict | None:
    match = NEXT_DATA_PATTERN.search(html_text)
    if not match:
        return None
    try:
        return json.loads(match.group("data"))
    except json.JSONDecodeError:
        return None


def _dedupe_and_append(
    offers: list[dict[str, str | float]],
    seen: set[tuple[str, float]],
    bank_name: str,
    rate: float,
) -> None:
    normalized_name = html.unescape(bank_name).strip()
    if not normalized_name:
        return

    key = (normalized_name.casefold(), round(rate, 4))
    if key in seen:
        return

    seen.add(key)
    offers.append(
        {
            "bank_name": normalized_name,
            "interest_rate": rate,
        }
    )


def _extract_product_lists(next_data: dict) -> list[dict]:
    state = next_data.get("props", {}).get("pageProps", {}).get("initialState", {})
    deposit_state = state.get("deposit", {})

    candidates = [
        deposit_state.get("depositList", {}).get("data", {}),
        deposit_state.get("sortedDepositList", {}),
        deposit_state.get("filteredDepositList", {}),
    ]

    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        products = candidate.get("products")
        other_products = candidate.get("otherProducts")
        if isinstance(products, list):
            merged = list(products)
            if isinstance(other_products, list):
                merged.extend(other_products)
            return merged
    return []


def extract_offers_from_next_data(next_data: dict) -> list[dict[str, str | float]]:
    products = _extract_product_lists(next_data)
    offers: list[dict[str, str | float]] = []
    seen: set[tuple[str, float]] = set()

    for item in products:
        if not isinstance(item, dict):
            continue

        bank_name: str | None = None
        bank_data = item.get("bank")
        if isinstance(bank_data, dict):
            bank_name = bank_data.get("name")
        if not bank_name and isinstance(item.get("redirectBankName"), str):
            bank_name = item.get("redirectBankName")
        if not isinstance(bank_name, str):
            continue

        rate = parse_rate(item.get("interestRate"))
        if rate is None:
            rate = parse_rate(item.get("firstInterestRate"))
        if rate is None:
            continue

        _dedupe_and_append(offers, seen, bank_name, rate)

    return offers


def extract_offers_from_cards(source_html: str) -> list[dict[str, str | float]]:
    offers: list[dict[str, str | float]] = []
    seen: set[tuple[str, float]] = set()

    for match in CARD_PATTERN.finditer(source_html):
        bank_name = match.group("bank")
        rate = parse_rate(match.group("rate"))
        if rate is None:
            continue
        _dedupe_and_append(offers, seen, bank_name, rate)

    return offers


def scrape(url: str, html_file: str | None = None) -> list[dict[str, str | float]]:
    if html_file:
        source_html = Path(html_file).read_text(encoding="utf-8", errors="replace")
    else:
        source_html = fetch_html(url)

    next_data = extract_next_data(source_html)
    if next_data:
        offers = extract_offers_from_next_data(next_data)
        if offers:
            return offers

    return extract_offers_from_cards(source_html)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Hangikredi mevduat sayfasındaki oranları çekip JSON'a yazar."
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help=(
            "Kaynak URL veya URL şablonu. Şablon için {amount}/{maturity} veya "
            "{amount_try}/{maturity_days} placeholder'ları kullanılabilir."
        ),
    )
    parser.add_argument(
        "--amount",
        type=int,
        default=None,
        help="Opsiyonel: URL'e uygulanacak anapara (TL).",
    )
    parser.add_argument(
        "--maturity",
        type=int,
        default=None,
        help="Opsiyonel: URL'e uygulanacak vade (gün).",
    )
    parser.add_argument(
        "--html-file",
        default=None,
        help="Opsiyonel: URL yerine kullanılacak yerel HTML dosyası",
    )
    parser.add_argument(
        "--output",
        default="hangikredi_mevduat_oranlari.json",
        help="Yazılacak JSON dosyası",
    )
    args = parser.parse_args()

    try:
        source_url = build_source_url(args.url, args.amount, args.maturity)
    except ValueError as exc:
        parser.error(str(exc))

    print(f"{BLUE}[INFO]{RESET} Kaynak URL: {source_url}", flush=True)
    offers = scrape(source_url, html_file=args.html_file)
    output_path = Path(args.output)
    output_path.write_text(
        json.dumps(offers, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    if not offers:
        print(f"{YELLOW}[WARN]{RESET} Kayit bulunamadi: {output_path}", flush=True)
        return
    print(f"{GREEN}[OK]{RESET} JSON yazildi: {output_path} ({len(offers)} kayit)", flush=True)


if __name__ == "__main__":
    main()
