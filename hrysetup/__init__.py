"""HRYSetup-Mac — HRYSoftware ekosistemi için güvenilir, hızlı, şifreli macOS
paketleme aracı (imzalı ``.app`` + temalı DMG).

Kurulum klasöründe firmanın kaynak kodu açıkta kalmasın diye; `.py` modülleri
şifreli `.hry` dosyalarına dönüştürülür, uygulama bunları özel bir içe-aktarma
mekanizmasıyla (bkz. ``hrysetup.calisma_zamani``) doğrudan çalıştırır.

HRYSetup'ın kendisi açık kaynaktır: güç ve sınırları şeffaftır. Şifre çözme
anahtarı dağıtılan uygulamanın içinde bulunmak zorunda olduğundan bu, kararlı
bir tersine-mühendise karşı kırılamaz bir şifreleme değil, ciddi bir caydırıcı
katmandır (ayrıntı: MIMARI.md "Dürüstlük notu").
"""

__version__ = "0.1-mac"
__surum__ = __version__
