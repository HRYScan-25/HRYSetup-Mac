"""HRYSetup paketleyici ana penceresi (PySide6).

Proje seç → ağaç + özet → ürün adı/hedef/seviye/tema/DMG dili/Python/imza →
"Paketle" → şifreli, imzalı DMG (macOS). Paketleme, seçilen ürün ortamı Python'unda
alt süreç olarak çalışır (`.hry` bytecode'u o sürümle derlenmeli); çıktısı canlı
günlüğe akar. Pencere ikonu HRY rozetidir; arayüz Türkçe/İngilizce (açık kaynak olduğu
için uluslararası geliştiriciler için). Vurgu rengi varsayılan yeşil.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QBrush, QColor, QIcon
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QPlainTextEdit, QProgressBar, QPushButton,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from . import tarama

_ROZET = Path(__file__).resolve().parent.parent / "varliklar" / "hry_rozet.png"

QSS = """
QWidget { background:#0f1e2e; color:#e8eef5; font-family:'Helvetica Neue'; font-size:13px; }
QLabel#baslik { font-size:22px; font-weight:700; color:#fff; }
QLabel#ipucu { color:#9fb6cc; }
QLineEdit,QComboBox,QPlainTextEdit,QTreeWidget {
    background:#16293c; border:1px solid #27465f; border-radius:6px; padding:6px; }
QPushButton { background:#1aa053; color:#fff; border:none; border-radius:7px;
              padding:9px 20px; font-weight:600; }
QPushButton:hover { background:#22c55e; }
QPushButton#ikincil { background:#1d344a; }
QPushButton:disabled { background:#24402f; color:#9fb6cc; }
QProgressBar { background:#16293c; border:1px solid #27465f; border-radius:7px;
               height:18px; text-align:center; }
QProgressBar::chunk { background:#1aa053; border-radius:6px; }
QHeaderView::section { background:#1d344a; color:#cfe0f0; border:none; padding:4px; }
"""

# Paketleyici arayüz metinleri (Türkçe + İngilizce).
P = {
    "tr": {
        "pencere": "HRYSetup — Paketleyici",
        "altbaslik": "· macOS · şifreli, imzalı, temalı DMG üreteci",
        "proje": "Proje klasörü:",
        "proje_ipucu": "Paketlenecek ürünün kaynak klasörü…",
        "gozat": "Gözat…",
        "proje_sec": "Proje klasörü seç",
        "hedef_sec": "Hedef klasör seç",
        "yok": "Henüz klasör seçilmedi.",
        "gecersiz": "Geçerli bir klasör değil.",
        "paket_yok": "Bu klasörde firma Python paketi bulunamadı.",
        "ozet": ("Paket: {paket}   ·   Şifrelenecek: {sif} modül ({kb:.0f} KB)"
                 "   ·   Veri: {veri}   ·   Paketlenmez: {haric}"),
        "dosya": "Dosya", "tur": "Tür",
        "urun_adi": "Ürün adı:",
        "hedef": "Hedef (çıktı):",
        "seviye": "Şifreleme seviyesi:",
        "sev1": "Seviye 1 — Hızlı (C derleyici gerekmez)",
        "sev2": "Seviye 2 — Dengeli (önerilen)",
        "sev3": "Seviye 3 — En güçlü (anti-debug)",
        "tema": "Tema (vurgu rengi):",
        "tema_yesil": "Yeşil", "tema_kirmizi": "Kırmızı", "tema_mavi": "Gece Mavisi",
        "kur_dili": "DMG penceresi dili:",
        "dil_auto": "Otomatik (Türkçe + İngilizce)", "dil_tr": "Türkçe", "dil_en": "İngilizce",
        "python": "Python (ürün ortamı):",
        "imza": "İmza kimliği ('-' = ad-hoc):",
        "noter": "Noter profili (isteğe bağlı):",
        "paketle": "Paketle →  DMG",
        "basliyor": "Paketleme başlıyor…",
        "tamam": "\n✓ TAMAM — DMG: {setup}",
        "hata": "\n✗ HATA: {hata}",
        "udil": "Arayüz dili:",
    },
    "en": {
        "pencere": "HRYSetup — Packager",
        "altbaslik": "· macOS · encrypted, signed, themed DMG builder",
        "proje": "Project folder:",
        "proje_ipucu": "Source folder of the product to package…",
        "gozat": "Browse…",
        "proje_sec": "Choose project folder",
        "hedef_sec": "Choose output folder",
        "yok": "No folder selected yet.",
        "gecersiz": "Not a valid folder.",
        "paket_yok": "No company Python package found in this folder.",
        "ozet": ("Package: {paket}   ·   To encrypt: {sif} modules ({kb:.0f} KB)"
                 "   ·   Data: {veri}   ·   Excluded: {haric}"),
        "dosya": "File", "tur": "Type",
        "urun_adi": "Product name:",
        "hedef": "Output folder:",
        "seviye": "Encryption level:",
        "sev1": "Level 1 — Fast (no C compiler)",
        "sev2": "Level 2 — Balanced (recommended)",
        "sev3": "Level 3 — Strongest (anti-debug)",
        "tema": "Theme (accent colour):",
        "tema_yesil": "Green", "tema_kirmizi": "Red", "tema_mavi": "Midnight Blue",
        "kur_dili": "DMG window language:",
        "dil_auto": "Automatic (Turkish + English)", "dil_tr": "Turkish", "dil_en": "English",
        "python": "Python (product environment):",
        "imza": "Signing identity ('-' = ad-hoc):",
        "noter": "Notary profile (optional):",
        "paketle": "Package →  DMG",
        "basliyor": "Packaging started…",
        "tamam": "\n✓ DONE — DMG: {setup}",
        "hata": "\n✗ ERROR: {hata}",
        "udil": "UI language:",
    },
}

_TEMA_ANAHTAR = ["yesil", "kirmizi", "mavi"]
_DIL_ANAHTAR = ["auto", "tr", "en"]


def _varsayilan_python() -> str:
    """Kaynaktan çalışıyorsak bu yorumlayıcı; donmuşsak PATH'teki python3."""
    if not getattr(sys, "frozen", False):
        return sys.executable
    return shutil.which("python3") or ""


class Paketleyici(QThread):
    """Paketlemeyi ürün ortamı Python'unda alt süreç olarak çalıştırır."""
    gunluk = Signal(str)
    bitti = Signal(bool, str, str)

    def __init__(self, kaynak, ad, hedef, seviye, dil, tema, python, imza, noter):
        super().__init__()
        self.kaynak, self.ad, self.hedef = kaynak, ad, hedef
        self.seviye, self.dil, self.tema = seviye, dil, tema
        self.python, self.imza, self.noter = python, imza, noter

    def run(self):
        from ..paketle import ortam
        cmd = [self.python or _varsayilan_python(), "-u", "-m", "hrysetup", "paketle",
               "--kaynak", self.kaynak, "--ad", self.ad, "--hedef", self.hedef,
               "--seviye", str(self.seviye), "--dil", self.dil, "--tema", self.tema,
               "--imza", self.imza or "-"]
        if self.noter:
            cmd += ["--noter-profil", self.noter]
        son, kuyruk = "", []
        try:
            env = ortam.alt_surec_ortam()
            env["PYTHONUNBUFFERED"] = "1"
            with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding="utf-8", errors="replace",
                                  env=env) as p:
                for satir in p.stdout:
                    satir = satir.rstrip()
                    if not satir:
                        continue
                    self.gunluk.emit(satir)
                    kuyruk = (kuyruk + [satir])[-8:]
                    if satir.startswith("TAMAM: "):
                        son = satir[len("TAMAM: "):]
            if p.returncode == 0 and son:
                self.bitti.emit(True, son, "")
            else:
                self.bitti.emit(False, "", "\n".join(kuyruk) or f"çıkış kodu {p.returncode}")
        except Exception as e:
            self.bitti.emit(False, "", str(e))


class AnaPencere(QMainWindow):
    def __init__(self):
        super().__init__()
        self.puil = "tr"            # paketleyici arayüz dili
        if _ROZET.exists():
            self.setWindowIcon(QIcon(str(_ROZET)))
        self.resize(900, 660)
        self.setStyleSheet(QSS)
        self._kur()

    @property
    def PM(self) -> dict:
        return P[self.puil]

    def _dil_degis(self, idx: int):
        yeni = "en" if idx == 1 else "tr"
        if yeni == self.puil:
            return
        # Alan değerlerini koru, arayüzü yeniden kur.
        durum = {
            "proje": self.proje.text(), "ad": self.ad.text(),
            "hedef": self.hedef.text(), "seviye": self.seviye.currentIndex(),
            "tema": self.tema.currentIndex(), "kurdil": self.kurdil.currentIndex(),
            "python": self.python.text(), "imza": self.imza.text(), "noter": self.noter.text(),
        }
        self.puil = yeni
        self._kur(durum)

    def _kur(self, durum: dict | None = None):
        M = self.PM
        self.setWindowTitle(M["pencere"])
        kok = QWidget()
        self.setCentralWidget(kok)
        d = QVBoxLayout(kok)
        d.setContentsMargins(22, 18, 22, 18)
        d.setSpacing(12)

        bar = QHBoxLayout()
        b = QLabel("HRYSetup")
        b.setObjectName("baslik")
        bar.addWidget(b)
        bar.addWidget(QLabel(M["altbaslik"]))
        bar.addStretch(1)
        bar.addWidget(QLabel(M["udil"]))
        self.uidil = QComboBox()
        self.uidil.addItems(["Türkçe", "English"])
        self.uidil.setCurrentIndex(0 if self.puil == "tr" else 1)
        self.uidil.setFixedWidth(110)
        self.uidil.currentIndexChanged.connect(self._dil_degis)
        bar.addWidget(self.uidil)
        d.addLayout(bar)

        sec = QHBoxLayout()
        sec.addWidget(QLabel(M["proje"]))
        self.proje = QLineEdit()
        self.proje.setPlaceholderText(M["proje_ipucu"])
        sec.addWidget(self.proje, 1)
        gozat = QPushButton(M["gozat"])
        gozat.setObjectName("ikincil")
        gozat.clicked.connect(self._proje_sec)
        sec.addWidget(gozat)
        d.addLayout(sec)

        self.ozet = QLabel(M["yok"])
        self.ozet.setObjectName("ipucu")
        d.addWidget(self.ozet)

        orta = QHBoxLayout()
        self.agac = QTreeWidget()
        self.agac.setColumnCount(2)
        self.agac.setHeaderLabels([M["dosya"], M["tur"]])
        self.agac.setColumnWidth(0, 420)
        orta.addWidget(self.agac, 3)

        sag = QVBoxLayout()
        sag.addWidget(QLabel(M["urun_adi"]))
        self.ad = QLineEdit()
        sag.addWidget(self.ad)
        sag.addWidget(QLabel(M["hedef"]))
        hbar = QHBoxLayout()
        self.hedef = QLineEdit(str(Path.home() / "Desktop"))
        hbar.addWidget(self.hedef, 1)
        hg = QPushButton("…")
        hg.setObjectName("ikincil")
        hg.clicked.connect(self._hedef_sec)
        hbar.addWidget(hg)
        sag.addLayout(hbar)
        sag.addWidget(QLabel(M["seviye"]))
        self.seviye = QComboBox()
        self.seviye.addItems([M["sev1"], M["sev2"], M["sev3"]])
        self.seviye.setCurrentIndex(1)       # Seviye 2 — önerilen
        sag.addWidget(self.seviye)
        sag.addWidget(QLabel(M["tema"]))
        self.tema = QComboBox()
        self.tema.addItems([M["tema_yesil"], M["tema_kirmizi"], M["tema_mavi"]])
        self.tema.setCurrentIndex(0)         # Yeşil — varsayılan
        sag.addWidget(self.tema)
        sag.addWidget(QLabel(M["kur_dili"]))
        self.kurdil = QComboBox()
        self.kurdil.addItems([M["dil_auto"], M["dil_tr"], M["dil_en"]])
        self.kurdil.setCurrentIndex(0)       # Otomatik
        sag.addWidget(self.kurdil)
        sag.addWidget(QLabel(M["python"]))
        self.python = QLineEdit(_varsayilan_python())
        sag.addWidget(self.python)
        sag.addWidget(QLabel(M["imza"]))
        self.imza = QLineEdit("-")
        sag.addWidget(self.imza)
        sag.addWidget(QLabel(M["noter"]))
        self.noter = QLineEdit()
        sag.addWidget(self.noter)
        sag.addStretch(1)
        self.paketle_dugme = QPushButton(M["paketle"])
        self.paketle_dugme.clicked.connect(self._paketle)
        self.paketle_dugme.setEnabled(False)
        sag.addWidget(self.paketle_dugme)
        sarmal = QWidget()
        sarmal.setLayout(sag)
        sarmal.setFixedWidth(312)
        orta.addWidget(sarmal, 1)
        d.addLayout(orta, 1)

        self.cubuk = QProgressBar()
        self.cubuk.setRange(0, 0)
        self.cubuk.hide()
        d.addWidget(self.cubuk)
        self.gunluk = QPlainTextEdit()
        self.gunluk.setReadOnly(True)
        self.gunluk.setFixedHeight(150)
        d.addWidget(self.gunluk)

        self.proje.textChanged.connect(self._proje_degisti)

        if durum:                            # dil değişiminde alanları geri yükle
            self.proje.setText(durum["proje"])
            self.ad.setText(durum["ad"])
            self.hedef.setText(durum["hedef"])
            self.seviye.setCurrentIndex(durum["seviye"])
            self.tema.setCurrentIndex(durum["tema"])
            self.kurdil.setCurrentIndex(durum["kurdil"])
            self.python.setText(durum["python"])
            self.imza.setText(durum["imza"])
            self.noter.setText(durum["noter"])

    # --- seçim ---
    def _proje_sec(self):
        d = QFileDialog.getExistingDirectory(self, self.PM["proje_sec"])
        if d:
            self.proje.setText(d)

    def _hedef_sec(self):
        d = QFileDialog.getExistingDirectory(self, self.PM["hedef_sec"], self.hedef.text())
        if d:
            self.hedef.setText(d)

    def _proje_degisti(self, yol: str):
        M = self.PM
        self.agac.clear()
        p = Path(yol)
        if not p.is_dir():
            self.ozet.setText(M["gecersiz"])
            self.paketle_dugme.setEnabled(False)
            return
        ozet, paket = tarama.tara(p, self.ad.text() or p.name)
        if not paket:
            self.ozet.setText(M["paket_yok"])
            self.paketle_dugme.setEnabled(False)
            return
        if not self.ad.text():
            # Varsayılan ad: ürünün kendi (spec'teki) adı — klasör adı yanıltıcı
            # olabilir (ör. 'HRY3D_Kurulum_1.1.2'); .app spec'ten adlanır.
            try:
                from ..paketle import surec
                self.ad.setText(surec.urun_adi_bul(p, p.name))
            except Exception:
                self.ad.setText(p.name)
        self.ozet.setText(M["ozet"].format(
            paket=paket, sif=ozet.sifreli, kb=ozet.sifreli_bayt / 1024,
            veri=ozet.veri, haric=ozet.haric))
        self._agac_doldur(p, paket)
        self.paketle_dugme.setEnabled(True)

    def _agac_doldur(self, kaynak: Path, paket: str):
        paket_dizin = kaynak / paket
        kok = QTreeWidgetItem([paket, ""])
        self.agac.addTopLevelItem(kok)
        dugumler = {paket_dizin: kok}
        for dosya in sorted(paket_dizin.rglob("*")):
            if "__pycache__" in dosya.parts:
                continue
            ebeveyn = dugumler.get(dosya.parent, kok)
            sinif = tarama.siniflandir_yol(dosya.relative_to(kaynak), paket) \
                if dosya.is_file() else ""
            etiket = tarama.SINIF_ETIKET.get(sinif, "") if dosya.is_file() else ""
            dugum = QTreeWidgetItem([dosya.name, etiket])
            if dosya.is_file() and sinif in tarama.SINIF_RENK:
                dugum.setForeground(1, QBrush(QColor(tarama.SINIF_RENK[sinif])))
            ebeveyn.addChild(dugum)
            if dosya.is_dir():
                dugumler[dosya] = dugum
        kok.setExpanded(True)

    # --- paketleme ---
    def _paketle(self):
        self.paketle_dugme.setEnabled(False)
        self.cubuk.show()
        self.gunluk.clear()
        self._gunluk(self.PM["basliyor"])
        seviye = self.seviye.currentIndex() + 1          # 0→1, 1→2, 2→3
        tema = _TEMA_ANAHTAR[self.tema.currentIndex()]
        dil = _DIL_ANAHTAR[self.kurdil.currentIndex()]
        self._isci = Paketleyici(self.proje.text(), self.ad.text(),
                                 self.hedef.text(), seviye, dil, tema,
                                 self.python.text().strip(), self.imza.text().strip(),
                                 self.noter.text().strip())
        self._isci.gunluk.connect(self._gunluk)
        self._isci.bitti.connect(self._bitti)
        self._isci.start()

    def _gunluk(self, m: str):
        self.gunluk.appendPlainText(m)

    def _bitti(self, basarili: bool, setup: str, hata: str):
        self.cubuk.hide()
        self.paketle_dugme.setEnabled(True)
        if basarili:
            self._gunluk(self.PM["tamam"].format(setup=setup))
        else:
            self._gunluk(self.PM["hata"].format(hata=hata))


def calistir(argv=None) -> int:
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setStyleSheet(QSS)
    if _ROZET.exists():
        app.setWindowIcon(QIcon(str(_ROZET)))
    pencere = AnaPencere()
    pencere.show()
    return app.exec()
