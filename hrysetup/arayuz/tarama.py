"""Proje klasörünü tarar ve dosyaları sınıflandırır.

Sınıflar:
  sifreli : firma paketi altındaki .py (şifrelenip .hry olacak)
  veri    : firma paketi altındaki diğer dosyalar (olduğu gibi kopyalanır)
  haric   : build/tests/installer/docs vb. (pakete girmez)
  diger   : kök düzeyindeki diğer dosyalar
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..paketle.surec import _PAKET_DISI, firma_paketi

SINIF_ETIKET = {
    "sifreli": "Şifrelenecek (.hry)",
    "veri": "Veri (kopyalanır)",
    "haric": "Paketlenmez",
    "diger": "Diğer",
}
SINIF_RENK = {
    "sifreli": "#e30a17",
    "veri": "#4a9fe0",
    "haric": "#6b7a89",
    "diger": "#9fb6cc",
}


@dataclass
class Ozet:
    paket: str
    sifreli: int = 0
    veri: int = 0
    haric: int = 0
    diger: int = 0
    sifreli_bayt: int = 0


def siniflandir_yol(rel: Path, paket: str) -> str:
    parcalar = rel.parts
    if not parcalar:
        return "diger"
    ust = parcalar[0]
    if ust == paket:
        if "__pycache__" in parcalar:
            return "haric"
        return "sifreli" if rel.suffix == ".py" else "veri"
    if ust in _PAKET_DISI or ust.startswith("."):
        return "haric"
    return "diger"


def tara(kaynak: Path, ad: str = "") -> tuple[Ozet, str | None]:
    """Özet + paket adı döndürür. Paket bulunamazsa (ozet boş, None)."""
    kaynak = Path(kaynak)
    try:
        paket = firma_paketi(kaynak, ad or kaynak.name)
    except Exception:
        return Ozet(paket="?"), None
    ozet = Ozet(paket=paket)
    for dosya in kaynak.rglob("*"):
        if not dosya.is_file():
            continue
        try:
            rel = dosya.relative_to(kaynak)
        except ValueError:
            continue
        sinif = siniflandir_yol(rel, paket)
        if sinif == "sifreli":
            ozet.sifreli += 1
            ozet.sifreli_bayt += dosya.stat().st_size
        elif sinif == "veri":
            ozet.veri += 1
        elif sinif == "haric":
            ozet.haric += 1
        else:
            ozet.diger += 1
    return ozet, paket
