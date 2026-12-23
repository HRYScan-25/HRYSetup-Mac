# HRYSetup-Mac

HRYSoftware ekosistemi için **güvenilir, hızlı, şifreli, özel tasarımlı** macOS
paketleme aracı. Python uygulamalarının kaynağını şifreli `.hry` dosyalarına çevirir,
çalışma zamanında özel bir içe-aktarma mekanizmasıyla doğrudan çalıştırır; uygulamayı
imzalı bir `.app` olarak dondurur ve **temalı bir DMG** üretir.

[HRYSetup](https://github.com/HRYScan-25/HRYSetup)'ın (Windows) macOS kardeşidir:
`.hry` biçimi, şifreleme seviyeleri ve çalışma zamanı birebir aynıdır; Windows'taki
kurulum `.exe`'sinin yerini Mac geleneği olan sürükle-bırak DMG alır.

HRYSetup-Mac'in **kendisi açık kaynaktır** (MIT); gücü ve sınırları şeffaftır.
HRYSetup-Mac ile paketlenen uygulamalar ise kapalı kalmaya devam edebilir.

> _(English summary below — bkz. [English](#english).)_

## Ne yapar
- Firma `.py` modülleri → **AES-256-GCM** şifreli `.hry` (editörde anlamsız ikili).
  Her modülün dosya anahtarı ana anahtardan **modül adına bağlı** türetilir
  (HMAC-SHA256); doğrulama verisi (AAD) de ada bağlıdır.
- Ürünün **kendi macOS PyInstaller spec'i** yeniden kullanılır (torch/Metal, GDAL,
  Qt… tam toplanır); firma paketi bytecode arşivine (PYZ) girmez, `.app` içinde
  yalnız `.hry` olarak durur. `multiprocessing` spawn çocukları da `.hry`'den çalışır.
- Her paketlemede **iç-test kapısı**: tüm firma `.hry` modülleri donmuş uygulamada
  içe aktarılır; eksik bağımlılık varsa bozuk DMG üretilmez.
- `.app` sağlığı: kırık simgesel bağ temizliği, yinelenen `libomp` (torch + başka
  tekerlek) tekleme, makineye özel mutlak yol (`/opt/homebrew`, conda) denetimi,
  `.hry`'ler salt-okunur.
- **Kod imzası** içten dışa (ad-hoc ya da Developer ID + hardened runtime) ve
  isteğe bağlı **noter onayı** (`notarytool` + `stapler`).
- **Temalı DMG**: koyu zemin, HRY rozeti, ürün adı/sürümü, vurgu renkli ok,
  `Applications` kısayolu, Retina arka plan, ürün simgeli birim.

## Şifreleme seviyeleri
| Seviye | Anahtar nerede | C derleyici | Güç |
|--------|----------------|-------------|-----|
| **1 — Hızlı** | çalışma kancasında maskeli gömülü | gerekmez | temel |
| **2 — Dengeli** (önerilen) | derlenmiş C kasasında (`anahtar_kasa*.so`) | clang | iyi |
| **3 — En güçlü** | C kasası: üç-maske + **anti-debug** (`sysctl` P_TRACED) | clang | en iyi |

## Önemli kural: aynı Python
`.hry` içindeki bytecode Python sürümüne özeldir. HRYSetup-Mac **ürünün kendi
ortamındaki Python ile** çalıştırılmalıdır (ör. conda ortamı). `--python` verilirse
HRYSetup kendini o yorumlayıcıyla yeniden başlatır; grafik arayüz de paketlemeyi
seçilen Python'da yürütür.

## Kurulum
```bash
xcode-select --install                      # clang (Seviye 2/3)
<ürün-ortamı-python> -m pip install -r requirements.txt
```

## Kullanım
```bash
python3 -m hrysetup                         # grafik arayüz (TR/EN)
python3 -m hrysetup paketle --kaynak <proje> --ad <Ad> --masaustu \
        --python <ürün-ortamı-python> --seviye 2 --tema yesil --dil auto
```
- `--seviye` : `1` | `2` | `3`
- `--tema`   : `yesil` | `kirmizi` | `mavi` — DMG vurgu rengi
- `--dil`    : `auto` (Türkçe + İngilizce) | `tr` | `en` — DMG penceresindeki yönerge
- `--imza`   : `-` (ad-hoc, varsayılan) | `"Developer ID Application: Ad (TAKIM)"`
- `--noter-profil` : `xcrun notarytool store-credentials` ile kaydedilmiş profil adı

Çıktı: `<hedef>/<Ad>_V<sürüm>.dmg` + `cikti/<Ad>/paket_raporu.json` (boyut, sha256).

Ürün tarafında gereken: `*mac*.spec` adlı, `BUNDLE(...)` içeren bir PyInstaller
spec'i (`hookspath=[]`, `runtime_hooks=[]`, `noarchive=` alanlarıyla).

## Gatekeeper hakkında dürüst not
Ad-hoc imzalı bir uygulama tarayıcıdan indirildiğinde macOS "geliştirici
doğrulanamadı" uyarısı verir. Uyarısız açılış için Apple Developer Program
sertifikası (Developer ID) + noter onayı gerekir; HRYSetup-Mac ikisini de
destekler (`--imza`, `--noter-profil`), ama sertifikayı sağlamaz.

## Şifreleme hakkında dürüst not
`.hry` anahtarı dağıtılan uygulamanın içinde olmak zorundadır (program kendini
çalıştırır). Bu yüzden bu, kararlı bir tersine-mühendise karşı **kırılamaz bir
şifreleme değil**, ciddi bir caydırıcı katmandır: kaynağı kopyalayanı ve bytecode'u
decompile edeni kesin durdurur, uzmanı belirgin yavaşlatır. Ayrıntı: `MIMARI.md`.

## Lisans
MIT — bkz. `LICENSE`. (Paketlenen uygulamalar bu lisans kapsamı dışındadır.)

---

## English

**HRYSetup-Mac** is the open-source (MIT) macOS sibling of HRYSetup. It turns a
Python app's source into encrypted `.hry` files (AES-256-GCM, per-module keys,
name-bound AAD), runs them via a custom `sys.meta_path` importer (including
multiprocessing spawn children), freezes the app with the product's **own macOS
PyInstaller spec**, signs it inside-out (ad-hoc or Developer ID with hardened
runtime, optional notarization) and produces a **themed drag-and-drop DMG**.

- **Self-test gate:** every company `.hry` module is imported inside the frozen app;
  a broken DMG is never produced.
- **Bundle hygiene:** broken symlinks removed, duplicate `libomp` (torch + another
  wheel) de-duplicated, machine-specific absolute paths rejected, `.hry` read-only.
- **Encryption levels:** 1 Fast (embedded key), 2 Balanced (compiled C key vault,
  recommended), 3 Strongest (hardened vault + `sysctl` P_TRACED anti-debug).
- **Same-Python rule:** run HRYSetup-Mac with the product environment's Python
  (`--python`), because `.hry` bytecode is Python-version specific.

```bash
python3 -m hrysetup paketle --kaynak <proj> --ad <Name> --masaustu \
        --python <product-env-python> --seviye 2 --dil en --tema yesil
```

**Honesty notes** — ad-hoc signed apps trigger a Gatekeeper warning when downloaded;
a Developer ID certificate + notarization removes it (supported, not provided). The
`.hry` key lives inside the distributed app, so this is a strong deterrent layer,
**not** unbreakable encryption.

License: **MIT** (see `LICENSE`). Apps packaged with HRYSetup-Mac are not covered by it.
