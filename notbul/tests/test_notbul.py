"""Not Bul testleri; yalnız geçici klasörde çalışır. python -X utf8 -B tests/test_notbul.py"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

KOK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOK))
import karne  # noqa: E402
import notbul as N  # noqa: E402

ORNEK = KOK / "ornek"


def arama(**notlar):
    return N.Arama({f"{ad}.md": N.ayikla(metin) for ad, metin in notlar.items()})


def ilk(a, soru):
    return a.bul(soru)[0][0]


class Testler(unittest.TestCase):
    def test_turkce_ek_ve_buyuk_harf(self):
        a = arama(x="Pencere camı temizliği", y="BİSİKLET ZİNCİRİ YAĞLAMA")
        self.assertEqual(ilk(a, "bisikletimin zincirini nasıl yağlarım"), "y.md")

    def test_dolgu_kelime_sonuc_getirmez(self):
        self.assertEqual(N.eslesme(arama(x="nasıl yaptık").bul("nasıl yaptık")), "yok")

    def test_kisa_not_uzun_nota_yenilmez(self):
        uzun = "çay " + "dolap " * 400 + "demlik " + "dolap " * 400 + "kireç"
        self.assertEqual(ilk(arama(uzun=uzun, kisa="Çay demliğinde kireç: sirkeyle kaynat."), "çay demliği kireç tuttu"), "kisa.md")

    def test_ifade_satiri_ve_ust_bilgi(self):
        g, i = N.ayikla("---\ntags: gizli\n---\nKompresör\n\nBöyle de sorulur: klima soğutmuyor")
        self.assertEqual((g, i), (["kompr"], ["klima", "sogut"]))

    def test_haric_ve_noktali_klasor_okunmaz(self):
        with tempfile.TemporaryDirectory() as d:
            for ad in ("a.md", "Günlük/b.md", ".obsidian/c.md", "alt/d.md", "e.txt"):
                p = Path(d) / ad
                p.parent.mkdir(exist_ok=True)
                p.write_text("x", encoding="utf-8")
            self.assertEqual([p.name for p in N.not_dosyalari(d, ["günlük"])], ["d.md", "a.md"][::-1])

    def test_ozel_not_ve_klasor_gelmez(self):
        ustler = ("visibility: private", "Visibility: 'Private'", "gizli: evet", "gizli: \"evet\"", "tags: [ev, özel]", "tags: #gizli/aile",
                  "etiketler:\n  - ev\n  - özel", "trust: untrusted")
        acik = ("visibility: internal", "tags: [özel gün, ev/gizli]", "title: gizli bahçe", "tags:\n  - özel gün", "tags: [ozellik]")
        for ust in ustler + acik:
            self.assertEqual(N.ozel(f"---\r\n{ust}\r\n---\r\nmetin".replace("\n  ", "\r\n  ")), ust in ustler, ust)
        self.assertTrue(N.ozel("---\nvisibility: private\n---"))  # gövdesiz, satır sonu yok
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as o, mock.patch.dict(os.environ, LOCALAPPDATA=o):
            for ad, metin in {"a.md": "elma", "b.md": "---\nvisibility: private\n---\nelma", "Müşteriler/c.md": "elma",
                              "Şifre kasası/d.md": "elma", "Özellikler/e.md": "elma"}.items():
                p = Path(d) / ad
                p.parent.mkdir(exist_ok=True)
                p.write_text(metin, encoding="utf-8")
            for _ in range(2):  # ikincisi önbellekten
                self.assertEqual(sorted(y for y, *_ in N.ac(d)[1].bul("elma")), ["a.md", "Özellikler/e.md"])

    def test_onbellek_degisen_ve_silinen_notu_izler(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as o, mock.patch.dict(os.environ, LOCALAPPDATA=o):
            p = Path(d) / "a.md"
            p.write_text("elma", encoding="utf-8")
            self.assertTrue(N.ac(d)[1].bul("elma"))
            p.write_text("armut ağacı", encoding="utf-8")
            self.assertFalse(N.ac(d)[1].bul("elma"))
            next(Path(o).rglob("*.json")).write_text("{bozuk", encoding="utf-8")
            self.assertTrue(N.ac(d)[1].bul("armut"))
            p.unlink()
            self.assertEqual(N.ac(d)[1].bul("armut"), [])

    def test_ornek_karne(self):
        cikti = io.StringIO()
        cikti.reconfigure = lambda **_: None
        arg = ["karne.py", "--klasor", str(ORNEK / "notlar"), "--sorular", str(ORNEK / "sorular.json"), "--onbelleksiz"]
        with mock.patch.object(sys, "argv", arg), contextlib.redirect_stdout(cikti):
            karne.main()
        self.assertIn("ilk 5'te 8/8", cikti.getvalue())

    def test_karne_olmayan_notu_soyler(self):
        with tempfile.TemporaryDirectory() as d:
            s = Path(d) / "s.json"
            s.write_text(json.dumps({"sorular": [{"soru": "x", "dogru": ["yok.md"]}]}), encoding="utf-8")
            arg = ["karne.py", "--klasor", str(ORNEK / "notlar"), "--sorular", str(s), "--onbelleksiz"]
            with mock.patch.object(sys, "argv", arg), mock.patch.object(sys, "stdout", mock.Mock()), self.assertRaises(SystemExit) as h:
                karne.main()
            self.assertIn("yok.md", str(h.exception))


if __name__ == "__main__":
    unittest.main()
