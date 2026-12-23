"""Firma kaynağındaki tüm dış içe-aktarmaları AST ile çıkarır.

Donmuş uygulamada firma paketi analizden hariç tutulur (kodu `.hry` olarak
dışarıda durur). Bu yüzden firmanın kullandığı her dış modülün (standart
kütüphane + üçüncü parti) donmuş pakete açıkça eklenmesi gerekir; yoksa
çalışma anında ``ImportError`` çıkar. Bu tarayıcı o listeyi eksiksiz üretir.
"""

from __future__ import annotations

import ast
from pathlib import Path


def _modul_adlari(agac: ast.AST) -> set[str]:
    adlar: set[str] = set()
    for dugum in ast.walk(agac):
        if isinstance(dugum, ast.Import):
            for ad in dugum.names:
                adlar.add(ad.name)
        elif isinstance(dugum, ast.ImportFrom):
            if dugum.level and dugum.level > 0:
                continue  # göreli içe-aktarma → firma içi, atla
            if dugum.module:
                adlar.add(dugum.module)
    return adlar


def dis_bagimliliklar(paket_dizin: Path, kok_paket: str) -> set[str]:
    """``kok_paket`` dışındaki tüm içe-aktarılan modül adlarını döndürür.

    ``__future__`` elenir. Hem üst-düzey (``numpy``) hem noktalı
    (``concurrent.futures``, ``PySide6.QtWidgets``) adlar korunur.
    """
    tum: set[str] = set()
    for py in Path(paket_dizin).rglob("*.py"):
        try:
            agac = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        except SyntaxError:
            continue
        tum |= _modul_adlari(agac)
    sonuc = set()
    for ad in tum:
        ust = ad.split(".")[0]
        if ust == kok_paket or ust == "__future__":
            continue
        sonuc.add(ad)
    return sonuc
