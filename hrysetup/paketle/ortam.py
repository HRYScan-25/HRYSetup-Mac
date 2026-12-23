"""Alt-süreç ortamı — hangi Python ile paketliyoruz?

HRYSetup paketleme sırasında alt sürece Python çağırır: ürünü donuklaştırmak için
``-m PyInstaller`` ve anahtar kasasını derlemek için ``setup.py build_ext``.

macOS'ta kritik kural: **`.hry` bytecode'u, ürünün donmuş uygulamasındaki Python
ile AYNI sürümde derlenmelidir** (marshal biçimi sürüme özeldir). Bu yüzden HRYSetup
ürünün kendi ortamının (ör. conda ``hry3d`` → Python 3.11) yorumlayıcısıyla
çalıştırılır. ``--python`` verilirse ``__main__`` kendini o yorumlayıcıyla yeniden
başlatır; donmuş ``HRYSetup.app`` ise her zaman bu yolla bir sistem/ortam Python'una
yönlenir ve kendi kaynağını (``hrysetup_src``) ``PYTHONPATH``'e ekler.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def donmus() -> bool:
    return bool(getattr(sys, "frozen", False))


def python_argv() -> list[str]:
    """Alt-süreç için Python yorumlayıcı argv ön-eki.

    Kaynaktan: ``[sys.executable]`` (``--python`` ile zaten doğru yorumlayıcıdayız).
    Donmuşken: ``HRY_PYTHON`` ortam değişkeni ya da PATH'teki ``python3``.
    """
    if not donmus():
        return [sys.executable]
    aday = os.environ.get("HRY_PYTHON")
    if aday and Path(aday).exists():
        return [aday]
    for ad in ("python3", "python"):
        yol = shutil.which(ad)
        if yol:
            return [yol]
    raise RuntimeError(
        "Paketleme için Python bulunamadı. Ürünün kendi ortamındaki Python'u "
        "(PyInstaller + cryptography kurulu) arayüzdeki 'Python' alanında seçin "
        "ya da HRYSetup'ı kaynaktan 'python -m hrysetup' ile çalıştırın.")


def kaynak_kok() -> Path:
    """HRYSetup kaynak kökü (``hrysetup`` paketinin üstü) — PYTHONPATH için."""
    if donmus():
        p = Path(getattr(sys, "_MEIPASS", ".")) / "hrysetup_src"
        if p.exists():
            return p
    return Path(__file__).resolve().parents[2]


def alt_surec_ortam() -> dict:
    """Alt-süreç ortamı: HRYSetup kaynağını PYTHONPATH'e ekler, kullanıcı
    site-packages'ını kapatır (ürün ortamı dışı paket karışmasın)."""
    env = dict(os.environ)
    src = str(kaynak_kok())
    onceki = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = src + (os.pathsep + onceki if onceki else "")
    env["PYTHONNOUSERSITE"] = "1"
    env.setdefault("PYTHONUTF8", "1")
    return env
