"""Donmuş uygulamanın giriş (önyükleme) betiğini üretir.

Üretilen betik KENDİ KENDİNE YETER: HRYSetup'a bağımlı değildir, yalnız
standart kütüphane + ``cryptography`` + gömülü ``anahtar_kasa`` kullanır.
Yaptığı:
  1. En başta (``__main__`` bloğundan önce) `.hry` bulucuyu ``sys.meta_path``
     başına kurar — böylece ``multiprocessing`` spawn çocukları da, kendi
     görevlerini çalıştırmadan önce şifreli modülleri içe aktarabilir.
  2. ``freeze_support()`` + akış düzeltmesi + gerçek uygulama girişini çağırır.

Anahtar yalnız derlenmiş ``anahtar_kasa`` uzantısından gelir; bu betikte düz
durmaz.
"""

from __future__ import annotations

ONYUKLEME_SABLONU = '''# -*- coding: utf-8 -*-
"""HRYSetup ile otomatik üretilen giriş betiği — ELLE DÜZENLEMEYİN.

Şifreli .hry modüllerini yükler ve uygulamayı başlatır."""

import importlib
import importlib.abc
import importlib.machinery
import marshal
import os
import sys
import zlib
from pathlib import Path

_KOK_PAKETLER = {KOK_PAKETLER!r}
_GIRIS_MODUL = {GIRIS_MODUL!r}
_GIRIS_ISLEV = {GIRIS_ISLEV!r}
_BASLIK = b"HRY1"


def _kok_dizin() -> Path:
    taban = getattr(sys, "_MEIPASS", None)
    return Path(taban) if taban else Path(__file__).resolve().parent


def _anahtar() -> bytes:
    kok = str(_kok_dizin())
    if kok not in sys.path:
        sys.path.insert(0, kok)
    import anahtar_kasa
    return anahtar_kasa.anahtar()


from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class _HryYukleyici(importlib.abc.Loader):
    def __init__(self, yol, aes):
        self._yol = yol
        self._aes = aes

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        ham = self._yol.read_bytes()
        if ham[:4] != _BASLIK:
            raise ImportError("bozuk .hry: " + str(self._yol))
        bayrak = ham[5]
        nonce = ham[6:18]
        govde = self._aes.decrypt(nonce, ham[18:], _BASLIK)
        if bayrak & 1:
            govde = zlib.decompress(govde)
        module.__file__ = str(self._yol)
        exec(marshal.loads(govde), module.__dict__)


class _HryBulucu(importlib.abc.MetaPathFinder):
    def __init__(self, kok, paketler, aes):
        self._kok = Path(kok)
        self._paketler = tuple(paketler)
        self._aes = aes

    def find_spec(self, ad, yol=None, hedef=None):
        if not any(ad == p or ad.startswith(p + ".") for p in self._paketler):
            return None
        parcalar = ad.split(".")
        pdiz = self._kok.joinpath(*parcalar)
        init_hry = pdiz / "__init__.hry"
        if init_hry.exists():
            spec = importlib.machinery.ModuleSpec(
                ad, _HryYukleyici(init_hry, self._aes),
                origin=str(init_hry), is_package=True)
            spec.submodule_search_locations = [str(pdiz)]
            return spec
        mod_hry = self._kok.joinpath(*parcalar[:-1]) / (parcalar[-1] + ".hry")
        if mod_hry.exists():
            return importlib.machinery.ModuleSpec(
                ad, _HryYukleyici(mod_hry, self._aes),
                origin=str(mod_hry), is_package=False)
        return None


def _kur_yukleyici():
    try:
        aes = AESGCM(_anahtar())
    except Exception:
        return  # kasa yoksa (ör. donmamış çalıştırma) sessizce geç
    sys.meta_path.insert(0, _HryBulucu(_kok_dizin(), _KOK_PAKETLER, aes))


# ÖNEMLİ: __main__ bloğundan ÖNCE — spawn çocukları görev öncesi bulucuya ihtiyaç duyar.
_kur_yukleyici()


def _duzelt_akislar():
    if sys.stdout is None or sys.stderr is None:
        dn = open(os.devnull, "w", encoding="utf-8")
        if sys.stdout is None:
            sys.stdout = dn
        if sys.stderr is None:
            sys.stderr = dn


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    _duzelt_akislar()
    _giris = importlib.import_module(_GIRIS_MODUL)
    sys.exit(getattr(_giris, _GIRIS_ISLEV)())
'''


def onyukleme_uret(kok_paketler, giris_modul: str, giris_islev: str) -> str:
    """Giriş betiği metnini döndürür."""
    return ONYUKLEME_SABLONU.format(
        KOK_PAKETLER=tuple(kok_paketler),
        GIRIS_MODUL=giris_modul,
        GIRIS_ISLEV=giris_islev,
    )
