"""Hatıra testleri; yalnız geçici klasörde çalışır. python -B tests/test_hatira.py"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

HEDEF = Path(__file__).resolve().parents[1] / 'hatira.py'
UZUN = 'Bu hafta sunumu yetiştirmem gerekiyor ama her seferinde son güne bırakıyorum, nedenini bilmiyorum açıkçası.'


class Hatira(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.t = Path(self.tmp.name).resolve()
        self.ev, self.out = self.t / 'ev', self.t / 'cikti'

    def kos(self, *arg, girdi='', kod=0):
        r = subprocess.run([sys.executable, '-B', str(HEDEF), *arg], input=girdi.encode(), capture_output=True,
                           env=dict(os.environ, HATIRA_HOME=str(self.ev)))
        self.assertEqual(r.returncode, kod, r.stdout + r.stderr)
        return (r.stdout + r.stderr).decode('utf-8')

    def yaz(self, mesaj):
        self.assertEqual(self.kos('kanca', girdi=json.dumps({'session_id': 'OTURUM', 'cwd': '/ozel/yol', 'prompt': mesaj})), '')

    def dosyalar(self):
        k = self.ev / 'bekleyen'
        return sorted(k.iterdir()) if k.is_dir() else []

    def test_kurulmadan_kaydetmez(self):
        self.yaz(UZUN)
        self.assertFalse(self.ev.exists())

    def test_yalniz_mesaj_saklanir(self):
        self.kos('kur')
        self.yaz('<system-reminder>gizli bağlam</system-reminder>' + UZUN)
        (d,) = self.dosyalar()
        veri = json.loads(d.read_text(encoding='utf-8'))
        self.assertEqual((set(veri), veri['mesaj']), ({'an', 'mesaj'}, UZUN))

    def test_saklanmayanlar(self):
        self.kos('kur')
        for m in ('tamam devam', '', 'şunu düzelt', UZUN + ' Bunu kaydetme.', "don't save this. " + UZUN, '/compact ' + UZUN,
                  UZUN + ' parolam kedi123', UZUN + ' ŞİFREM kedi', 'BUNU HATIRLAMA. ' + UZUN, UZUN + ' npm_' + 'a1' * 12, UZUN + ' TR12 3456 7890 1234 5678 9012 34',
                  UZUN + ' kart 4111 1111 1111 1111', UZUN + ' kimlik 12345678901', '<task-notification>' + UZUN,
                  'İşçisin, yalnız bu görevi yap. ' + UZUN, 'a' * 32_001, '```\nben bir şey\n```'):
            self.yaz(m)
        self.assertEqual(self.dosyalar(), [])

    def test_kisa_ama_kisisel_saklanir(self):
        self.kos('kur')
        for m in ('Bundan sonra kısa yaz', 'I prefer tabs', 'uzun açıklama sevmiyorum'):
            self.yaz(m)
        self.assertEqual(len(self.dosyalar()), 3)

    def test_aktar_isaretle(self):
        self.kos('kur')
        for i in range(3):
            self.yaz(f'{i} {UZUN}' + 'x' * 3000)
        self.assertIn('3 mesaj bekliyor', self.kos('durum'))
        self.kos('aktar', '--klasor', str(self.out))
        metin = (self.out / 'parca-1.txt').read_text(encoding='utf-8')
        self.assertEqual((metin.count('=== '), metin.count('[kısaltıldı]')), (3, 3))
        self.yaz('sonradan gelen ' + UZUN)
        (self.out / 'benim.txt').write_text('kalsın', encoding='utf-8')
        self.kos('isaretle', '--klasor', str(self.out))
        self.assertEqual([p.name for p in self.out.iterdir()], ['benim.txt'])
        self.assertEqual(len(self.dosyalar()), 1)
        self.kos('aktar', '--klasor', str(self.out), kod=1)

    def test_bozuk_aktarim_hicbir_sey_silmez(self):
        self.kos('kur')
        self.yaz(UZUN)
        self.out.mkdir()
        (self.out / 'aktarim.json').write_text('["../ayar.json"]', encoding='utf-8')
        self.assertIn('bozuk', self.kos('isaretle', '--klasor', str(self.out), kod=1))
        self.assertTrue((self.ev / 'ayar.json').exists())
        self.assertEqual(len(self.dosyalar()), 1)

    def test_suresi_gecen_silinir(self):
        self.kos('kur', '--gun', '10')
        self.yaz(UZUN)
        (d,) = self.dosyalar()
        eski = d.with_name(f'{int((time.time() - 11 * 86400) * 1000):013d}{d.name[13:]}')
        d.rename(eski)
        self.kos('durdur')
        self.assertIn('0 mesaj', self.kos('durum'))
        self.assertEqual(self.dosyalar(), [])

    def test_durdur(self):
        self.kos('kur')
        self.yaz(UZUN)
        self.kos('durdur')
        self.yaz(UZUN)
        self.assertEqual(len(self.dosyalar()), 1)
        self.assertIn('1 mesaj silindi', self.kos('durdur', '--sil'))
        self.assertIn('kapalı, 0 mesaj', self.kos('durum'))

    def test_hata_mesaj_icerigini_gostermez(self):
        self.kos('kur')
        cikti = self.kos('kanca', girdi='{"prompt": "çok özel', kod=1)
        self.assertEqual(cikti.strip(), 'hatira: JSONDecodeError')


if __name__ == '__main__':
    unittest.main()
