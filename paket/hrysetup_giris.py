"""Donmuş HRYSetup.app giriş betiği.

Argümansız (çift tıkla) çalıştırıldığında grafik arayüzü açar; argümanla komut
satırı gibi davranır (``HRYSetup.app/Contents/MacOS/HRYSetup paketle --python … ``).
Paketleme işi ürün ortamının Python'unda (PyInstaller + cryptography + clang)
çalışır (bkz. hrysetup.paketle.ortam).
"""

import multiprocessing

from hrysetup.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
