"""Derlenmiş anahtar kasası (Seviye 2/3) — macOS (clang, ``.so``).

Paketleme anında rastgele bir AES-256 anahtarı üretilir ve bu anahtar, bir C
kaynak dosyasına **maskelenmiş** olarak gömülür; dosya makinedeki C derleyicisiyle
küçük bir yerel uzantıya (`anahtar_kasa*.so`) derlenir (Xcode Komut Satırı
Araçları clang'ı). Çalışma anında uzantı
anahtarı yeniden kurar ve döndürür.

Neden: anahtar hiçbir `.py`/`.pyc` içinde düz dizge olarak durmaz; kurulum
klasörünü tarayan ya da bytecode'u inceleyen biri anahtarı okuyamaz. (Dürüst
sınır: anahtar yine de uygulamanın içinde; çalışma anını izleyen bir uzman onu
elde edebilir. Kazanç, bunu önemsizden ciddi uğraşa çıkarmaktır — MIMARI.md.)

Maskeleme XOR + ikinci bir rastgele dizidir: zayıf ama amaç "düz dizge değil"
eşiğini aşmak; uzantının içinde derlenmiş olması asıl engeldir.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from . import ortam

_SABLON_C = r"""
#include <Python.h>
#include <string.h>

/* Maskelenmiş anahtar: calisma aninda G[i]^M[i] ile geri kurulur. */
static const unsigned char G[32] = { %(GIZLI)s };
static const unsigned char M[32] = { %(MASKE)s };

static PyObject *anahtar(PyObject *self, PyObject *Py_UNUSED(yok)) {
    unsigned char k[32];
    int i;
    for (i = 0; i < 32; i++) {
        k[i] = (unsigned char)(G[i] ^ M[i]);
    }
    PyObject *r = PyBytes_FromStringAndSize((const char *)k, 32);
    memset(k, 0, sizeof k);
    return r;
}

static PyMethodDef METOTLAR[] = {
    {"anahtar", anahtar, METH_NOARGS, "AES-256 anahtarini dondurur"},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef MODUL = {
    PyModuleDef_HEAD_INIT, "anahtar_kasa", NULL, -1, METOTLAR
};

PyMODINIT_FUNC PyInit_anahtar_kasa(void) {
    return PyModule_Create(&MODUL);
}
"""


# Seviye 3 — sertleştirilmiş kasa. İki fark:
#  1) Anahtar TEK değil ÜÇ maskeyle gizlenir (G ^ M ^ R); ikili dosyada
#     yan-yana "iki dizi XOR" örüntüsü görünmez.
#  2) Anti-debug: çalışma anı bir hata ayıklayıcıyla izleniyorsa (sysctl P_TRACED)
#     anahtar bozulur → çözme başarısız olur. Bu, "çalışma anını izleyen uzman"
#     saldırısını (dürüst sınırımız) pratikte belirgin zorlaştırır. (Opt-in; en
#     güçlü seviye. Kararlı bir saldırgan denetimi yamalayabilir, ama
#     eşik önemsizden ciddi tersine-mühendislik uğraşına çıkar.)
_SABLON_C_GUCLU = r"""
#include <Python.h>
#include <string.h>
#include <unistd.h>
#include <sys/types.h>
#include <sys/sysctl.h>

/* Uc katmanli maskeli anahtar: k[i] = G[i] ^ M[i] ^ R[i]. */
static const unsigned char G[32] = { %(GIZLI)s };
static const unsigned char M[32] = { %(MASKE)s };
static const unsigned char R[32] = { %(MASKE2)s };

/* macOS anti-debug: surec bir hata ayiklayiciyla izleniyorsa (lldb, dtrace -p ...)
   cekirdek P_TRACED bayragini koyar. Apple'in onerdigi denetim (QA1361). */
static int izleniyor(void) {
    int mib[4] = { CTL_KERN, KERN_PROC, KERN_PROC_PID, (int)getpid() };
    struct kinfo_proc bilgi;
    size_t boy = sizeof bilgi;
    memset(&bilgi, 0, sizeof bilgi);
    if (sysctl(mib, 4, &bilgi, &boy, NULL, 0) != 0) {
        return 0;
    }
    return (bilgi.kp_proc.p_flag & P_TRACED) != 0;
}

static PyObject *anahtar(PyObject *self, PyObject *Py_UNUSED(yok)) {
    unsigned char k[32];
    int i;
    /* Hata ayiklayici varsa anahtari boz (0xFF ile); cozme basarisiz olur. */
    unsigned char dbg = izleniyor() ? 0xFF : 0x00;
    for (i = 0; i < 32; i++) {
        k[i] = (unsigned char)(G[i] ^ M[i] ^ R[i] ^ dbg);
    }
    PyObject *r = PyBytes_FromStringAndSize((const char *)k, 32);
    memset(k, 0, sizeof k);
    return r;
}

static PyMethodDef METOTLAR[] = {
    {"anahtar", anahtar, METH_NOARGS, "AES-256 anahtarini dondurur"},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef MODUL = {
    PyModuleDef_HEAD_INIT, "anahtar_kasa", NULL, -1, METOTLAR
};

PyMODINIT_FUNC PyInit_anahtar_kasa(void) {
    return PyModule_Create(&MODUL);
}
"""


def _c_dizi(b: bytes) -> str:
    return ", ".join(str(x) for x in b)


def kasa_uret(cikti_dizin: Path, anahtar: bytes | None = None,
              seviye: int = 2) -> tuple[Path, bytes]:
    """Rastgele (ya da verilen) anahtar için `anahtar_kasa*.so` derler.

    ``seviye`` 3 ise sertleştirilmiş şablon (üç-maske + anti-debug) kullanılır;
    aksi halde standart Seviye 2 şablonu. Döndürür: (pyd_yolu, anahtar).
    """
    if anahtar is None:
        anahtar = os.urandom(32)
    if len(anahtar) != 32:
        raise ValueError("anahtar 32 bayt olmalı")
    maske = os.urandom(32)
    if seviye >= 3:
        maske2 = os.urandom(32)
        gizli = bytes(a ^ m ^ r for a, m, r in zip(anahtar, maske, maske2))
        c_kod = _SABLON_C_GUCLU % {"GIZLI": _c_dizi(gizli), "MASKE": _c_dizi(maske),
                                   "MASKE2": _c_dizi(maske2)}
    else:
        gizli = bytes(a ^ m for a, m in zip(anahtar, maske))
        c_kod = _SABLON_C % {"GIZLI": _c_dizi(gizli), "MASKE": _c_dizi(maske)}

    tmp = Path(tempfile.mkdtemp(prefix="hrysetup_kasa_"))
    (tmp / "anahtar_kasa.c").write_text(c_kod, encoding="utf-8")
    (tmp / "setup.py").write_text(textwrap.dedent("""
        from setuptools import setup, Extension
        setup(
            name="anahtar_kasa",
            ext_modules=[Extension("anahtar_kasa", ["anahtar_kasa.c"])],
        )
    """), encoding="utf-8")

    sonuc = subprocess.run(
        [*ortam.python_argv(), "setup.py", "build_ext", "--inplace"],
        cwd=str(tmp), capture_output=True, text=True,
        encoding="utf-8", errors="replace", env=ortam.alt_surec_ortam(),
    )
    if sonuc.returncode != 0:
        raise RuntimeError(
            "anahtar kasası derlenemedi (C derleyicisi gerekli: "
            "'xcode-select --install'):\n"
            + sonuc.stdout + "\n" + sonuc.stderr
        )
    pydler = list(tmp.glob("anahtar_kasa*.so"))
    if not pydler:
        raise RuntimeError("derleme bitti ama .so bulunamadı")
    cikti_dizin = Path(cikti_dizin)
    cikti_dizin.mkdir(parents=True, exist_ok=True)
    hedef = cikti_dizin / pydler[0].name
    hedef.write_bytes(pydler[0].read_bytes())
    return hedef, anahtar
