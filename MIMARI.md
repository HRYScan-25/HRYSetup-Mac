# HRYSetup-Mac — Mimari

HRYSetup'ın (Windows) macOS uyarlaması. Amaç aynı: ürün kurulduğunda uygulama
paketinin içinde firmanın kaynak kodu (`.py`/`.pyc`) açıkta kalmasın — modüller
şifreli `.hry` dosyalarına dönüşür, uygulama onları doğrudan çalıştırır.

Kurallar: her şey Türkçe (kod/yorum/arayüz/belge); "ölç, iddia etme"; modal
diyalog yok; çok çekirdekli + ilerlemeli.

## Boru hattı

```
Proje ─► [ürünün macOS spec'i + yama] ─► PyInstaller ─► X.app ─► [.hry şifrele]
           hookspath += firma kancası       (BUNDLE)          Resources/<pkg>/*.hry
           runtime_hooks += .hry kancası                       .py/.pyc silinir
           module_collection_mode={pkg:'py'}
      ─► [iç-test] ─► [temizlik + imza] ─► [temalı DMG] ─► (noter onayı)
```

| Modül | Görev |
|---|---|
| `cekirdek/sifre.py` | `.hry` v2 biçimi (Windows ile aynı): `HRY1`+sürüm+bayrak+nonce+AES-256-GCM; modül anahtarı `HMAC-SHA256(master,"hry:<ad>")`, AAD ada bağlı |
| `cekirdek/derle.py` | `.py` → bytecode → `.hry` (gerçek yol gömülmez) |
| `paketle/bagimlilik.py` | firma kaynağının AST ile tüm dış importları → `hiddenimports` |
| `paketle/kasa_derle.py` | Seviye 2/3 anahtar kasası → clang ile `anahtar_kasa*.so` |
| `paketle/donuklastirici.py` | spec yaması, `.hry` çalışma kancası (`sys.meta_path`), PyInstaller |
| `paketle/surec.py` | `.app` içinde firma ağacı (`Frameworks/<pkg>` → `Resources/<pkg>`), şifreleme, doğrulama, iç-test |
| `paketle/dmg.py` | kırık bağ, libomp tekleme, mutlak yol, salt-okunur, imza, DMG, noter |
| `paketle/ortam.py` | hangi Python: ürün ortamı (`--python`), donmuş HRYSetup → `HRY_PYTHON`/`python3` |
| `arayuz/` | PySide6 paketleyici (TR/EN); paketlemeyi ürün Python'unda alt süreçte yürütür |

## Windows'tan farklar
- **Çıktı:** kurulum `.exe` (tkinter kurucu, UAC, kayıt defteri) yerine imzalı `.app`
  + DMG. Mac'te kurulum = sürükle-bırak; kaldırma = Çöp Sepeti.
- **Firma ağacının yeri:** `_internal/<pkg>` yerine `Contents/Resources/<pkg>`
  (`Contents/Frameworks/<pkg>` bağlantısı; `sys._MEIPASS` = `Frameworks`). Böylece
  `.hry`'ler kod imzasında kaynak olarak mühürlenir.
- **Anahtar kasası:** `.pyd` (MSVC) yerine `.so` (clang). Seviye 3 anti-debug:
  `IsDebuggerPresent` yerine `sysctl(KERN_PROC_PID)` → `P_TRACED` (Apple QA1361).
- **Aynı-Python kuralı:** Windows'ta tek Python 3.12 vardı; Mac'te ürünler farklı
  conda ortamlarında (ör. HRY3D: Python 3.11) yaşar. `.hry` bytecode'u o sürümde
  derlenmezse açılmaz → HRYSetup ürün Python'uyla çalışır (`--python`).
- **Paket sağlığı:** torch + pycolmap gibi iki tekerlek ayrı `libomp.dylib` taşır;
  aynı süreçte ikisi = `OMP: Error #15` çökmesi ve `codesign` `.dylibs`'i paket sanıp
  düşer → ikinci kopya kaldırılır (wheel `@rpath` ile torch'unkini bulur).

## İmza ve Gatekeeper
- Varsayılan **ad-hoc** imza (`codesign -s -`): her Mach-O içten dışa, sonra `.app`;
  `codesign --verify --strict` geçmeli.
- `--imza "Developer ID Application: …"` → hardened runtime + zaman damgası +
  yetkiler (`allow-unsigned-executable-memory`, `allow-jit`,
  `disable-library-validation` — PyInstaller/torch için gerekli). DMG de imzalanır.
- `--noter-profil` → `notarytool submit --wait` + `stapler staple`.
- **Dürüst not:** Developer ID sertifikası olmadan tarayıcıdan inen uygulama için
  uyarısız yol yoktur (bu HRYSetup'ın değil, sertifika sahipliğinin konusu).

## Ölçüm (2026-12-24, Apple M1 Max, HRY3D 1.1.3)
- 118 firma modülü → `.hry` (kaynak 1730 KB → 1387 KB); salt şifreleme 622 ms.
- İç-test: 118/0 (eksik bağımlılık yok). `.app` içinde firma tarafı 0 `.py`/`.pyc`;
  PYZ'de (6433 modül) `hry3d.*` yok.
- 518 Mach-O ad-hoc imzalandı, `codesign --verify --strict` geçti; 16 kırık bağ
  silindi; pycolmap `.dylibs` libomp kopyası kaldırıldı; mutlak yol yok.
- Paketlenmiş uygulamanın öz-denetimi (Metal/MPS, pycolmap, torch, GDAL, süreç
  havuzu — spawn çocukları `.hry`'den) 17/17 OK; DMG'den GUI açıldı.
- DMG 370 MB (UDZO, dmgbuild; 1.1.2'nin elle üretilen DMG'si 427 MB'tı).

## Dürüstlük notu — şifreleme ne kadar korur?
`.hry`'yi çözecek anahtar dağıtılan uygulamanın içinde olmak zorunda (program
kendini çalıştırıyor). Bu sınır tüm yerel koruma araçları için aynıdır (PyArmor,
Nuitka, Cython). Kesin durdurur: paketi açıp kaynağı kopyalayanı, bytecode'u
decompile etmeye çalışanı. Yavaşlatır: çalışma anını izleyen uzmanı (Seviye 3
anti-debug ile daha da). Kıramaz: anahtarı ayıklayan kararlı uzmanı. Kazanç,
uğraşı birkaç mertebe artırmaktır.
