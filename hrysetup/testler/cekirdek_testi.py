"""Çekirdek öz-testi — ŞİFRELE → `.hry` yaz → `.py` sil → yükleyiciden import.

Doğruladığı şey:
  1. Şifreli `.hry`'den paket + alt modül + alt-paket içe aktarılabiliyor.
  2. Göreli içe-aktarma (``from . import ...``, ``from .alt import ...``) çalışıyor.
  3. Diskte hiç `.py`/`.pyc` yokken kod çalışıyor ve doğru sonuç veriyor.
  4. `.hry` dosyası ikili/anlamsız (ham kaynak metni içinde değil).
Ardından gerçek ``hrypostproses`` ağacında paketleme hızını ÖLÇER.

Çalıştırma:  python -m hrysetup.testler.cekirdek_testi
"""

from __future__ import annotations

import marshal
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from ..cekirdek import derle, sifre
from ..calisma_zamani import yukleyici

ORNEK_PAKET = {
    "__init__.py": "DAMGA = 'hrysetup-ornek'\nfrom . import motor\n",
    "sabit.py": "GIZLI_KATSAYI = 42\n",
    "motor.py": (
        "from .sabit import GIZLI_KATSAYI\n"
        "from .altmodul.araclar import iki_kat\n"
        "def hesapla(x):\n"
        "    return iki_kat(x) + GIZLI_KATSAYI\n"
    ),
}
ORNEK_ALT = {
    "__init__.py": "",
    "araclar.py": "def iki_kat(x):\n    return x * 2\n",
}


def _ornek_agac_yaz(kok: Path) -> None:
    paket = kok / "ornekpkt"
    paket.mkdir(parents=True)
    for ad, icerik in ORNEK_PAKET.items():
        (paket / ad).write_text(icerik, encoding="utf-8")
    alt = paket / "altmodul"
    alt.mkdir()
    for ad, icerik in ORNEK_ALT.items():
        (alt / ad).write_text(icerik, encoding="utf-8")


def _py_leri_hry_yap(kok: Path, anahtar: bytes) -> int:
    sayi = 0
    for py in sorted(kok.rglob("*.py")):
        kimlik = derle.modul_kimligi_uret(kok, py, py.relative_to(kok).parts[0])
        hry = py.with_suffix(".hry")
        derle.dosya_hry(py, hry, anahtar, modul_kimligi=kimlik)
        py.unlink()
        sayi += 1
    return sayi


def ornek_dogrula() -> None:
    gecici = Path(tempfile.mkdtemp(prefix="hrysetup_test_"))
    try:
        _ornek_agac_yaz(gecici)
        anahtar = os.urandom(sifre.ANAHTAR_BOYU)
        n = _py_leri_hry_yap(gecici, anahtar)

        # Diskte hiç .py/.pyc kalmadı mı?
        assert not list(gecici.rglob("*.py")), "artık .py kalmamalı"
        assert not list(gecici.rglob("*.pyc")), ".pyc olmamalı"
        hryler = list(gecici.rglob("*.hry"))
        assert len(hryler) == n, f"{n} .hry beklenirken {len(hryler)} var"

        # .hry gerçekten anlamsız mı? Ham kaynak dizgesi içinde geçmemeli.
        ornek = (gecici / "ornekpkt" / "sabit.hry").read_bytes()
        assert b"GIZLI_KATSAYI" not in ornek, "şifreli dosyada açık dizge sızmış!"
        assert ornek[:4] == b"HRY1"

        bulucu = yukleyici.kur([gecici], ["ornekpkt"], anahtar)
        try:
            import importlib
            pkt = importlib.import_module("ornekpkt")
            assert pkt.DAMGA == "hrysetup-ornek"
            sonuc = pkt.motor.hesapla(10)   # iki_kat(10)+42 = 62
            assert sonuc == 62, f"beklenen 62, gelen {sonuc}"
            # Dosya kökeni .hry mi?
            assert pkt.motor.__spec__.origin.endswith("motor.hry")
        finally:
            sys.meta_path.remove(bulucu)
            for ad in [m for m in sys.modules if m.startswith("ornekpkt")]:
                del sys.modules[ad]
        print("  [1] şifreli import + göreli import + doğru sonuç: TAMAM")
        print(f"      {n} modül .hry'den çalıştı; diskte 0 .py / 0 .pyc")
        print(f"      örnek .hry başlangıcı (anlamsız): {ornek[:24].hex(' ')}")
    finally:
        shutil.rmtree(gecici, ignore_errors=True)


def gercek_agac_olc() -> None:
    # Ölçüm için gerçek bir firma paketi: HRY_OLCUM_PAKET=/yol/paket (yoksa atlanır)
    kaynak = Path(os.environ.get("HRY_OLCUM_PAKET", "/yok/hrypostproses"))
    if not kaynak.exists():
        print("  [2] gerçek ağaç bulunamadı — ölçüm atlandı")
        return
    pyler = sorted(kaynak.rglob("*.py"))
    anahtar = os.urandom(sifre.ANAHTAR_BOYU)
    ham_toplam = sum(p.stat().st_size for p in pyler)
    gecici = Path(tempfile.mkdtemp(prefix="hrysetup_olc_"))
    try:
        t = time.perf_counter()
        hry_toplam = 0
        for py in pyler:
            kimlik = derle.modul_kimligi_uret(kaynak.parent, py, kaynak.name)
            hedef = gecici / py.relative_to(kaynak.parent).with_suffix(".hry")
            hedef.parent.mkdir(parents=True, exist_ok=True)
            hry_toplam += derle.dosya_hry(py, hedef, anahtar, modul_kimligi=kimlik)
        sure = (time.perf_counter() - t) * 1000
        print(f"  [2] gerçek ağaç: {len(pyler)} modül, {ham_toplam/1024:.0f} KB kaynak")
        print(f"      paketleme (derle+şifrele+yaz): {sure:.0f} ms")
        print(f"      .hry toplam: {hry_toplam/1024:.0f} KB "
              f"(kaynağın %{hry_toplam/ham_toplam*100:.0f}'i)")
    finally:
        shutil.rmtree(gecici, ignore_errors=True)


def main() -> int:
    print("HRYSetup çekirdek öz-testi")
    ornek_dogrula()
    gercek_agac_olc()
    print("ÖZ-TEST TAMAM")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
