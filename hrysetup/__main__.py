"""HRYSetup komut satırı girişi.

Kullanım (macOS):
    python -m hrysetup paketle --kaynak <proje_klasoru> --ad <UrunAdi> [--masaustu]
                               [--hedef <cikti_dizin>] [--seviye 2] [--python <yol>]
                               [--imza "Developer ID Application: …"] [--noter-profil <ad>]

``paketle``: verilen projeyi şifreli `.hry` ağacına + donmuş ``.app``'e çevirir,
imzalar ve temalı bir DMG üretir. ``--masaustu`` çıktıyı masaüstüne koyar.

``--python``: ürünün kendi ortamındaki Python (ör. conda env). `.hry` bytecode'u
donmuş uygulamanın Python sürümüyle aynı sürümde derlenmek zorunda olduğundan
HRYSetup kendini o yorumlayıcıyla yeniden başlatır.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Türkçe çıktı yerel kod sayfasında (cp1254) patlamasın: UTF-8'e sabitle.
for _akis in (sys.stdout, sys.stderr):
    try:
        _akis.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _masaustu() -> Path:
    return Path(os.path.expanduser("~")) / "Desktop"


def _yeniden_baslat(python: str, argv: list[str]) -> int | None:
    """``--python`` başka bir yorumlayıcıyı gösteriyorsa HRYSetup'ı onunla yeniden çalıştırır."""
    import subprocess
    hedef = Path(python).expanduser()
    if not hedef.exists():
        print(f"HATA: Python bulunamadı: {hedef}")
        return 2
    if not getattr(sys, "frozen", False):
        try:
            if hedef.resolve() == Path(sys.executable).resolve():
                return None
        except OSError:
            pass
    from .paketle import ortam
    kalan, atla = [], False
    for i, x in enumerate(argv):
        if atla:
            atla = False
            continue
        if x == "--python":
            atla = True
            continue
        if x.startswith("--python="):
            continue
        kalan.append(x)
    print(f"HRYSetup → ürün ortamı Python'u: {hedef}")
    return subprocess.call([str(hedef), "-m", "hrysetup", *kalan], env=ortam.alt_surec_ortam())


def _komut_paketle(a: argparse.Namespace) -> int:
    kaynak = Path(a.kaynak).resolve()
    if not kaynak.exists():
        print(f"HATA: kaynak klasör yok: {kaynak}")
        return 2
    hedef = _masaustu() if a.masaustu else Path(a.hedef or ".").resolve()
    print(f"HRYSetup — {a.ad} paketleniyor (Seviye {a.seviye})")
    print(f"  kaynak : {kaynak}")
    print(f"  hedef  : {hedef}")
    try:
        from .paketle import surec
    except Exception as e:  # pragma: no cover
        print(f"HATA: paketleme modülü yüklenemedi: {e}")
        return 1
    try:
        cikti = surec.paketle_urun(
            kaynak=kaynak, ad=a.ad, hedef=hedef, seviye=a.seviye,
            dil=a.dil, tema=a.tema, imza=a.imza, noter_profil=a.noter_profil,
        )
    except surec.HenuzHazirDegil as e:
        print(f"\n[Faz bilgisi] {e}")
        return 3
    print(f"\nTAMAM: {cikti}")
    return 0


def _komut_arayuz(a: argparse.Namespace) -> int:
    from .arayuz import ana_pencere
    return ana_pencere.calistir()


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # Argümansız (ör. kısayoldan) çalıştırma → grafik arayüzü aç.
    if not argv or argv[0] == "arayuz":
        return _komut_arayuz(argparse.Namespace())

    ayr = argparse.ArgumentParser(prog="hrysetup", description="HRYSetup paketleyici")
    alt = ayr.add_subparsers(dest="komut", required=True)

    alt.add_parser("arayuz", help="grafik arayüzü aç")

    p = alt.add_parser("paketle", help="projeyi şifreli, imzalı DMG'ye çevir")
    p.add_argument("--kaynak", required=True, help="proje klasörü (kopyası işlenir)")
    p.add_argument("--ad", required=True, help="ürün adı (ör. HRYPostprocess)")
    p.add_argument("--hedef", default=None, help="çıktı dizini")
    p.add_argument("--masaustu", action="store_true", help="çıktıyı masaüstüne koy")
    p.add_argument("--seviye", type=int, default=2, choices=(1, 2, 3),
                   help="şifreleme güç seviyesi: 1 hızlı, 2 dengeli (varsayılan), 3 en güçlü")
    p.add_argument("--dil", default="auto", choices=("auto", "tr", "en"),
                   help="DMG penceresi metni (varsayılan: auto = Türkçe + İngilizce)")
    p.add_argument("--tema", default="yesil", choices=("yesil", "kirmizi", "mavi"),
                   help="DMG vurgu rengi (varsayılan: yesil)")
    p.add_argument("--python", default=None,
                   help="ürün ortamının Python'u (.hry bytecode'u bu sürümle derlenir)")
    p.add_argument("--imza", default="-",
                   help="codesign kimliği: '-' ad-hoc (varsayılan) ya da 'Developer ID Application: …'")
    p.add_argument("--noter-profil", dest="noter_profil", default=None,
                   help="notarytool anahtar zinciri profili (Developer ID ile; uyarısız açılış)")
    p.set_defaults(_islev=_komut_paketle)

    a = ayr.parse_args(argv)
    if getattr(a, "python", None):
        kod = _yeniden_baslat(a.python, argv)
        if kod is not None:
            return kod
    return a._islev(a)


if __name__ == "__main__":
    raise SystemExit(main())
