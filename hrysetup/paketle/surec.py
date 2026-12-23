"""Paketleme süreci (macOS) — kaynaktan donmuş, şifreli ``.app``'e ve DMG'ye.

Faz 1 (dist_uret): ürünün kendi macOS spec'iyle ``.app`` üret, firma kaynağını
                   `.app` içinde `.hry`'ye çevir, anahtar kasasını (``.so``) göm,
                   iç-test kapısından geçir.
Faz 2 (paketle_urun): ``.app``'i temizle + imzala (+ isteğe bağlı noter onayı) ve
                   temalı DMG'ye sar (bkz. ``dmg.py``).
"""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from ..cekirdek import derle
from . import bagimlilik, donuklastirici, kasa_derle

_PAKET_DISI = {
    "build", "tests", "testler", "installer", "docs", "scratch", "scratch_out2",
    ".git", ".pytest_cache", "__pycache__", "dist", "cikti", "paket",
}

# Ana paket dışında, firma IP'si taşıyan ek üst-düzey paketler (ürüne özel).
# Örn. HRYScan `prototip/hrykaz`'ı sys.path'e ekleyip `hrykaz` olarak import eder;
# o da şifrelenmeli, yoksa PYZ'ye açık bytecode olarak sızar.
EK_PAKETLER = {"HRYScan": ["hrykaz"]}


class HenuzHazirDegil(RuntimeError):
    """İstenen adım henüz bu fazda uygulanmadı."""


def firma_paketi(kaynak: Path, ad: str) -> str:
    """Kaynak klasöründeki firma kök paketini (üst-düzey, __init__.py'li) bulur."""
    adaylar = [
        p.name for p in kaynak.iterdir()
        if p.is_dir() and (p / "__init__.py").exists()
        and p.name not in _PAKET_DISI and not p.name.startswith(".")
    ]
    if not adaylar:
        raise RuntimeError(f"{kaynak} içinde Python paketi bulunamadı")
    if len(adaylar) == 1:
        return adaylar[0]
    # Birden fazlaysa ada en çok benzeyeni seç (ör. HRYPostprocess→hrypostproses)
    sade = ad.lower().replace(" ", "")
    for a in adaylar:
        if a.lower().replace("_", "") in sade or sade in a.lower():
            return a
    raise RuntimeError(f"Birden fazla paket bulundu, hangisi belirsiz: {adaylar}")


def surum_bul(kaynak: Path, paket: str) -> str:
    """Ürünün GERÇEK sürümü — firmanın kendi kaynağından, öncelik sırasıyla.

    Dikkat: üretilmiş `*_V*.dmg` / `*_Setup_v*.exe` adlarına GÜVENİLMEZ (ör. HRYScan şeması
    26.4.x → 3.1.0 değişti; eski ad yanıltır). Kaynak esastır.
    """
    import re
    # 0) <paket>/version.py : APP_VERSION = "x.y.z"  (HRY3D — en güncel/yetkili kaynak)
    vp = kaynak / paket / "version.py"
    if vp.exists():
        m = re.search(r'^\s*APP_VERSION\s*=\s*["\']([^"\']+)["\']',
                      vp.read_text("utf-8"), re.M)
        if m:
            return m.group(1)
    # 1) <paket>/ortak/surum.py : SURUM = "x.y.z"  (HRYCad, HRYScan)
    sp = kaynak / paket / "ortak" / "surum.py"
    if sp.exists():
        m = re.search(r'^\s*SURUM\s*=\s*["\']([^"\']+)["\']',
                      sp.read_text("utf-8"), re.M)
        if m:
            return m.group(1)
    # 2) <paket>/__init__.py : __version__  (HRYPostprocess)
    ini = kaynak / paket / "__init__.py"
    if ini.exists():
        m = re.search(r'__version__\s*=\s*["\']([^"\']+)["\']', ini.read_text("utf-8"))
        if m:
            return m.group(1)
    # 3) pyproject [project].version
    pp = kaynak / "pyproject.toml"
    if pp.exists():
        try:
            s = tomllib.loads(pp.read_text(encoding="utf-8")).get("project", {}).get("version")
            if s:
                return str(s)
        except Exception:
            pass
    # 4) build|paket/surum_bilgisi.txt : ProductVersion  (HRY3D)
    for yer in ("build", "paket"):
        sb = kaynak / yer / "surum_bilgisi.txt"
        if sb.exists():
            m = re.search(r"ProductVersion['\"]?\s*,\s*['\"]([0-9][0-9.]*)['\"]",
                          sb.read_text("utf-8"))
            if m:
                return m.group(1)
    return "1.0"


def giris_noktasi(kaynak: Path, paket: str) -> tuple[str, str]:
    """(modül, işlev) giriş noktası — pyproject [project.scripts] ya da varsayılan."""
    pp = kaynak / "pyproject.toml"
    if pp.exists():
        try:
            veri = tomllib.loads(pp.read_text(encoding="utf-8"))
            betikler = veri.get("project", {}).get("scripts", {})
            if betikler:
                hedef = next(iter(betikler.values()))  # "mod:func"
                if ":" in hedef:
                    m, f = hedef.split(":", 1)
                    return m, f
        except Exception:
            pass
    return f"{paket}.__main__", "main"


def firma_paketleri(kaynak: Path, ad: str) -> list[str]:
    """Şifrelenecek firma üst-düzey paketleri: ana paket + ürüne özel ekler."""
    ana = firma_paketi(kaynak, ad)
    return [ana] + [p for p in EK_PAKETLER.get(ad, []) if p != ana]


def urun_spec_bul(kaynak: Path, ad: str) -> Path | None:
    """Ürünün kendi macOS PyInstaller spec'ini bulur (build/ ya da paket/ içinde).

    Adında ``mac`` geçen spec'ler önceliklidir (ör. ``HRY3D_mac.spec``: BUNDLE →
    ``.app``). Yoksa diğer spec'lere düşülür (ürün tek spec'le iki platformu
    çözüyorsa); spec'te BUNDLE yoksa ``.app`` oluşmaz ve paketleme hata verir.
    """
    tum = [
        p for p in kaynak.rglob("*.spec")
        if not any(parca in _PAKET_DISI_SPEC for parca in p.parts)
    ]
    mac = [p for p in tum if "mac" in p.name.lower()]
    adaylar = mac or tum
    if not adaylar:
        return None
    for p in adaylar:                      # tam ad eşleşmesi
        if p.stem.lower() == ad.lower():
            return p
    for p in adaylar:                      # kısmi
        if ad.lower() in p.stem.lower():
            return p
    return adaylar[0]


def urun_adi_bul(kaynak: Path, ad_varsayilan: str) -> str:
    """Ürünün GERÇEK adı — kendi spec'indeki EXE ``name=``'den (ör. 'HRY3D').

    Paketleyici GUI'nin varsayılan ad alanı için: klasör adı yanıltıcı olabilir
    (ör. 'HRY3D_Kurulum_1.1.2'); oysa kurulan exe ürünün spec'inden adlanır
    (HRY3D.app). Varsayılanı spec adına çekmek kayıt/kısayol adlarını da
    tutarlı kılar. Spec yoksa firma paketine, o da yoksa klasör adına düşer.
    """
    import re
    spec = urun_spec_bul(kaynak, ad_varsayilan)
    if spec:
        try:
            m = re.search(r'name\s*=\s*["\']([^"\']+)["\']', spec.read_text("utf-8"))
            if m:
                return m.group(1)
        except Exception:
            pass
    try:
        return firma_paketi(kaynak, ad_varsayilan)
    except Exception:
        return ad_varsayilan


def _dist_urun_bul(dist: Path) -> Path:
    """dist/ içindeki ``.app`` paketini döndürür."""
    adaylar = [d for d in dist.iterdir() if d.is_dir() and d.suffix == ".app"]
    if not adaylar:
        raise RuntimeError(
            f"dist içinde .app yok: {dist} — ürünün macOS spec'inde BUNDLE(...) olmalı")
    return adaylar[0]


def app_bilgi(app: Path) -> dict:
    """``.app``'in Info.plist sözlüğü."""
    with open(app / "Contents" / "Info.plist", "rb") as f:
        return plistlib.load(f)


def app_exe(app: Path) -> Path:
    """``.app``'in ana çalıştırılabiliri (Contents/MacOS/<CFBundleExecutable>)."""
    ad = app_bilgi(app).get("CFBundleExecutable") or app.stem
    return app / "Contents" / "MacOS" / ad


def ic_dizin(app: Path) -> Path:
    """Donmuş uygulamanın ``sys._MEIPASS`` kökü: ``Contents/Frameworks``.

    PyInstaller 6 BUNDLE, Python/veri ağaçlarını ``Contents/Resources``'a koyup
    ``Frameworks``'ten simgesel bağla gösterir (kod imzası için). Firma ``.hry``
    ağacı da bu düzene uyar.
    """
    return app / "Contents" / "Frameworks"


def _paket_kok(app: Path, pkg: str) -> Path:
    """Firma paketinin ``.app`` içindeki GERÇEK dizini (Resources tarafı).

    Yoksa ``Resources/<pkg>`` oluşturulur ve ``Frameworks/<pkg>`` ondan bağlanır.
    """
    fw = ic_dizin(app) / pkg
    if fw.is_symlink() or fw.exists():
        return fw.resolve()
    res = app / "Contents" / "Resources" / pkg
    res.mkdir(parents=True, exist_ok=True)
    fw.symlink_to(os.path.relpath(res, fw.parent))
    return res


def _kaynak_paket_dizin(kaynak: Path, pkg: str) -> Path | None:
    """Kaynak ağacında `pkg` üst-düzey paketinin dizinini bulur (en sığ eşleşme)."""
    adaylar = [p.parent for p in kaynak.rglob("__init__.py")
               if p.parent.name == pkg and "__pycache__" not in p.parent.parts]
    if not adaylar:
        return None
    return min(adaylar, key=lambda p: len(p.parts))


def _sifrele_dist(dist_urun: Path, kaynak: Path, paketler: list[str], anahtar: bytes) -> int:
    """Firma kaynağını TAM olarak .hry'ye çevirip donmuş ağaca yazar.

    Üçüncü-parti bağımlılıklar PyInstaller analiziyle gelir; firma kodunun kendisi
    ise burada KAYNAKTAN eksiksiz şifrelenir (statik analizin atladığı dinamik
    importlar dahil). Donmuş ağaçtaki açık firma .py/.pyc temizlenir; PYZ'ye sızma
    module_collection_mode='py' ile zaten engellenir.
    """
    toplam = 0
    for pkg in paketler:
        hedef_kok = _paket_kok(dist_urun, pkg)
        # 1) PyInstaller'ın bıraktığı açık firma .py/.pyc temizle
        if hedef_kok.exists():
            for py in list(hedef_kok.rglob("*.py")):
                py.unlink()
            for pyc in list(hedef_kok.rglob("*.pyc")):
                pyc.unlink()
            for pcd in list(hedef_kok.rglob("__pycache__")):
                if pcd.is_dir():
                    shutil.rmtree(pcd, ignore_errors=True)
        # 2) Kaynaktaki HER firma .py -> .hry (eksiksiz)
        kaynak_kok = _kaynak_paket_dizin(kaynak, pkg)
        if not kaynak_kok:
            if pkg == paketler[0]:
                raise RuntimeError(f"firma kaynak paketi bulunamadı: {pkg}")
            continue
        for py in sorted(kaynak_kok.rglob("*.py")):
            if "__pycache__" in py.parts:
                continue
            rel = py.relative_to(kaynak_kok)
            parts = list(rel.with_suffix("").parts)
            if parts and parts[-1] == "__init__":
                parts = parts[:-1]
            kimlik = ".".join([pkg] + parts)
            hedef = hedef_kok / rel.with_suffix(".hry")
            hedef.parent.mkdir(parents=True, exist_ok=True)
            derle.dosya_hry(py, hedef, anahtar, modul_kimligi=kimlik)
            toplam += 1
    return toplam


def dist_uret(*, kaynak: Path, ad: str, is_kok: Path, gunluk: Path,
              seviye: int = 2) -> Path:
    """Faz 1: ürünün kendi spec'iyle tam analiz, firma kaynağını .hry'ye çevir.

    ``seviye`` şifreleme gücünü belirler (hepsinde ``.hry`` AES-256-GCM v2):
      1 — Hızlı: anahtar çalışma kancasında maskeli gömülü; C derleyici gerekmez.
      2 — Dengeli (önerilen): anahtar derlenmiş C kasasında (``anahtar_kasa*.so``).
      3 — En güçlü: C kasası üç-maske + anti-debug ile sertleştirilir.
    """
    paketler = firma_paketleri(kaynak, ad)
    spec = urun_spec_bul(kaynak, ad)
    if spec is None:
        raise RuntimeError(
            f"{ad} için PyInstaller spec bulunamadı. HRYSetup, ürünün mevcut "
            f"(çalışan) macOS paketleme spec'ini yeniden kullanır; {kaynak} altında "
            f"*.spec yok.")
    _ikon_hazirla(kaynak)
    print(f"  firma paketleri: {', '.join(paketler)}")
    print(f"  ürün spec      : {spec.relative_to(kaynak)}")

    is_kok.mkdir(parents=True, exist_ok=True)
    kasa_dizin = is_kok / "kasa"
    kanca_dizin = is_kok / "kanca"
    kanca_dizin.mkdir(parents=True, exist_ok=True)
    dist = is_kok / "dist"
    work = is_kok / "work"

    # 1) Anahtar — seviyeye göre
    if seviye <= 1:
        import os
        kasa_pyd, anahtar = None, os.urandom(32)
        print("  seviye 1       : anahtar kancaya gömülü (C derleyici yok)")
    else:
        kasa_pyd, anahtar = kasa_derle.kasa_uret(kasa_dizin, seviye=seviye)
        etiket = "sertleştirilmiş, anti-debug" if seviye >= 3 else "standart"
        print(f"  anahtar kasası : {kasa_pyd.name} "
              f"({kasa_pyd.stat().st_size/1024:.1f} KB) [seviye {seviye} — {etiket}]")

    # 2) Firma kodunun TÜM dış bağımlılıkları (AST) — firma paketleri hariç
    #    (module_collection_mode='py' firma importlarını izlemez; açıkça eklenmeli).
    firma_kok = set(paketler) | {p.split(".")[0] for p in paketler}
    gizli: set[str] = set()
    for pkg in paketler:
        pdir = _kaynak_paket_dizin(kaynak, pkg)
        if pdir:
            gizli |= set(bagimlilik.dis_bagimliliklar(pdir, pkg))
    ek_gizli = sorted(x for x in gizli if x.split(".")[0] not in firma_kok)
    print(f"  firma dış bağ. : {len(ek_gizli)} modül (gizli import olarak eklendi)")

    # 3) Çalışma kancası (.hry çözücü) + analiz kancası (kasa + cryptography + gizli)
    rt_hook = is_kok / "_hry_kanca.py"
    rt_hook.write_text(
        donuklastirici.calisma_kancasi_uret(
            paketler, gomulu_anahtar=(anahtar if seviye <= 1 else None)),
        encoding="utf-8")
    ana = paketler[0]
    (kanca_dizin / f"hook-{ana}.py").write_text(
        donuklastirici.hook_dosyasi_uret(kasa_pyd, ek_gizli), encoding="utf-8")

    # 4) Ürün spec'ini yeniden kullan (tam bağımlılık analizi) + enjeksiyon
    spec_metin = donuklastirici.spec_yamala(
        spec, kanca_dizin=kanca_dizin, rt_hook=rt_hook, mcm_paketler=paketler)
    spec_yolu = is_kok / f"{ad}_hry.spec"
    spec_yolu.write_text(spec_metin, encoding="utf-8")
    print(f"  yamalı spec    : {spec_yolu.name}  (module_collection_mode=py)")

    # 5) Donuklaştır — PyInstaller tüm bağımlılıkları kendi analiziyle toplar
    print(f"  donuklaştırma başlıyor (günlük: {gunluk}) …")
    donuklastirici.donuklastir(spec_yolu=spec_yolu, dist=dist, work=work, gunluk=gunluk)

    dist_urun = _dist_urun_bul(dist)
    print(f"  dist ürün      : {dist_urun.name}")

    # 6) Firma kaynağını donmuş ağaçta .hry'ye çevir (kaynaktan tam), .py/.pyc sil
    n = _sifrele_dist(dist_urun, kaynak, paketler, anahtar)
    print(f"  şifrelenen     : {n} modül -> .hry")

    _dogrula_sifreli(dist_urun, paketler)

    # 7) İç-test kapısı: TÜM firma .hry modüllerini donmuş uygulamada içe aktar.
    #    Eksik bağımlılık (ör. reportlab.platypus.tableofcontents) burada yakalanır;
    #    bozuk DMG ÜRETİLMEZ. (CLI/GUI dahil her paketleme buradan geçer.)
    _ic_test(dist_urun, is_kok)
    return dist_urun


def _ikon_hazirla(kaynak: Path) -> None:
    """Ürün spec'inin beklediği ``build/icon.icns`` yoksa ``assets/icon.png``'den üretir.

    (HRY3D spec'i simgeyi ``build/icon.icns``'den okur; temiz bir klonda o dosya yoktur.)
    """
    icns = kaynak / "build" / "icon.icns"
    png = kaynak / "assets" / "icon.png"
    if icns.exists() or not png.exists():
        return
    import tempfile
    iset = Path(tempfile.mkdtemp(prefix="hrysetup_ikon_")) / "icon.iconset"
    iset.mkdir(parents=True)
    for b in (16, 32, 128, 256, 512):
        for olcek, ek in ((1, ""), (2, "@2x")):
            subprocess.run(["sips", "-z", str(b * olcek), str(b * olcek), str(png),
                            "--out", str(iset / f"icon_{b}x{b}{ek}.png")],
                           capture_output=True, check=True)
    icns.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["iconutil", "-c", "icns", str(iset), "-o", str(icns)], check=True)
    print(f"  simge          : {icns.relative_to(kaynak)} üretildi (assets/icon.png)")


def _ic_test(dist_urun: Path, is_kok: Path) -> None:
    """Donmuş uygulamada firma .hry modüllerini içe aktararak eksik bağımlılık arar."""
    exe = app_exe(dist_urun)
    gunluk = is_kok / "ic_test.txt"
    if gunluk.exists():
        gunluk.unlink()
    ortam = dict(os.environ, HRY_ICE_TEST="1", HRY_ICE_LOG=str(gunluk), PYTHONUTF8="1",
                 PYTHONNOUSERSITE="1")
    for k in ("PYTHONPATH", "PYTHONHOME"):
        ortam.pop(k, None)
    sonuc = subprocess.run([str(exe)], env=ortam)
    rapor = gunluk.read_text("utf-8").strip() if gunluk.exists() else "(günlük yok)"
    if sonuc.returncode != 0:
        hatalar = "\n".join(s for s in rapor.splitlines() if s.startswith("HATA"))
        raise RuntimeError(
            "İç-test başarısız: donmuş uygulamada eksik bağımlılık var "
            "(bozuk DMG üretilmedi).\n" + (hatalar or rapor))
    print(f"  iç-test        : {rapor.splitlines()[-1] if rapor else 'OK'} (eksik bağ. yok)")


# urun_spec_bul'un atlayacağı dizinler (ürünün kendi derleme çıktıları):
_PAKET_DISI_SPEC = {"__pycache__", "dist", "build_out", "cikti", "work"}


def _dogrula_sifreli(dist_urun: Path, paketler: list[str]) -> None:
    """Donmuş ağaçta firma paketlerinde .py/.pyc kalmadığını doğrular."""
    ic = ic_dizin(dist_urun)
    ana = paketler[0]
    for pkg in paketler:
        kok = (ic / pkg).resolve()
        if not kok.exists():
            if pkg == ana:
                raise RuntimeError(f"beklenen şifreli ağaç yok: {kok}")
            continue
        kacak = list(kok.rglob("*.py")) + list(kok.rglob("*.pyc"))
        if kacak:
            raise RuntimeError(f"firma açık kaynak sızmış ({pkg}): {kacak[:3]}")
        if not list(kok.rglob("*.hry")):
            raise RuntimeError(f"{pkg}: .hry dosyası bulunamadı")
    print("  doğrulama      : firma tarafı temiz (0 .py/.pyc, .hry var)")


def urun_ikon_bul(kaynak: Path, paket: str) -> Path | None:
    """Ürünün kendi macOS simgesi (.icns; yoksa .png) — DMG birim simgesi için."""
    pdir = _kaynak_paket_dizin(kaynak, paket)
    adaylar: list[Path] = [kaynak / "build" / "icon.icns"]
    for kok in ([pdir] if pdir else []) + [kaynak]:
        for alt in ("varliklar", "assets"):
            for ad in ("icon.icns", "hry.icns", "icon.png", "hry.png"):
                adaylar.append(kok / alt / ad)
    for a in adaylar:
        if a.exists():
            return a
    return None


def paketle_urun(*, kaynak: Path, ad: str, hedef: Path, seviye: int = 2,
                 dil: str = "auto", tema: str = "yesil", imza: str = "-",
                 noter_profil: str | None = None) -> Path:
    is_kok = Path(__file__).resolve().parents[2] / "cikti" / ad
    gunluk = is_kok / "donuklastirma.log"
    paket = firma_paketi(kaynak, ad)
    surum = surum_bul(kaynak, paket)
    print(f"  sürüm          : {surum}   python: {sys.version.split()[0]} ({sys.executable})")
    dist_urun = dist_uret(kaynak=kaynak, ad=ad, is_kok=is_kok, gunluk=gunluk,
                          seviye=seviye)
    urun_ikon = urun_ikon_bul(kaynak, paket)
    print(f"  donmuş uygulama: {dist_urun}")
    print(f"  ürün simgesi   : {urun_ikon if urun_ikon else '(bulunamadı)'}")
    # Faz 2 — temizle + imzala + temalı DMG:
    from . import dmg
    return dmg.dmg_uret(app=dist_urun, ad=ad, surum=surum, hedef=hedef, is_kok=is_kok,
                        paketler=firma_paketleri(kaynak, ad), urun_ikon=urun_ikon,
                        dil=dil, tema=tema, imza=imza, noter_profil=noter_profil)
