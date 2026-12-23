"""Faz 2 (macOS) — `.app` temizliği, kod imzası, (isteğe bağlı) noter onayı ve temalı DMG.

Windows sürümündeki kurulum `.exe`'sinin macOS karşılığı: Mac'te gelenek "sürükle-bırak"
DMG'dir. Üretilen DMG açıldığında koyu zeminli, HRY rozetli, vurgu renkli bir pencere
görünür; ürün simgesi ve ``Applications`` kısayolu yan yanadır, aradaki ok kullanıcıya
"sürükle" der.

Sıra (her adım ölçülür, günlüğe yazılır):
  1. kırık simgesel bağları sil (dışlanan paketlerin artığı; imza mührünü bozar),
  2. yinelenen libomp: torch'un ``libomp.dylib``'i varken başka bir tekerleğin
     ``.dylibs`` klasöründeki ikinci kopya kaldırılır (aynı süreçte iki OpenMP =
     ``OMP: Error #15`` çökmesi; ayrıca ``codesign`` ``.dylibs``'i paket sanıp düşer),
  3. makineye özel mutlak yol denetimi (``/opt/homebrew``, conda) — varsa DUR,
  4. firma ``.hry`` dosyaları salt-okunur,
  5. imza: içten dışa her Mach-O, sonra ``.app`` (``-`` = ad-hoc; Developer ID
     verilirse hardened runtime + zaman damgası + yetkiler),
  6. DMG (arka plan + simge yerleşimi; ``dmgbuild`` yoksa düz DMG),
  7. (Developer ID + noter profili verilmişse) ``notarytool submit --wait`` + ``stapler``.

Dürüst not: Ad-hoc imzalı bir uygulama tarayıcıdan indirildiğinde Gatekeeper
"geliştirici doğrulanamadı" uyarısı verir. Uyarısız açılış için Apple Developer ID
sertifikası + noter onayı gerekir (``--imza "Developer ID Application: …"`` +
``--noter-profil <profil>``) — bu HRYSetup'ın değil, sertifika sahipliğinin konusudur.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import ortam

YAYINCI = "HRYSoftware"
_ROZET = Path(__file__).resolve().parent.parent / "varliklar" / "hry_rozet.png"

# Kurulum arayüzüyle (Windows) aynı renkler.
ZEMIN = (15, 30, 46)
METIN = (232, 238, 245)
SOLUK = (159, 182, 204)
VURGULAR = {
    "yesil": (26, 160, 83),
    "kirmizi": (227, 10, 23),
    "mavi": (37, 99, 235),
}

# DMG penceresi (nokta). Simge merkezleri dmgbuild'e verilir.
PEN_GEN, PEN_YUK = 660, 420
SIMGE_BOY = 128
APP_XY = (170, 215)
APPS_XY = (490, 215)

METINLER = {
    "tr": "Kurmak için {ad} simgesini Applications klasörüne sürükleyin",
    "en": "To install, drag {ad} to the Applications folder",
}

_MACHO = {b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xfe\xed\xfa\xcf",
          b"\xfe\xed\xfa\xce", b"\xbe\xba\xfe\xca"}

_YETKILER = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>com.apple.security.cs.allow-unsigned-executable-memory</key><true/>
    <key>com.apple.security.cs.allow-jit</key><true/>
    <key>com.apple.security.cs.disable-library-validation</key><true/>
</dict>
</plist>
"""


def _calistir(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


# --------------------------------------------------------------------------- temizlik

def kirik_baglari_sil(app: Path) -> int:
    n = 0
    for kok, dizinler, dosyalar in os.walk(app / "Contents"):
        for ad in dizinler + dosyalar:
            p = Path(kok) / ad
            if p.is_symlink() and not p.exists():
                p.unlink()
                n += 1
    return n


def libomp_tekle(app: Path) -> list[str]:
    """torch'un libomp'u varken tekerleklerin ``.dylibs`` içindeki libomp kopyalarını kaldırır.

    Yalnız İÇİNDE YALNIZ libomp.dylib olan ``.dylibs`` klasörleri silinir; o
    tekerlek libomp'u ``@rpath`` ile ister ve ``Frameworks/libomp.dylib`` (torch'unkine
    bağlı) bulunur. torch yoksa hiçbir şeye dokunulmaz.
    """
    c = app / "Contents"
    if not any(c.rglob("torch/lib/libomp.dylib")):
        return []
    silinen = []
    for d in list(c.rglob(".dylibs")):
        if d.is_dir() and not d.is_symlink():
            icerik = [x.name for x in d.iterdir()]
            if icerik and all(x == "libomp.dylib" for x in icerik):
                shutil.rmtree(d)
                silinen.append(str(d.relative_to(app)))
    return silinen


def _macho_mu(p: Path) -> bool:
    try:
        with open(p, "rb") as f:
            return f.read(4) in _MACHO
    except OSError:
        return False


def macho_dosyalar(app: Path) -> list[Path]:
    sonuc = []
    for kok, _d, dosyalar in os.walk(app / "Contents"):
        for ad in dosyalar:
            p = Path(kok) / ad
            if not p.is_symlink() and p.is_file() and _macho_mu(p):
                sonuc.append(p)
    return sonuc


def mutlak_yol_denetle(dosyalar: list[Path]) -> list[str]:
    """Paketi başka Mac'te kıracak, bu makineye özel bağlantı yollarını bulur."""
    yasak = ("/opt/homebrew/", "/usr/local/opt/", "/usr/local/Cellar/", "miniforge",
             "miniconda", "anaconda")
    bulunan: set[str] = set()

    def bak(p: Path):
        r = _calistir(["otool", "-L", str(p)])
        for satir in r.stdout.splitlines()[1:]:
            yol = satir.strip().split(" (")[0]
            if any(y in yol for y in yasak):
                bulunan.add(f"{p.name}: {yol}")

    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as h:
        list(h.map(bak, dosyalar))
    return sorted(bulunan)


def hry_salt_okunur(app: Path, paketler: list[str]) -> int:
    n = 0
    for pkg in paketler:
        kok = (app / "Contents" / "Frameworks" / pkg).resolve()
        if not kok.exists():
            continue
        for p in kok.rglob("*.hry"):
            p.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            n += 1
    return n


# --------------------------------------------------------------------------- imza

def imzala(app: Path, imza: str, is_kok: Path) -> int:
    """İçten dışa imza. ``imza='-'`` ad-hoc; aksi halde Developer ID kimliği."""
    gunluk = is_kok / "imza.log"
    adhoc = imza == "-"
    ek = [] if adhoc else ["--options", "runtime", "--timestamp"]
    yetki = is_kok / "yetkiler.plist"
    if not adhoc:
        yetki.write_text(_YETKILER, encoding="utf-8")
    dosyalar = macho_dosyalar(app)
    hatalar: list[str] = []

    def tek(p: Path):
        cmd = ["codesign", "--force", "-s", imza, *ek]
        if not adhoc and os.access(p, os.X_OK) and p.suffix not in (".so", ".dylib"):
            cmd += ["--entitlements", str(yetki)]
        r = _calistir(cmd + [str(p)])
        if r.returncode != 0:
            hatalar.append(f"{p}: {r.stderr.strip()}")

    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as h:
        list(h.map(tek, dosyalar))
    cmd = ["codesign", "--force", "-s", imza, *ek]
    if not adhoc:
        cmd += ["--entitlements", str(yetki)]
    r = _calistir(cmd + [str(app)])
    gunluk.write_text("\n".join(hatalar + [r.stdout, r.stderr]), encoding="utf-8")
    if r.returncode != 0:
        raise RuntimeError(f"uygulama imzalanamadı: {r.stderr.strip()[-600:]}")
    d = _calistir(["codesign", "--verify", "--strict", str(app)])
    if d.returncode != 0:
        raise RuntimeError(f"imza doğrulanamadı: {d.stderr.strip()[-600:]}")
    return len(dosyalar)


# --------------------------------------------------------------------------- arka plan

def _font(boy: int, kalin: bool = False):
    from PIL import ImageFont
    for yol, indeks in (("/System/Library/Fonts/HelveticaNeue.ttc", 1 if kalin else 0),
                        ("/System/Library/Fonts/Helvetica.ttc", 1 if kalin else 0),
                        ("/Library/Fonts/Arial Unicode.ttf", 0)):
        try:
            return ImageFont.truetype(yol, boy, index=indeks)
        except Exception:
            continue
    return ImageFont.load_default()


def arkaplan_uret(hedef_dizin: Path, *, ad: str, surum: str, dil: str, tema: str) -> Path | None:
    """DMG arka planı (1× + 2× Retina → tek TIFF). PIL yoksa None."""
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return None
    vurgu = VURGULAR.get(tema, VURGULAR["yesil"])
    satirlar = ([METINLER[dil]] if dil in METINLER else [METINLER["tr"], METINLER["en"]])
    hedef_dizin.mkdir(parents=True, exist_ok=True)
    pngler = []
    for olcek in (1, 2):
        W, H = PEN_GEN * olcek, PEN_YUK * olcek
        im = Image.new("RGBA", (W, H), ZEMIN + (255,))
        if _ROZET.exists():
            rozet = Image.open(_ROZET).convert("RGBA")
            buyuk = rozet.copy()
            buyuk.thumbnail((300 * olcek, 300 * olcek), Image.LANCZOS)
            buyuk.putalpha(buyuk.getchannel("A").point(lambda v: int(v * 0.10)))
            im.alpha_composite(buyuk, ((W - buyuk.width) // 2, (H - buyuk.height) // 2 + 20 * olcek))
            amblem = rozet.copy()
            amblem.thumbnail((54 * olcek, 54 * olcek), Image.LANCZOS)
            im.alpha_composite(amblem, (W - amblem.width - 22 * olcek, 18 * olcek))
        c = ImageDraw.Draw(im)
        c.text((30 * olcek, 26 * olcek), ad, font=_font(28 * olcek, True), fill=METIN)
        c.text((30 * olcek, 62 * olcek), f"{surum}  ·  {YAYINCI}", font=_font(14 * olcek), fill=SOLUK)
        c.rectangle([30 * olcek, 88 * olcek, 110 * olcek, 91 * olcek], fill=vurgu)
        # ok: uygulama → Applications
        y = APP_XY[1] * olcek
        x0 = (APP_XY[0] + SIMGE_BOY // 2 + 22) * olcek
        x1 = (APPS_XY[0] - SIMGE_BOY // 2 - 22) * olcek
        k = 5 * olcek
        c.rectangle([x0, y - k // 2, x1 - 16 * olcek, y + k // 2], fill=vurgu)
        c.polygon([(x1, y), (x1 - 20 * olcek, y - 13 * olcek), (x1 - 20 * olcek, y + 13 * olcek)], fill=vurgu)
        f = _font(14 * olcek)
        for i, s in enumerate(satirlar):
            s = s.format(ad=ad)
            gen = c.textlength(s, font=f)
            c.text(((W - gen) / 2, (340 + i * 22) * olcek), s, font=f, fill=SOLUK)
        p = hedef_dizin / (f"arkaplan@{olcek}x.png" if olcek > 1 else "arkaplan.png")
        im.convert("RGB").save(p, "PNG", dpi=(72 * olcek, 72 * olcek))
        pngler.append(p)
    tiff = hedef_dizin / "arkaplan.tiff"
    r = _calistir(["tiffutil", "-cathidpicheck", str(pngler[0]), str(pngler[1]), "-out", str(tiff)])
    return tiff if r.returncode == 0 and tiff.exists() else pngler[0]


# --------------------------------------------------------------------------- DMG

def _dmgbuild_var() -> bool:
    r = _calistir([*ortam.python_argv(), "-c", "import dmgbuild"], env=ortam.alt_surec_ortam())
    return r.returncode == 0


def _dmg_dmgbuild(app: Path, dmg: Path, *, cilt: str, arkaplan: Path | None,
                  simge: Path | None, is_kok: Path) -> None:
    ayar = {
        "format": "UDZO",
        "compression_level": 9,
        "files": [str(app)],
        "symlinks": {"Applications": "/Applications"},
        "icon_locations": {app.name: list(APP_XY), "Applications": list(APPS_XY)},
        "window_rect": [[200, 140], [PEN_GEN, PEN_YUK]],
        "icon_size": SIMGE_BOY,
        "text_size": 13,
        "show_status_bar": False,
        "show_tab_view": False,
        "show_toolbar": False,
        "show_pathbar": False,
        "show_sidebar": False,
        "default_view": "icon-view",
        "show_icon_preview": False,
        "include_icon_view_settings": True,
    }
    if arkaplan:
        ayar["background"] = str(arkaplan)
    if simge and simge.suffix == ".icns":
        ayar["icon"] = str(simge)
    ayar_dosya = is_kok / "dmg_ayar.py"
    ayar_dosya.write_text("".join(f"{k} = {v!r}\n" for k, v in ayar.items()), encoding="utf-8")
    r = _calistir([*ortam.python_argv(), "-m", "dmgbuild", "-s", str(ayar_dosya), cilt, str(dmg)],
                  env=ortam.alt_surec_ortam())
    (is_kok / "dmg.log").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode != 0:
        raise RuntimeError(f"DMG üretilemedi (dmgbuild): {r.stderr.strip()[-600:]}")


def _dmg_duz(app: Path, dmg: Path, *, cilt: str) -> None:
    sahne = Path(tempfile.mkdtemp(prefix="hrysetup_dmg_"))
    try:
        subprocess.run(["ditto", str(app), str(sahne / app.name)], check=True)
        (sahne / "Applications").symlink_to("/Applications")
        r = _calistir(["hdiutil", "create", "-volname", cilt, "-srcfolder", str(sahne),
                       "-ov", "-format", "UDZO", str(dmg)])
        if r.returncode != 0:
            raise RuntimeError(f"DMG üretilemedi (hdiutil): {r.stderr.strip()}")
    finally:
        shutil.rmtree(sahne, ignore_errors=True)


def noter_onayi(dmg: Path, profil: str, is_kok: Path) -> None:
    r = _calistir(["xcrun", "notarytool", "submit", str(dmg), "--keychain-profile", profil, "--wait"])
    (is_kok / "noter.log").write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode != 0 or "status: Accepted" not in r.stdout:
        raise RuntimeError(f"noter onayı başarısız (ayrıntı: {is_kok / 'noter.log'})")
    s = _calistir(["xcrun", "stapler", "staple", str(dmg)])
    if s.returncode != 0:
        raise RuntimeError(f"stapler başarısız: {s.stderr.strip()}")


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for parca in iter(lambda: f.read(1 << 22), b""):
            h.update(parca)
    return h.hexdigest()


def dmg_uret(*, app: Path, ad: str, surum: str, hedef: Path, is_kok: Path,
             paketler: list[str], urun_ikon: Path | None = None, dil: str = "auto",
             tema: str = "yesil", imza: str = "-", noter_profil: str | None = None) -> Path:
    t0 = time.time()
    n = kirik_baglari_sil(app)
    print(f"  kırık bağ      : {n} silindi")
    silinen = libomp_tekle(app)
    print(f"  libomp         : {'tek (torch)' if not silinen else 'yinelenen kaldırıldı: ' + ', '.join(silinen)}")
    gercek_omp = [p for p in (app / "Contents").rglob("libomp.dylib") if p.is_file() and not p.is_symlink()]
    if len(gercek_omp) > 1:
        raise RuntimeError("pakette birden çok bağımsız libomp.dylib var: "
                           + ", ".join(str(p.relative_to(app)) for p in gercek_omp))
    dosyalar = macho_dosyalar(app)
    mutlak = mutlak_yol_denetle(dosyalar)
    if mutlak:
        raise RuntimeError("pakette bu makineye özel mutlak yol var (başka Mac'te açılmaz):\n  "
                           + "\n  ".join(mutlak[:12]))
    print(f"  mutlak yol     : temiz ({len(dosyalar)} Mach-O)")
    print(f"  salt-okunur    : {hry_salt_okunur(app, paketler)} .hry")

    print(f"  imza           : {'ad-hoc' if imza == '-' else imza} …")
    k = imzala(app, imza, is_kok)
    print(f"  imza           : geçerli ({k} Mach-O + paket)")

    hedef.mkdir(parents=True, exist_ok=True)
    sur = "".join(c if (c.isalnum() or c in "._-") else "_" for c in str(surum)) or "0"
    dmg = hedef / f"{ad}_V{sur}.dmg"
    if dmg.exists():
        dmg.unlink()
    cilt = f"{ad} {surum}"
    if _dmgbuild_var():
        arka = arkaplan_uret(is_kok / "dmg_gorsel", ad=ad, surum=surum, dil=dil, tema=tema)
        _dmg_dmgbuild(app, dmg, cilt=cilt, arkaplan=arka, simge=urun_ikon, is_kok=is_kok)
        print(f"  DMG            : temalı ({tema}, dil {dil})")
    else:
        _dmg_duz(app, dmg, cilt=cilt)
        print("  DMG            : düz (temalı pencere için: pip install dmgbuild)")
    if imza != "-":
        r = _calistir(["codesign", "--force", "-s", imza, "--timestamp", str(dmg)])
        if r.returncode != 0:
            raise RuntimeError(f"DMG imzalanamadı: {r.stderr.strip()}")
    if noter_profil:
        if imza == "-":
            raise RuntimeError("noter onayı Developer ID imzası ister (--imza)")
        print("  noter onayı    : gönderiliyor (birkaç dakika sürebilir) …")
        noter_onayi(dmg, noter_profil, is_kok)
        print("  noter onayı    : kabul edildi, staple edildi")

    sha = _sha256(dmg)
    rapor = {
        "urun": ad, "surum": surum, "dosya": dmg.name, "boyut": dmg.stat().st_size,
        "sha256": sha, "imza": "adhoc" if imza == "-" else imza,
        "noter": bool(noter_profil), "sure_sn": round(time.time() - t0, 1),
        "python": sys.version.split()[0],
    }
    (is_kok / "paket_raporu.json").write_text(json.dumps(rapor, ensure_ascii=False, indent=2),
                                              encoding="utf-8")
    print(f"  DMG            : {dmg} ({dmg.stat().st_size / 1e6:.0f} MB)")
    print(f"  sha256         : {sha}")
    return dmg
