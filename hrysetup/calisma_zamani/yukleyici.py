"""`.hry` içe-aktarma mekanizması — ``sys.meta_path`` bulucu + yükleyici.

Paketlenmiş uygulamada firmanın modülleri diskte `.hry` olarak durur
(``.../hrypostproses/ppk/engine.hry``). Bu bulucu, yalnızca kayıtlı kök
paket(ler)e ait içe-aktarmaları üstlenir; numpy/PySide6/standart kütüphane
gibi her şeyi olağan içe-aktarmaya bırakır.

Modül ↔ dosya eşlemesi (kök dizin ``kok`` içinde):
    paket            hrypostproses            → hrypostproses/__init__.hry
    alt modül        hrypostproses.ppk.engine → hrypostproses/ppk/engine.hry

Paket için ``submodule_search_locations`` ayarlanır; böylece alt modüller ve
göreli içe-aktarmalar (``from . import x``) doğru çözülür.

Çözme işlevi (``cozucu``) anahtarı bir kapanış içinde taşır; anahtar bu modülün
genel ad alanında düz durmaz. Anahtarın nasıl elde edildiği önyükleme katmanının
(ve seçilen güç seviyesinin) sorunudur — bu modül ondan bağımsızdır.
"""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import marshal
import sys
from pathlib import Path
from typing import Callable, Iterable

from ..cekirdek import sifre

# cozucu(ham_baytlar, nokta_ad) -> marshal'lanmış bytecode
Cozucu = Callable[[bytes, str], bytes]


class HryYukleyici(importlib.abc.Loader):
    """Tek bir `.hry` dosyasını çözüp modül olarak çalıştırır."""

    def __init__(self, hry_yolu: Path, cozucu: Cozucu):
        self._yol = hry_yolu
        self._cozucu = cozucu

    def create_module(self, spec):  # noqa: D401 - varsayılan modül nesnesi
        return None

    def exec_module(self, module) -> None:
        ham = self._yol.read_bytes()
        bytecode = self._cozucu(ham, module.__name__)
        kod = marshal.loads(bytecode)
        # Uygulama kodu veri dosyalarını ``Path(__file__).parent...`` ile arar;
        # __file__'ı .hry yoluna ayarla (yanındaki data/assets böyle bulunur).
        module.__file__ = str(self._yol)
        exec(kod, module.__dict__)  # noqa: S102 - amaç buydu: şifreli kodu çalıştır

    def get_filename(self, ad: str) -> str:
        return str(self._yol)


class HryBulucu(importlib.abc.MetaPathFinder):
    """Kayıtlı kök paketlere ait modülleri `.hry` dosyalarından bulur."""

    def __init__(self, kokler: Iterable[Path], kok_paketler: Iterable[str], cozucu: Cozucu):
        self._kokler = [Path(k) for k in kokler]
        self._kok_paketler = tuple(kok_paketler)
        self._cozucu = cozucu

    def _bizim_mu(self, ad: str) -> bool:
        return any(ad == p or ad.startswith(p + ".") for p in self._kok_paketler)

    def find_spec(self, ad, yol=None, hedef=None):
        if not self._bizim_mu(ad):
            return None
        parcalar = ad.split(".")
        for kok in self._kokler:
            paket_dizin = kok.joinpath(*parcalar)
            init_hry = paket_dizin / "__init__.hry"
            modul_hry = kok.joinpath(*parcalar[:-1]) / (parcalar[-1] + ".hry")
            if init_hry.exists():
                spec = importlib.machinery.ModuleSpec(
                    ad, HryYukleyici(init_hry, self._cozucu),
                    origin=str(init_hry), is_package=True,
                )
                spec.submodule_search_locations = [str(paket_dizin)]
                return spec
            if modul_hry.exists():
                return importlib.machinery.ModuleSpec(
                    ad, HryYukleyici(modul_hry, self._cozucu),
                    origin=str(modul_hry), is_package=False,
                )
        return None


def cozucu_uret(anahtar: bytes) -> Cozucu:
    """Anahtarı kapanışta taşıyan bir çözme işlevi üretir."""
    def _coz(ham: bytes, ad: str) -> bytes:
        return sifre.coz(ham, anahtar, ad=ad)
    return _coz


def kur(kokler: Iterable[Path], kok_paketler: Iterable[str], anahtar: bytes) -> HryBulucu:
    """Bulucuyu ``sys.meta_path`` başına yerleştirir (varsa yineleme yapmaz)."""
    cozucu = cozucu_uret(anahtar)
    bulucu = HryBulucu(kokler, kok_paketler, cozucu)
    # Olağan bulucuların önünde olmalı: aynı adı donmuş/dosya bulucusu da
    # görebilir; firmanın modülü yalnızca bizim `.hry`'den gelmeli.
    sys.meta_path.insert(0, bulucu)
    return bulucu
