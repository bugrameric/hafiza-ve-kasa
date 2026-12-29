"""notbul: Markdown notlarında günlük Türkçe soruyla arama. Notlara yazmaz; internet, model ya da kurulum istemez.

    python notbul.py --klasor "C:/Notlarim" "geçen ay modemi nasıl düzeltmiştim"
    python notbul.py --klasor "C:/Notlarim" --haric "Günlük" --json "soru"

--klasor yerine NOTBUL_KLASOR ortam değişkeni de kullanılabilir.
"""
import argparse
import hashlib
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

HARF = 5              # her kelimenin karşılaştırılan ilk harf sayısı: "dosyasını" ve "dosya" aynı sayılır
BASLIK, IFADE = 3, 2  # başlıkta ve "Böyle de sorulur" satırında geçen kelimenin ağırlığı
PARCA = 120           # bir parçadaki kelime sayısı; parçalar yarı yarıya örtüşür
K1, B, EN_KISA = 1.2, 0.5, 40
ZAYIF = 0.5           # ilk sonuç sorudaki ayırt edici kelimelerin yarısından azını karşılıyorsa uyarır
AKSAN = str.maketrans("çğıöşüâîûə", "cgiosuaiue", "\u0307")
KELIME = re.compile(r"[a-z0-9]+")
IFADE_SATIRI = re.compile(r"^(?:Böyle de sorulur|Anahtar sözcükler):(.*)$", re.M)
UST_BILGI = re.compile(r"\A---\r?\n.*?\n---[ \t]*(?:\r?\n|\Z)", re.S)
# Üst bilgisinde özel ya da güvenilmez denen not ve adı bunlardan birini içeren klasör hiç okunmaz.
OZEL_NOT = re.compile(r"^(?:visibility:\s*[\"']?(?:private|gizli|ozel)\b|(?:private|gizli|ozel):\s*[\"']?(?:true|evet|yes)\b"
                      r"|trust:\s*[\"']?untrusted\b|(?:tags?|etiket(?:ler)?):.*(?<![\w/])(?:private|gizli|ozel)(?=\s*(?:[,\]\"'/]|$)))"
                      r"|^(?:tags?|etiket(?:ler)?):[ \t]*\n(?:[ \t]*-.*\n)*?[ \t]*-[ \t]*[\"'#]*(?:private|gizli|ozel)(?=[ \t]*(?:[\"'/]|$))", re.M)
OZEL_KLASOR = re.compile(r"(?<![a-z])(?:kasa|sifre|parola|kimlik|finans|musteri|vergi|fatura|maas|ozel|gizli|private|secret"
                         r"|password|credential)(?:s|ler|lar)?(?![a-z])")
# Konuyu göstermeyen soru kelimeleri, bağlaçlar ve yardımcı fiiller. Aksansız yazılır.
DOLGU = frozenset("""
a an the is are was were what which who when where how why of to in on at for from with and or do does did
ve veya ya da de ta te ile icin gibi kadar gore ama fakat ancak cunku ki mi mu ne neyi neye neler nelere nedir
neydi neden niye nicin nasil nasildi hangi hangisi hangileri kim kimi kac kacti nerede nereye nereden bir bu su o
bunu sunu onu bunlar benim bizim senin ben biz sen siz bana bize var yok vardi yoktu yoksa olan olarak oldu oluyor
olur olmus olsun olmali olmaliydi olmasin cok daha en her hic sey seyi seyler diye zaman sonra once simdi artik
hala bile sadece yalniz yap yaptik yaptim yapti yapiyoruz yapiyorum yapiyor yapmak yapmali yapmaliyim yapacagim
yapacak yapmistik yapmistim yaptigim yaptigimiz yapilir yapilan etmek etti ettik eden ederken etmeliyim ediyor
istiyorum lazim gerek gerekir gerekiyor ilgili hakkinda iste isi
""".split())


def sade(metin):
    """Küçük harf ve aksansız metin."""
    metin = metin.casefold().translate(AKSAN)
    if metin.isascii():
        return metin
    return "".join(c for c in unicodedata.normalize("NFKD", metin) if not unicodedata.combining(c))


def kelimeler(metin, harf=HARF):
    return [w if w.isdigit() else w[:harf] for w in KELIME.findall(sade(metin)) if len(w) > 1 and w not in DOLGU]


def oku(yol):
    return yol.read_text(encoding="utf-8-sig", errors="replace")


def ozel(metin):
    ust = UST_BILGI.match(metin)
    return bool(ust and OZEL_NOT.search(sade(ust.group()).replace("\r", "")))


def ayikla(metin, harf=HARF):
    """Notun gövde kelimeleri ve 'Böyle de sorulur' / 'Anahtar sözcükler' satırlarının kelimeleri."""
    metin = UST_BILGI.sub("", metin)
    return kelimeler(IFADE_SATIRI.sub("", metin), harf), kelimeler(" ".join(IFADE_SATIRI.findall(metin)), harf)


def not_dosyalari(klasor, haric=()):
    """Klasördeki .md dosyaları. Noktayla başlayan, adı `haric` listesinde ya da OZEL_KLASOR'e uyan klasörler okunmaz."""
    disarida = {sade(h).strip("/\\ ") for h in haric}
    for kok, altlar, dosyalar in os.walk(klasor):
        altlar[:] = sorted(a for a in altlar if not a.startswith(".") and sade(a) not in disarida
                           and not OZEL_KLASOR.search(sade(a)))
        for ad in sorted(dosyalar):
            if ad.lower().endswith(".md") and sade(ad) not in disarida and sade(ad[:-3]) not in disarida:
                yield Path(kok) / ad


class Arama:
    """notlar: {yol: (gövde kelimeleri, ifade kelimeleri)}"""

    def __init__(self, notlar, harf=HARF, parca=PARCA):
        self.harf, self.parca = harf, parca
        self.notlar, self.gecis = [], Counter()
        for yol, (govde, ifade) in notlar.items():
            ust, ifade = Counter(kelimeler(Path(yol).stem, harf)), Counter(ifade)
            hepsi = set(govde) | ust.keys() | ifade.keys()
            self.notlar.append((yol, ust, govde, ifade, hepsi))
            self.gecis.update(hepsi)

    def nadirlik(self, w):
        n = len(self.notlar)
        return math.log((n - self.gecis[w] + 0.5) / (self.gecis[w] + 0.5) + 1)

    def parcalar(self, govde, ifade, deger):
        """(soru kelimesi sayımları, parça uzunluğu): notun parçaları ve ayrı bir parça olarak ifadeleri."""
        adim = self.parca // 2
        son, sayimlar = max(len(govde) - adim, 1), {}
        for i, w in enumerate(govde):
            if w in deger:
                for bas in {i // adim * adim, (i // adim - 1) * adim}:
                    if 0 <= bas < son:
                        sayimlar.setdefault(bas, Counter())[w] += 1
        for bas, sayim in sayimlar.items():
            yield sayim, min(self.parca, len(govde) - bas)
        yield Counter({w: ifade[w] * IFADE for w in deger if ifade[w]}), sum(ifade.values()) * IFADE

    def bul(self, soru, limit=5):
        """[(yol, kapsam, ortak kelimeler)], en uygun not başta."""
        deger = {w: self.nadirlik(w) for w in dict.fromkeys(kelimeler(soru, self.harf))}
        toplam, bulunan = sum(deger.values()), []
        for yol, ust, govde, ifade, hepsi in self.notlar:
            if hepsi.isdisjoint(deger):
                continue
            en_iyi = (0, 0, ())
            for parca, uzunluk in self.parcalar(govde, ifade, deger):
                sayim = {w: parca[w] + BASLIK * ust[w] for w in deger if parca[w] or ust[w]}
                if not sayim:
                    continue
                boy = K1 * (1 - B + B * max(uzunluk, EN_KISA) / self.parca)
                puan = math.fsum(deger[w] * n * (K1 + 1) / (n + boy) for w, n in sayim.items())
                kapsam = math.fsum(deger[w] for w in sayim) / toplam
                en_iyi = max(en_iyi, (puan * math.sqrt(kapsam), kapsam, tuple(sayim)))
            bulunan.append((*en_iyi, yol))
        bulunan.sort(key=lambda x: (-x[0], x[3]))
        return [(yol, kapsam, ortak) for _, kapsam, ortak, yol in bulunan[:limit]]


def eslesme(bulunan):
    return "yok" if not bulunan else "zayif" if bulunan[0][1] < ZAYIF else "iyi"


def onbellek_yolu(klasor):
    kok = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(kok) / "notbul" / (hashlib.sha256(str(klasor).encode("utf-8", "surrogatepass")).hexdigest()[:16] + ".json")


def ac(klasor, haric=(), onbellek=True):
    """Klasörü okur. Değişmemiş notun kelimelerini önbellekten alır; önbellek bozuksa ya da yazılamazsa her şeyi yeniden okur."""
    klasor = Path(klasor).expanduser().resolve()
    if not klasor.is_dir():
        raise SystemExit(f"Klasör bulunamadı: {klasor}")
    surum = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    dosya, eski, yeni, notlar = onbellek_yolu(klasor), {}, {}, {}
    if onbellek:
        try:
            veri = json.loads(dosya.read_text(encoding="utf-8"))
            eski = veri["notlar"] if veri["surum"] == surum else {}
        except (OSError, ValueError, KeyError, TypeError):
            pass
    for yol in not_dosyalari(klasor, haric):
        ad = yol.relative_to(klasor).as_posix()
        try:
            bilgi = yol.stat()
            iz = [bilgi.st_mtime_ns, bilgi.st_size]
            kayit = eski.get(ad)
            if not kayit or kayit[0] != iz:
                metin = oku(yol)
                kayit = [iz, None, None] if ozel(metin) else [iz, *(" ".join(k) for k in ayikla(metin))]
        except OSError:
            continue  # okunamayan ya da o anda silinen not
        yeni[ad] = kayit
        if kayit[1] is None:
            continue
        notlar[ad] = (kayit[1].split(), kayit[2].split())
    if onbellek and yeni != eski:
        gecici = dosya.with_name(f"{dosya.name}.{os.getpid()}.tmp")
        try:
            dosya.parent.mkdir(parents=True, exist_ok=True)
            gecici.write_text(json.dumps({"surum": surum, "notlar": yeni}), encoding="utf-8")
            os.replace(gecici, dosya)
        except OSError:
            gecici.unlink(missing_ok=True)
    return klasor, Arama(notlar)


def alinti(yol, ortak, boy=200):
    """Notta ortak kelimelerin en çok geçtiği satır."""
    try:
        metin = IFADE_SATIRI.sub("", UST_BILGI.sub("", oku(yol)))
    except OSError:
        return ""
    satirlar = [s.strip() for s in metin.splitlines() if s.strip()]
    return max(satirlar, key=lambda s: len(set(kelimeler(s)) & set(ortak)), default="")[:boy]


def secenekler(p):
    p.add_argument("--klasor", default=os.environ.get("NOTBUL_KLASOR"), help="Notların bulunduğu klasör")
    p.add_argument("--haric", action="append", default=[], help="Okunmayacak klasör ya da dosya adı; birden çok kez yazılabilir")
    p.add_argument("--onbelleksiz", action="store_true", help="Diske önbellek yazma")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Markdown notlarında günlük Türkçe soruyla arama")
    p.add_argument("soru")
    secenekler(p)
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    if not a.klasor or a.limit < 1:
        p.error("--klasor ver ya da NOTBUL_KLASOR ayarla; --limit en az 1 olmalı")
    klasor, arama = ac(a.klasor, a.haric, not a.onbelleksiz)
    bulunan = arama.bul(a.soru, a.limit)
    durum = eslesme(bulunan)
    sonuclar = [{"dosya": yol, "alinti": alinti(klasor / yol, ortak)} for yol, _, ortak in bulunan]
    if a.json:
        print(json.dumps({"soru": a.soru, "eslesme": durum, "sonuclar": sonuclar}, ensure_ascii=False, indent=1))
        return
    if durum != "iyi":
        print("UYARI: " + ("Eşleşen not yok." if durum == "yok" else "Eşleşme zayıf, sonuçlar ilgisiz olabilir.")
              + " Başka kelimelerle bir daha ara.")
    for i, s in enumerate(sonuclar, 1):
        print(f"{i}. {s['dosya']}\n   {s['alinti']}")


if __name__ == "__main__":
    main()
