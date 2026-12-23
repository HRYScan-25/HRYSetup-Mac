# -*- mode: python ; coding: utf-8 -*-
# HRYSetup-Mac'in KENDİSİNİ paketleyen PyInstaller spec'i (HRYSetup.app).
#
# HRYSetup açık kaynak bir GELİŞTİRİCİ aracıdır: kaynağı ŞİFRELENMEZ (.hry yok)
# ve SÜRÜM damgası taşımaz. Donmuş uygulama argümansız çalışınca grafik arayüzü açar.
# Paketleme işini (PyInstaller + clang) arayüzde seçilen ÜRÜN ORTAMI Python'una
# yönlendirir; o yüzden kendi kaynağının tam kopyasını "hrysetup_src" olarak
# taşır (o Python hrysetup paketini import edebilsin).
#
# Derleme:  python3 -m PyInstaller paket/HRYSetup.spec --noconfirm --clean

import os

KOK = os.path.dirname(SPECPATH)          # repo kökü (paket/'ün üstü)
PKG = os.path.join(KOK, "hrysetup")
GIRIS = os.path.join(SPECPATH, "hrysetup_giris.py")
IKON = os.path.join(PKG, "varliklar", "hry_rozet.png")   # PyInstaller Pillow ile .icns'e çevirir

# --- datas ---
datas = []
# 1) GUI pencere ikonu için varlıklar (frozen'da hrysetup/varliklar olarak çözülür)
for f in os.listdir(os.path.join(PKG, "varliklar")):
    datas.append((os.path.join(PKG, "varliklar", f), "hrysetup/varliklar"))
# 2) Tam kaynak kopyası — paketleme sırasında sistem Python'u import etsin
for dp, dn, fn in os.walk(PKG):
    if "__pycache__" in dp:
        continue
    for f in fn:
        if f.endswith(".pyc"):
            continue
        rel = os.path.relpath(dp, KOK)   # hrysetup, hrysetup\paketle, ...
        datas.append((os.path.join(dp, f), os.path.join("hrysetup_src", rel)))

# --- HRYSetup kendi sürecinde ihtiyaç duyduğu modüller ---
hiddenimports = [
    "hrysetup", "hrysetup.__main__",
    "hrysetup.arayuz.ana_pencere", "hrysetup.arayuz.tarama",
    "hrysetup.paketle.surec", "hrysetup.paketle.donuklastirici",
    "hrysetup.paketle.kasa_derle", "hrysetup.paketle.bagimlilik",
    "hrysetup.paketle.ortam", "hrysetup.paketle.dmg",
    "hrysetup.cekirdek.derle", "hrysetup.cekirdek.sifre",
    "cryptography.hazmat.primitives.ciphers.aead",
    "cryptography.hazmat.bindings._rust",
    "PIL.Image",
    "PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets",
]

# Donmuş HRYSetup'ın KENDİ sürecinde kullanmadığı ağır/gereksiz modüller.
excludes = [
    "tkinter", "_tkinter",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtQml",
    "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.Qt3DCore",
    "PySide6.QtCharts", "PySide6.QtMultimedia", "PySide6.QtPdf",
    "scipy", "matplotlib", "pandas", "cv2", "IPython", "notebook",
    "pytest", "torch", "torchvision", "torchaudio", "nvidia", "triton",
]

a = Analysis(
    [GIRIS],
    pathex=[KOK],
    binaries=[],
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
    name="HRYSetup",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=IKON,
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False, upx=False, name="HRYSetup",
)
app = BUNDLE(
    coll,
    name="HRYSetup.app",
    icon=IKON,
    bundle_identifier="com.hrysoftware.hrysetup",
    info_plist={
        "CFBundleName": "HRYSetup",
        "CFBundleDisplayName": "HRYSetup",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "12.0",
    },
)
