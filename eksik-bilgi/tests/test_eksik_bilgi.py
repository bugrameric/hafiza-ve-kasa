"""Eksik Bilgi testleri; yalnız geçici klasörde çalışır. python -B tests/test_eksik_bilgi.py"""
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

HEDEF = Path(__file__).resolve().parents[1] / 'eksik_bilgi.py'


class EksikBilgi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.t = Path(self.tmp.name).resolve()
        self.notlar, self.kayit = self.t / 'Notlarım ğ', self.t / 'kayit'
        self.notlar.mkdir()
        self.sayac = 0

    def kos(self, *arg, girdi='', kod=0):
        r = subprocess.run([sys.executable, '-B', str(HEDEF), *arg], input=girdi.encode(), capture_output=True,
                           env=dict(os.environ, EKSIK_BILGI_HOME=str(self.kayit)))
        self.assertEqual(r.returncode, kod, r.stdout + r.stderr)
        return (r.stdout + r.stderr).decode('utf-8')

    def kur(self, *ek):
        self.kos('kur', str(self.notlar), *ek)

    def kanca(self, arac, oturum=None, cwd=None, **girdi):
        self.sayac += 1
        olay = {'session_id': oturum or f's{self.sayac}', 'tool_name': arac, 'tool_input': girdi, 'cwd': str(cwd or self.t)}
        return bool(self.kos('kanca', girdi=json.dumps(olay)).strip())

    def test_notlarda_arama_hatirlatir(self):
        self.kur()
        self.assertTrue(self.kanca('Grep', pattern='x', path=str(self.notlar)))
        self.assertTrue(self.kanca('Glob', cwd=self.notlar, pattern='*'))
        self.assertTrue(self.kanca('Bash', command=f'grep -r fatura "{self.notlar.as_posix()}"'))
        self.assertTrue(self.kanca('PowerShell', command=f'Get-ChildItem "{self.notlar}"'))
        self.assertTrue(self.kanca('Bash', cwd=self.notlar, command='rg fatura'))

    def test_baska_yerde_arama_hatirlatmaz(self):
        self.kur()
        self.assertFalse(self.kanca('Grep', pattern='x', path=str(self.t / 'Notlarım ğ2')))
        self.assertFalse(self.kanca('Bash', command='grep -r x .'))
        self.assertFalse(self.kanca('Bash', cwd=self.notlar, command='git status'))
        self.assertFalse(self.kanca('Write', file_path=str(self.notlar / 'a.md')))

    def test_kendi_arama_komutu(self):
        self.kur('--komut', 'notlar.py ara')
        for komut in ('python notlar.py ara x', 'python "C:/a b/notlar.py" ara x', 'py notlar.py --vault "C:/a b" --state y ara "z"',
                      'python notlar.py ara', 'python notlar.py ara; echo ok'):
            self.assertTrue(self.kanca('Bash', command=komut), komut)
        for komut in ('python notlar.py yaz ara-x', 'python notlar.py yaz; ls ara', 'python xnotlar.py ara x', 'python notlar.py arama'):
            self.assertFalse(self.kanca('Bash', command=komut), komut)

    def test_oturumda_bir_kez(self):
        self.kur()
        self.assertTrue(self.kanca('Grep', oturum='a', path=str(self.notlar)))
        self.assertFalse(self.kanca('Grep', oturum='a', path=str(self.notlar)))
        self.assertTrue(self.kanca('Grep', oturum='b', path=str(self.notlar)))

    def test_kurulmamis_hal_iz_birakmaz(self):
        self.assertFalse(self.kanca('Grep', path=str(self.notlar)))
        self.assertFalse(self.kayit.exists())
        self.assertIn('bulunamadı', self.kos('kur', str(self.t / 'yok'), kod=1))

    def test_yaz_liste_kapat(self):
        self.assertIn('yok', self.kos('liste'))
        self.kos('yaz', 'Fatura hangi adrese kesiliyor?')
        self.kos('yaz', 'fatura  HANGİ adrese kesiliyor', '--sonuc', 'kismen')
        self.kos('yaz', 'Sunum hangi boyutta?')
        cikti = self.kos('liste')
        self.assertIn('eksik kalan 2 soru', cikti)
        self.assertIn('2 kez', cikti)
        kimlik = cikti.splitlines()[1].split()[1]
        self.assertIn('2 kayıt silindi', self.kos('kapat', kimlik))
        self.kos('kapat', kimlik, kod=1)
        self.assertIn('Sunum hangi boyutta?', self.kos('liste'))

    def test_gizli_deger_reddedilir(self):
        for on in ('sk-', 'rk_live_', 'ghs_', 'github_pat_', 'glpat-', 'npm_', 'hf_', 'xoxb-'):
            self.assertIn('kaydedilmedi', self.kos('yaz', 'anahtar ' + on + 'Abcdefghij' * 2, kod=1), on)
        for soru in ('parola: kedi', 'ŞİFRE: kedi', '', '<ne arıyordun>', 'a' * 201):
            self.kos('yaz', soru, kod=1)
        self.kos('yaz', 'Parola politikası ne kadar sıkı olmalı?')

    def test_bozuk_olay_ve_kayit(self):
        self.kur()
        self.assertIn('eksik-bilgi', self.kos('kanca', girdi='{bozuk', kod=1))
        (self.kayit / ('0' * 8 + '-' + '0' * 16 + '.json')).write_text('{', encoding='utf-8')
        self.assertIn('1 kayıt okunamadı', self.kos('liste'))

    @unittest.skipIf(os.name == 'nt', 'POSIX izinleri')
    def test_izinler(self):
        self.kos('yaz', 'Bir soru')
        self.assertEqual(stat.S_IMODE(self.kayit.stat().st_mode), 0o700)
        self.assertEqual({stat.S_IMODE(p.stat().st_mode) for p in self.kayit.iterdir()}, {0o600})


if __name__ == '__main__':
    unittest.main()
