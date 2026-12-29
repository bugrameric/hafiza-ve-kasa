"""karne: cevabını bildiğin sorularla aramayı sınar. Doğru not ilk 5 sonuçta mı, kaçıncı sırada?

    python karne.py --klasor "C:/Notlarim" --sorular sorular.json

Aynı soruları düz kelime aramasına da sorar (kelimeler tam eşleşir, not bölünmez) ki fark görülsün.
Soru dosyasının biçimi: ornek/sorular.json
"""
import argparse
import datetime
import json
import sys
from pathlib import Path

import notbul


def sina(arama, sorular, tuzaklar):
    siralar = []
    for x in sorular:
        dogru = {d.casefold() for d in x["dogru"]}
        gelen = [yol.casefold() for yol, _, _ in arama.bul(x["soru"])]
        siralar.append(next((i for i, yol in enumerate(gelen, 1) if yol in dogru or Path(yol).name in dogru), 0))
    return {"ilk5": sum(s > 0 for s in siralar), "ilk1": siralar.count(1), "siralar": siralar,
            "tuzak_uyari": sum(notbul.eslesme(arama.bul(t)) != "iyi" for t in tuzaklar)}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Not aramasını cevabı bilinen sorularla sınar")
    notbul.secenekler(p)
    p.add_argument("--sorular", required=True)
    p.add_argument("--gecmis", help="Sonucun tarihli bir satır olarak ekleneceği dosya")
    a = p.parse_args()
    if not a.klasor:
        p.error("--klasor ver ya da NOTBUL_KLASOR ayarla")
    sinav = json.loads(Path(a.sorular).read_text(encoding="utf-8-sig"))
    sorular, tuzaklar = sinav["sorular"], sinav.get("tuzaklar", [])
    klasor, arama = notbul.ac(a.klasor, a.haric, not a.onbelleksiz)
    adlar = {ad.casefold() for yol, *_ in arama.notlar for ad in (yol, Path(yol).name)}
    kayip = sorted({d for x in sorular for d in x["dogru"] if d.casefold() not in adlar})
    if kayip:
        raise SystemExit("Bu notlar klasörde yok, soru dosyasını düzelt: " + ", ".join(kayip))
    # Düz arama: kelimenin tamamı, bütün not tek parça, yalnız gövde ve başlık.
    duz = notbul.Arama({yol: (notbul.ayikla(notbul.oku(klasor / yol), 99)[0], []) for yol, *_ in arama.notlar}, 99, 10**9)
    sonuc = {"notbul": sina(arama, sorular, tuzaklar), "düz kelime araması": sina(duz, sorular, [])}
    n = len(sorular)
    print(f"{len(arama.notlar)} not, {n} soru\n")
    for ad, s in sonuc.items():
        print(f"{ad:20} doğru not ilk 5'te {s['ilk5']}/{n}, ilk sırada {s['ilk1']}/{n}")
    if tuzaklar:
        print(f"\nCevabı notlarda olmayan {len(tuzaklar)} sorunun {sonuc['notbul']['tuzak_uyari']} tanesinde uyardı")
    for x, s in zip(sorular, sonuc["notbul"]["siralar"]):
        if not s:
            print("Bulunamadı:", x["soru"])
    if a.gecmis:
        satir = {"zaman": datetime.datetime.now().isoformat(timespec="minutes"), "soru": n, **sonuc}
        with open(a.gecmis, "a", encoding="utf-8") as f:
            f.write(json.dumps(satir, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
