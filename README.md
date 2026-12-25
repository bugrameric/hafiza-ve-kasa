# Hafıza ve Kasa

**Türkçe** · [English](README.en.md)

**Ajanın neyi neden yaptığını unutmamasını sağlayan ve Obsidian kasanızı koruyan küçük araçlar.** Her araç ayrı kurulur; yalnız istediğinizi alırsınız.

| Araç | Ne yapar |
| --- | --- |
| [Sistem Hafızası](sistem-hafizasi) | Kurduğunuz sistemlerin neden öyle kurulduğunu kartlarda tutar, sistem değişince ajana kartı güncelletir |
| [Kasa Koruması](kasa-korumasi) | Ajanın Obsidian kasanıza program, arşiv ve benzeri dosya koymasını engeller |
| [Eksik Bilgi](eksik-bilgi) | Ajanın notlarınızda arayıp bulamadığı soruları biriktirir; hangi notun eksik olduğunu görürsünüz |
| [Hatıra](hatira) | Yazdığınız mesajları biriktirir; ajan sonra okuyup hafızaya alınacakları size önerir |

## Kurulum

Claude Code'un terminal sürümünde; istemediğiniz satırı atlayın:

```text
claude plugin marketplace add bugrameric/hafiza-ve-kasa
claude plugin install sistem-hafizasi@hafiza-ve-kasa
claude plugin install kasa-korumasi@hafiza-ve-kasa
claude plugin install eksik-bilgi@hafiza-ve-kasa
claude plugin install hatira@hafiza-ve-kasa
```

Python 3.11 ya da üstü gerekir ve `python` komutu çalışmalıdır; ek paket gerekmez. Araçlar kurulunca kendiliğinden bir şey
yapmaz, önce ajana aşağıdaki cümleyi söyleyip ayarlarsınız. Betiklerin hiçbiri ağ ya da model çağrısı yapmaz.

## Sistem Hafızası

Başlatmak için: **"Sistem Hafızası'nı kur ve şu sistemimi kaydet."**

Her sistemin bir kartı olur: ne yapar, neden böyle kuruldu, ne denendi ve vazgeçildi, değiştirirken neye dikkat edilmeli.
Ajan kayıtlı bir dosyayı değiştirip kartı güncellemeden bitirmek isterse kanca onu bir kez durdurur ve kartı yazmasını ister.
Bir skill dosyası değiştiğinde de geçersiz kalan eski cümleleri ayıklamasını ister. Kartlar `~/.sistem-hafizasi` içindedir.

## Kasa Koruması

Başlatmak için: **"Kasa Koruması'nı kur, kasam şu klasörde: ..."**

- Hangi oturumda olursa olsun ajan kasaya not dışında dosya yazamaz (`.md`, `.canvas`, `.base`, `.csv`, `.txt` serbesttir).
- Oturum kasanın içinde açıldıysa indirme, kurulum, arşiv ve dosya dönüştürme (`pandoc`, `ffmpeg` gibi) komutları her hedef için
  engellenir. Ajan yazma izinli bir işçi ajan (`codex exec`, `agy`) ya da git worktree başlatmak isterse size sorulur.
- Komuttan sonra beliren yabancı dosyalar size bildirilir, silinmez.
- Resim ya da belirli klasörlere izin vermek için ajana söyleyin; ayar `~/.kasa-korumasi/ayar.json` dosyasındadır.

Bu bir kaza önlemidir, güvenlik duvarı değildir. Komutları metnine bakarak tanır, başka biçimde yazılan bir indirme geçebilir.
Kanca hata verirse izin verir.

## Eksik Bilgi

Başlatmak için: **"Eksik Bilgi'yi kur, notlarım şu klasörde: ..."**

Ajan notlarınızda arama yapınca kanca ona oturumda bir kez "bulamazsan soruyu yaz" der. Sonra "notlarımda ne eksik" diye
sorarsınız:

```text
Notlarda eksik kalan 2 soru (en çok aranan üstte):
- 3f9a1c02  Fatura hangi adrese kesiliyor?  [yok, 3 kez, son 2026-12-24]
- b81e44d7  Sunum hangi boyutta hazırlanıyor?  [yarım, 1 kez, son 2026-12-22]
```

Eksik olduğuna ajan karar verir; yazmayı unutabilir ya da var olan notu bulamamış olabilir. Sorular `~/.eksik-bilgi` içinde
düz metin durur. Bilinen anahtar ve parola biçimleri reddedilir, ama sağlık ya da para bilgisi gibi kişisel bir ayrıntı
soruya yazılırsa filtre bunu tanımaz.

## Hatıra

Başlatmak için: **"Hatıra toplamayı aç."** İncelemek için: **"Biriken mesajlara bak."**

Yalnız sizin yazdığınız mesajlar bu bilgisayarda, `~/.hatira` içinde 60 gün birikir. Siz isteyince ajan okur ve kalıcı
hafızaya alınabilecekleri kanıtıyla önerir; onaylamadığınız hiçbir şey yazılmaz. İncelenen mesajlar kuyruktan silinir.

- Mesajlar **düz metin** saklanır. Parola, anahtar, IBAN, kart ya da kimlik numarasına benzeyen mesaj hiç kaydedilmez, ama
  bu filtre her şeyi yakalayamaz.
- İçinde "kaydetme" geçen mesaj saklanmaz.
- İnceleme sırasında mesajlar, kullandığınız modele gider.
- Kapatmak için "Hatıra'yı durdur", birikenleri de silmek için "durdur ve sil" deyin.

## Codex'te kullanmak

Eklentiler Claude Code içindir. Codex'te betikler aynıdır, kancayı `~/.codex/hooks.json` dosyasına kendiniz eklersiniz ve
Codex'in `/hooks` ekranında onaylarsınız:

| Araç | Olay | Komut |
| --- | --- | --- |
| Kasa Koruması | `PreToolUse`, `PostToolUse`, `Stop` | `python "<yol>/kasa_korumasi.py" --host codex` |
| Sistem Hafızası | `Stop` | `python "<yol>/sistem_hafizasi.py" --app codex` |
| Eksik Bilgi | `PostToolUse` | `python "<yol>/eksik_bilgi.py" kanca` |
| Hatıra | `UserPromptSubmit` | `python "<yol>/hatira.py" kanca` |

Codex düzeni bu depodaki hâliyle gerçek Codex'te denenmedi.

## Denendiği yerler

Windows 10, Python 3.13 ve Claude Code 2.1.325. macOS ve Linux'ta denenmedi.

## Lisans

[MIT](LICENSE)
