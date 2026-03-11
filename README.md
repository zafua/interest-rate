# Interest Rate Batch Scraper

Bu proje, Hangikredi mevduat sayfasındaki faiz tekliflerini toplu şekilde çeker ve Excel raporu üretir.

## Ne Yapar?

- Belirlenen `amount` ve `maturity` kombinasyonları için veriyi çeker.
- Her kombinasyon için JSON üretir.
- JSON'lardan tek sayfalı (tek sheet) Excel raporu oluşturur.
- Çıktıları tarih bazlı klasörde tutar.

## Üretilen Veri Formatı

Her JSON dosyası sadece aşağıdaki alanları içerir:

```json
[
  {
    "bank_name": "Banka Adı",
    "interest_rate": 42.5
  }
]
```

Dosya adı formatı:

- `amount_maturity.json`  
  Örnek: `100000_32.json`

## Klasör ve Dosya Yapısı

Ana çıktı klasörü:

- `batch_outputs/`

Her çalıştırmada günün tarihiyle klasör açılır:

- `batch_outputs/YYYY-MM-DD/`

Not:

- Aynı tarihe ait klasör varsa batch başlamadan **silinir** ve yeniden oluşturulur.

Excel dosyası varsayılan adı:

- `YYYY-MM-DD-faiz-oranlari.xlsx`

Örnek:

- `batch_outputs/2026-03-11/2026-03-11-faiz-oranlari.xlsx`

## Scriptler

### `crawl_site.py`

Tek bir URL için teklifleri çeker ve JSON yazar.

Örnek:

```bash
python3 crawl_site.py --url "https://www.hangikredi.com/yatirim-araclari/mevduat-faiz-oranlari/hesaplama?amount=100000&currencyType=1&maturity=32" --output /tmp/100000_32.json
```

### `batch_operation.py`

Toplu çağrıları paralel çalıştırır ve tarih klasörüne JSON dosyaları yazar.

Varsayılan kombinasyonlar:

- Amount: `100000, 500000, 1000000, 5000000`
- Maturity: `1, 32`

Örnek:

```bash
python3 batch_operation.py --workers 4
```

Dry-run:

```bash
python3 batch_operation.py --dry-run
```

### `generate_excel.py`

Bir klasördeki JSON'ları okuyup tek sheet'li Excel üretir.

- 1 günlük tablo üstte
- 32 günlük tablo altta

Örnek:

```bash
python3 generate_excel.py --input-dir batch_outputs/2026-03-11 --output batch_outputs/2026-03-11/2026-03-11-faiz-oranlari.xlsx
```

### `create_batch_excel.py`

Uçtan uca akış:

1. Batch'i çalıştırır (tarih klasörünü temizleyip yeniden oluşturur)
2. Aynı klasörden Excel üretir

Örnek:

```bash
python3 create_batch_excel.py
```

## Konsol Çıktıları

Scriptler daha okunabilir loglar üretir:

- `[INFO]` işlem bilgisi
- `[OK]` başarılı adım
- `[WARN]` uyarı
- `[ERR]` hata

Renkli ANSI çıktı kullanılır.
