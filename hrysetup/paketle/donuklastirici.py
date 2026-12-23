"""Donuklaştırıcı motoru — donmuş macOS uygulaması (.app) üretir.

Donmuş uygulama motoru olarak, makinede kurulu kanıtlanmış bir araç kullanılır
(adı yalnız bu iç modülde geçer; ürün arayüzünde geçmez). Firma kaynağı analize
sokulmaz; şifreli `.hry` + veri dosyaları ile derlenmiş anahtar kasası dışarıdan
veri/ikili olarak gömülür. Giriş, HRYSetup'ın ürettiği önyükleme betiğidir.

Boyutu düşük tutmak için kullanılmayan büyük Qt modülleri ve isteğe bağlı ağır
paketler (torch vb.) dışlanır.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from . import ortam

# Kullanılmayan ağır modüller — boyut için dışlanır (ölçülmüş: WebEngine tek
# başına ~250 MB; torch CUDA ~4 GB). Uygulama yalnız QtCore/QtGui/QtWidgets
# ve numpy/PIL/requests/piexif kullanır.
VARSAYILAN_DISLA = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick", "PySide6.QtWebChannel",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D",
    "PySide6.QtQuickWidgets", "PySide6.Qt3DCore", "PySide6.Qt3DRender",
    "PySide6.Qt3DAnimation", "PySide6.Qt3DExtras", "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic", "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    "PySide6.QtBluetooth", "PySide6.QtNfc", "PySide6.QtPositioning",
    "PySide6.QtSerialPort", "PySide6.QtSql", "PySide6.QtTest",
    "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtPdf",
    "PySide6.QtPdfWidgets", "PySide6.QtSpatialAudio", "PySide6.QtRemoteObjects",
    "PySide6.QtScxml", "PySide6.QtSensors", "PySide6.QtStateMachine",
    "PySide6.QtTextToSpeech", "PySide6.QtWebSockets",
    "scipy", "matplotlib", "pandas", "cv2", "IPython", "notebook",
    "tkinter", "pytest", "torch", "torchvision", "torchaudio",
    "nvidia", "triton",
]


def _veri_girisleri(stage: Path) -> list[tuple[str, str]]:
    """stage içindeki her dosyayı (kaynak, hedef_dizin) olarak eşler."""
    girisler = []
    for dosya in stage.rglob("*"):
        if dosya.is_file():
            hedef = dosya.parent.relative_to(stage).as_posix()
            girisler.append((str(dosya), hedef if hedef != "." else "."))
    return girisler


def spec_uret(
    *,
    ad: str,
    giris_betik: Path,
    stage: Path,
    kasa_pyd: Path,
    gizli_importlar: list[str],
    ikon: Path | None,
    dislananlar: list[str] | None = None,
) -> str:
    datas = _veri_girisleri(stage)
    binaries = [(str(kasa_pyd), ".")]
    disla = list(dislananlar if dislananlar is not None else VARSAYILAN_DISLA)
    ikon_satir = f"icon={str(ikon)!r}," if ikon and ikon.exists() else ""
    return f'''# -*- mode: python ; coding: utf-8 -*-
# HRYSetup ile otomatik üretildi — ELLE DÜZENLEMEYİN.

datas = {datas!r}
binaries = {binaries!r}
hiddenimports = {gizli_importlar!r}
excludes = {disla!r}

a = Analysis(
    [{str(giris_betik)!r}],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name={ad!r},
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    {ikon_satir}
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False, upx=False, name={ad!r},
)
'''


_KANCA_SABLON = r'''# HRYSetup çalışma kancası — firma .hry modüllerini çözüp içe aktarır.
# Otomatik üretildi; elle düzenlemeyin.
import sys, os, marshal, zlib, hmac, hashlib
import importlib.abc
from importlib.machinery import ModuleSpec

_PAKETLER = frozenset(__HRY_PAKETLER__)
_BASLIK = b"HRY1"
_MEI = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(sys.executable))
_ANAHTAR = None


def _anahtar_al():
    # Seviyeye göre doldurulur: L1 gömülü maskeli anahtar, L2/L3 derlenmiş kasa.
    __HRY_ANAHTAR_GOVDE__


def _coz(ham, ad):
    # v2: dosya anahtari master'dan modul adiyla turetilir (HMAC-SHA256); AAD de
    # ada baglidir. Boylece her modul bagimsiz anahtarla sifreli ve yeri
    # degistirilemez. (stdlib hmac/hashlib; ek bagimlilik yok.)
    global _ANAHTAR
    if _ANAHTAR is None:
        _ANAHTAR = _anahtar_al()
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if ham[:4] != _BASLIK:
        raise ImportError("gecersiz .hry basligi")
    bayrak = ham[5]
    nonce = ham[6:18]
    k = hmac.new(_ANAHTAR, ("hry:" + ad).encode("utf-8"), hashlib.sha256).digest()
    aad = _BASLIK + b"\x00" + ad.encode("utf-8")
    govde = AESGCM(k).decrypt(nonce, ham[18:], aad)
    if bayrak & 1:
        govde = zlib.decompress(govde)
    return govde


class _Yukleyici(importlib.abc.Loader):
    def __init__(self, yol, ad):
        self._yol = yol
        self._ad = ad

    def create_module(self, spec):
        return None

    def exec_module(self, modul):
        with open(self._yol, "rb") as f:
            ham = f.read()
        kod = marshal.loads(_coz(ham, self._ad))
        modul.__file__ = self._yol
        exec(kod, modul.__dict__)


class _Bulucu(importlib.abc.MetaPathFinder):
    def find_spec(self, ad, yol=None, hedef=None):
        if ad.split(".", 1)[0] not in _PAKETLER:
            return None
        taban = os.path.join(_MEI, *ad.split("."))
        init_hry = os.path.join(taban, "__init__.hry")
        if os.path.isfile(init_hry):
            s = ModuleSpec(ad, _Yukleyici(init_hry, ad), origin=init_hry, is_package=True)
            s.submodule_search_locations = [taban]
            return s
        mod_hry = taban + ".hry"
        if os.path.isfile(mod_hry):
            return ModuleSpec(ad, _Yukleyici(mod_hry, ad), origin=mod_hry, is_package=False)
        return None


if not any(isinstance(b, _Bulucu) for b in sys.meta_path):
    sys.meta_path.insert(0, _Bulucu())


if os.environ.get("HRY_ICE_TEST"):
    # Paketleme doğrulaması (yalnız bu env ile): TÜM firma .hry modüllerini içe
    # aktarmayı dener. Eksik bir bağımlılık (ör. PIL._imaging) burada ImportError
    # olarak yakalanır; GUI açılmasın diye Qt offscreen. Çıkış: 0 temiz, 1 hata.
    import io as _io
    if sys.stderr is None:
        sys.stderr = _io.StringIO()
    if sys.stdout is None:
        sys.stdout = _io.StringIO()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import importlib as _il
    _log = os.environ.get("HRY_ICE_LOG")

    def _yaz(_s):
        if _log:
            try:
                with open(_log, "a", encoding="utf-8") as _g:
                    _g.write(_s)
            except Exception:
                pass

    _hata = 0
    _say = 0
    for _kok in sorted(_PAKETLER):
        for _dp, _dd, _ff in os.walk(os.path.join(_MEI, _kok)):
            for _f in _ff:
                if not _f.endswith(".hry"):
                    continue
                _mod = os.path.relpath(os.path.join(_dp, _f), _MEI)[:-4].replace(os.sep, ".")
                if _mod.endswith(".__init__"):
                    _mod = _mod[:-9]
                _say += 1
                try:
                    _il.import_module(_mod)
                except Exception as _e:
                    _hata += 1
                    _yaz("HATA %s -> %r\n" % (_mod, _e))
    _yaz("BITTI modul=%d hata=%d\n" % (_say, _hata))
    os._exit(1 if _hata else 0)
'''


def _anahtar_govde(gomulu_anahtar: bytes | None) -> str:
    """`_anahtar_al()` gövdesi: L1 gömülü maskeli anahtar, L2/L3 derlenmiş kasa."""
    if gomulu_anahtar is not None:
        # Seviye 1: anahtar kancanın içinde maskeli gömülü (C derleyici gerekmez).
        # En zayıf seviye — anahtar derlenmemiş bytecode'da (maskeli) bulunur.
        maske = os.urandom(32)
        gizli = bytes(a ^ m for a, m in zip(gomulu_anahtar, maske))
        return (
            f'    _g = bytes.fromhex("{gizli.hex()}")\n'
            f'    _m = bytes.fromhex("{maske.hex()}")\n'
            "    return bytes(a ^ b for a, b in zip(_g, _m))"
        )
    # Seviye 2/3: anahtar derlenmiş C kasasından.
    return "    import anahtar_kasa\n    return anahtar_kasa.anahtar()"


def calisma_kancasi_uret(paketler: list[str],
                         gomulu_anahtar: bytes | None = None) -> str:
    """Donmuş uygulamada `.hry` modüllerini çözen bağımsız çalışma kancasını üretir.

    Kanca, PyInstaller bootstrap'ından sonra ama uygulama giriş betiğinden önce
    çalışır; multiprocessing spawn çocuklarında da çalışır (her süreçte bootstrap
    yeniden koşar). Firma paketleri yalnız şifreli `.hry` olarak yüklenir.

    ``gomulu_anahtar`` verilirse (Seviye 1) anahtar kancaya maskeli gömülür; aksi
    halde (Seviye 2/3) derlenmiş ``anahtar_kasa`` uzantısından alınır.
    """
    return (_KANCA_SABLON
            .replace("__HRY_PAKETLER__", repr(sorted(set(paketler))))
            .replace("    __HRY_ANAHTAR_GOVDE__", _anahtar_govde(gomulu_anahtar)))


def hook_dosyasi_uret(kasa_pyd: Path | None, ek_gizli: list[str] | None = None) -> str:
    """Firma paketi için PyInstaller analiz kancası.

    Ürün spec'ine dokunmadan şunları ekler:
    - (Seviye 2/3) derlenmiş anahtar kasası (`.so`) ikili olarak; Seviye 1'de
      kasa yoktur (anahtar kancada gömülü), yalnız `cryptography` eklenir;
    - firma kaynağının AST taramasıyla bulunan TÜM dış bağımlılıkları gizli import
      olarak. module_collection_mode='py' ile PyInstaller firma modüllerinin
      importlarını izlemediğinden (ör. `reportlab.platypus.tableofcontents`),
      bunlar açıkça eklenmezse donmuş uygulamada ModuleNotFoundError çıkar.
      (Firma paketleri bu listeye GİRMEZ; girerse PYZ'ye açık sızarlardı.)
    """
    gizli = ["cryptography",
             "cryptography.hazmat.primitives.ciphers.aead",
             "cryptography.hazmat.bindings._rust"]
    gizli += list(ek_gizli or [])
    binaries = [(str(kasa_pyd), ".")] if kasa_pyd is not None else []
    return (
        "# HRYSetup — firma paketi analiz kancası (otomatik üretildi).\n"
        f"binaries = {binaries!r}\n"
        f"hiddenimports = {sorted(set(gizli))!r}\n"
    )


def spec_yamala(
    orijinal: Path,
    *,
    kanca_dizin: Path,
    rt_hook: Path,
    mcm_paketler: list[str],
) -> str:
    """Ürünün kendi spec'ini bozmadan yeniden kullanır; yalnızca şu enjeksiyonlar:

    - başa SPEC/SPECPATH override (spec başka dizinde çalıştırılsa da ürünün kendi
      BASE/KOK/PAKET_DIR yolları orijinal konuma çözülür),
    - `hookspath`'e firma analiz kancası, `runtime_hooks`'a .hry çalışma kancası
      EKLENİR (mevcutlar korunur),
    - firma paketleri `module_collection_mode='py'` ile PYZ yerine kaynak bırakılır.
    """
    orijinal = Path(orijinal).resolve()
    metin = orijinal.read_text(encoding="utf-8")
    bas = (
        "# HRYSetup: ürünün kendi spec'i yeniden kullanıldı (yol override + .hry kancası).\n"
        f"SPEC = {str(orijinal)!r}\n"
        f"SPECPATH = {str(orijinal.parent)!r}\n\n"
    )
    mcm = "{" + ", ".join(f"{p!r}: 'py'" for p in sorted(set(mcm_paketler))) + "}"
    if "hookspath=[" not in metin or "runtime_hooks=[" not in metin or "noarchive=" not in metin:
        raise RuntimeError(f"spec beklenen biçimde değil, enjeksiyon yapılamadı: {orijinal}")
    metin = metin.replace("hookspath=[", f"hookspath=[{str(kanca_dizin)!r}, ", 1)
    metin = metin.replace("runtime_hooks=[", f"runtime_hooks=[{str(rt_hook)!r}, ", 1)
    metin = metin.replace("noarchive=", f"module_collection_mode={mcm},\n    noarchive=", 1)
    return bas + metin


def donuklastir(
    *,
    spec_yolu: Path,
    dist: Path,
    work: Path,
    gunluk: Path,
) -> Path:
    """Spec'i çalıştırır; dist/<ad> klasörünü üretir. Günlüğü dosyaya yazar."""
    cmd = [
        *ortam.python_argv(), "-m", "PyInstaller", "--clean", "--noconfirm",
        "--distpath", str(dist), "--workpath", str(work), str(spec_yolu),
    ]
    with open(gunluk, "w", encoding="utf-8", errors="replace") as g:
        g.write("» " + " ".join(cmd) + "\n")
        g.flush()
        kod = subprocess.call(cmd, stdout=g, stderr=subprocess.STDOUT,
                              env=ortam.alt_surec_ortam())
    if kod != 0:
        raise RuntimeError(f"donuklaştırma başarısız (kod {kod}); günlük: {gunluk}")
    return dist
