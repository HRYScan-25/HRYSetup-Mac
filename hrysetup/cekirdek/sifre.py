"""`.hry` dosya biçimi ve simetrik şifreleme (v2 — sertleştirilmiş).

Bir `.hry` dosyası, derlenmiş Python bytecode'unun (isteğe bağlı sıkıştırılmış)
AES-256-GCM ile şifrelenmiş halidir. Metin düzenleyicide açıldığında anlamsız
ikili veri görünür; GCM etiketi dosyanın değiştirilmediğini de doğrular.

Sertleştirme (v2) — tersine mühendisliği zorlaştırır:
  * **Modül başına ayrı anahtar.** Dosya, ana (master) anahtarla DEĞİL, ondan
    modülün nokta'lı adıyla türetilmiş anahtarla şifrelenir:
    ``k = HMAC-SHA256(master, "hry:<nokta.ad>")``. Böylece her modül bağımsız
    anahtarla korunur; tek bir türetilmiş anahtarın sızması diğer modülleri açmaz
    ve dosyalar tek bir "global AES-GCM bloğu" kalıbı sunmaz.
  * **Ada bağlı AAD.** Doğrulanan ek veri magic + modül adıdır; bir `.hry` başka
    bir modülün yuvasına taşınıp/yeniden adlandırılıp sahte içerik olarak
    yüklenemez (çözme, yalnız doğru ad verildiğinde çalışır).
Dürüst sınır değişmedi: master anahtar yine uygulama içinde (kasada); çalışma
anını izleyen bir uzman onu elde edebilir. Kazanç, statik/kısmi saldırıların
eşiğini belirgin yükseltmektir (MIMARI.md).

Biçim (bayt sırası):
    0..4    "HRY1"            başlık (sihir)
    4       sürüm (2)
    5       bayrak            bit0: gövde zlib ile sıkıştırıldı
    6..18   nonce (12 bayt)   her dosyaya rastgele
    18..    şifreli gövde     AES-256-GCM (16 baytlık doğrulama etiketi dahil)
            anahtar: HMAC-SHA256(master, "hry:<ad>")   AAD: "HRY1\\0<ad>"
"""

from __future__ import annotations

import hashlib
import hmac
import os
import struct
import zlib

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

BASLIK = b"HRY1"
SURUM = 2

ANAHTAR_BOYU = 32  # AES-256
NONCE_BOYU = 12

BAYRAK_SIKISTIR = 0b0000_0001


class HryBicimHatasi(ValueError):
    """`.hry` başlığı tanınmadı ya da bozuk."""


def modul_anahtari(master: bytes, ad: str) -> bytes:
    """Master anahtardan modüle özgü AES anahtarı türetir (HMAC-SHA256).

    Yalnız stdlib (hmac+hashlib) kullanır: donmuş çalışma kancasına ek bağımlılık
    (cryptography-HKDF) gerekmez. ``ad`` modülün nokta'lı adıdır.
    """
    if len(master) != ANAHTAR_BOYU:
        raise ValueError(f"master {ANAHTAR_BOYU} bayt olmalı, {len(master)} geldi")
    return hmac.new(master, ("hry:" + ad).encode("utf-8"), hashlib.sha256).digest()


def _aad(ad: str) -> bytes:
    return BASLIK + b"\x00" + ad.encode("utf-8")


def paketle(bytecode: bytes, anahtar: bytes, *, ad: str, sikistir: bool = True) -> bytes:
    """Marshal'lanmış bytecode'u şifreli `.hry` gövdesine dönüştürür.

    ``anahtar`` master anahtardır; dosya anahtarı ``ad``'dan türetilir (bkz.
    modül_anahtari). ``ad`` modülün nokta'lı kimliğidir (AAD'ye de bağlanır).
    """
    k = modul_anahtari(anahtar, ad)
    bayrak = 0
    govde = bytecode
    if sikistir:
        sik = zlib.compress(bytecode, 9)
        if len(sik) < len(bytecode):
            govde, bayrak = sik, bayrak | BAYRAK_SIKISTIR
    nonce = os.urandom(NONCE_BOYU)
    sifreli = AESGCM(k).encrypt(nonce, govde, _aad(ad))
    return BASLIK + struct.pack("BB", SURUM, bayrak) + nonce + sifreli


def coz(ham: bytes, anahtar: bytes, *, ad: str) -> bytes:
    """Şifreli `.hry` gövdesini marshal'lanmış bytecode'a geri döndürür.

    ``anahtar`` master'dır; dosya anahtarı ``ad``'dan türetilir. Yanlış ad GCM
    doğrulamasını düşürür (ada bağlı AAD + ada bağlı anahtar).
    """
    if ham[:4] != BASLIK:
        raise HryBicimHatasi("geçersiz .hry başlığı")
    surum, bayrak = struct.unpack("BB", ham[4:6])
    if surum != SURUM:
        raise HryBicimHatasi(f"desteklenmeyen .hry sürümü: {surum}")
    k = modul_anahtari(anahtar, ad)
    nonce = ham[6:6 + NONCE_BOYU]
    sifreli = ham[6 + NONCE_BOYU:]
    govde = AESGCM(k).decrypt(nonce, sifreli, _aad(ad))
    if bayrak & BAYRAK_SIKISTIR:
        govde = zlib.decompress(govde)
    return govde
