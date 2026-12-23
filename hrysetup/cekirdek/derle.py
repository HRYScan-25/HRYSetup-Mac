"""Kaynak→`.hry` derleyicisi (paketleyici çekirdeği).

Bir `.py` dosyasını Python bytecode'una derler, marshal'lar ve `sifre.paketle`
ile şifreleyip `.hry` olarak yazar. Derleme sırasında dosyanın gerçek yolu
yerine sade bir modül kimliği gömülür; böylece hata izlerinde ve kod
nesnesinde özgün kaynak yolu sızmaz.

Bir ağacı paketlerken firmanın kendi paketleri `.hry`'ye çevrilir; üçüncü
parti paketler (numpy, PySide6 …) olduğu gibi bırakılır — onlar zaten açık
kaynak/ikili ve korunacak bir şey değil.
"""

from __future__ import annotations

import marshal
import warnings
from pathlib import Path

from . import sifre


def kaynak_bytecode(kaynak: str | bytes, modul_kimligi: str) -> bytes:
    """Python kaynağını derleyip marshal'lanmış bytecode döndürür.

    ``kaynak`` bytes olabilir: ``compile`` BOM'u (U+FEFF) ve PEP 263 kodlama
    bildirimini (``# -*- coding: ... -*-``) kendi çözer; bu yüzden firma dosyaları
    bytes olarak derlenir (str'de BOM ``SyntaxError`` verirdi).
    ``modul_kimligi`` kod nesnesine gömülen addır; gerçek dosya yolu gömülmez.
    """
    with warnings.catch_warnings():
        # Firma kaynağındaki zararsız SyntaxWarning'ler (ör. ham olmayan "\S")
        # günlüğü kirletmesin — orijinal derlemede de vardı.
        warnings.simplefilter("ignore", SyntaxWarning)
        kod = compile(kaynak, f"<hry:{modul_kimligi}>", "exec", dont_inherit=True)
    return marshal.dumps(kod)


def dosya_hry(
    py_yolu: Path,
    hry_yolu: Path,
    anahtar: bytes,
    *,
    modul_kimligi: str,
    sikistir: bool = True,
) -> int:
    """Tek bir `.py` dosyasını `.hry`'ye çevirir; yazılan bayt sayısını döndürür."""
    # Bytes olarak oku: BOM ve kodlama bildirimini compile çözsün (bkz. kaynak_bytecode).
    kaynak = Path(py_yolu).read_bytes()
    bc = kaynak_bytecode(kaynak, modul_kimligi)
    veri = sifre.paketle(bc, anahtar, ad=modul_kimligi, sikistir=sikistir)
    Path(hry_yolu).write_bytes(veri)
    return len(veri)


def modul_kimligi_uret(kok: Path, py_yolu: Path, kok_paket: str) -> str:
    """`.py` yolundan nokta'lı modül kimliği türetir.

    kok=<...>/site-packages, py=<...>/hrypostproses/ppk/engine.py,
    kok_paket="hrypostproses"  →  "hrypostproses.ppk.engine"
    """
    gor = py_yolu.relative_to(kok).with_suffix("")
    parcalar = list(gor.parts)
    if parcalar and parcalar[-1] == "__init__":
        parcalar = parcalar[:-1]
    return ".".join(parcalar)
