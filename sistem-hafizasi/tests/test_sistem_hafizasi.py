"""Stop kancası testleri; yalnız geçici klasörde çalışır. python -B tests/test_sistem_hafizasi.py"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HEDEF = Path(__file__).resolve().parents[1] / 'sistem_hafizasi.py'
SID = '11111111-2222-3333-4444-555555555555'


def yukle(ad, yol):
    spec = importlib.util.spec_from_file_location(ad, yol)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sh = yukle('sh', HEDEF)


class Bakim(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ev = Path(self.tmp.name) / 'Çağrı'
        self.root = self.ev / '.sistem-hafizasi'
        (self.root / 'kartlar').mkdir(parents=True)
        self.kayit([])
        self.t = self.ev / '.claude/projects/p' / (SID + '.jsonl')
        self.t.parent.mkdir(parents=True)
        self.t.write_text('{}', encoding='utf-8')
        time.sleep(0.05)
        yama = mock.patch.object(Path, 'home', return_value=self.ev)
        yama.start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(yama.stop)

    def kayit(self, sistemler):
        (self.root / 'kayit.json').write_text(json.dumps({'sistemler': sistemler}), encoding='utf-8')

    def skill(self, ad='x', kok='.agents/skills', metin='a'):
        p = self.ev / kok / ad / 'SKILL.md'
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(metin, encoding='utf-8')
        return p

    def arac(self, ad, **girdi):
        return json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'name': ad, 'input': girdi}]}})

    def dur(self, metin=''):
        self.t.write_text('{"timestamp":"2020-01-01T00:00:00Z"}\n' + metin, encoding='utf-8')
        return sh.stop_gate('claude-code', {'session_id': SID, 'transcript_path': str(self.t)}, root=self.root)

    def test_degistiren_oturum_bir_kez_durur(self):
        p = self.skill()
        kayit = self.arac('Edit', file_path=str(p))
        self.assertIn('Skill bakımı', self.dur(kayit)['reason'])
        self.assertEqual(self.dur(kayit), {})

    def test_ilk_damga(self):
        self.t.write_text('{"type":"x"}\n{"timestamp":"2026-01-02T03:04:05.000Z"}\n{"timestamp":"2027-01-01T00:00:00Z"}\n', encoding='utf-8')
        self.assertEqual(sh.ilk_damga(self.t), 1767323045.0)
        self.t.write_text('{}', encoding='utf-8')
        self.assertIsNone(sh.ilk_damga(self.t))

    def test_yol_bicimleri(self):
        for i, kalip in enumerate(('~/.agents/skills/{}/SKILL.md', '$env:USERPROFILE\\.agents\\skills\\{}\\SKILL.md',
                                   '{{ev}}\\.agents\\skills\\{}\\SKILL.md')):
            self.skill(f's{i}')
            self.assertEqual(self.dur(self.arac('PowerShell', command='Set-Content ' + kalip.format(f's{i}').replace('{ev}', str(self.ev))))['decision'], 'block', kalip)

    def test_baglantidan_duzenleme(self):
        self.skill('b')
        d = self.ev / '.claude/skills'
        d.mkdir(parents=True)
        if os.name == 'nt':
            subprocess.run(['cmd', '/c', 'mklink', '/J', str(d / 'b'), str(self.ev / '.agents/skills/b')], check=True, capture_output=True)
        else:
            (d / 'b').symlink_to(self.ev / '.agents/skills/b')
        r = self.dur(self.arac('Bash', command='echo a >> ~/.claude/skills/b/SKILL.md'))['reason']
        self.assertEqual(r.count('\n- '), 1)
        self.assertNotIn('aynen tamamla', r)
        self.assertTrue(r.endswith(sh.BITIS))

    def test_kategori_klasoru(self):
        self.skill('tasarım/u', kok='.codex/skills')
        self.assertEqual(self.dur(self.arac('Write', file_path='~/.codex/skills/tasarım/u/SKILL.md'))['decision'], 'block')

    def test_baska_oturumun_degisikligi_durdurmaz(self):
        self.skill()
        self.assertEqual(self.dur('ilgisiz metin'), {})

    def test_okumak_ya_da_anmak_durdurmaz(self):
        p = str(self.skill())
        for kayit in (json.dumps({'type': 'user', 'message': {'content': p}}), self.arac('Read', file_path=p),
                      self.arac('PowerShell', command=f'Get-Content "{p}" 2>$null | Select-String "a -> b"'),
                      self.arac('Bash', command=f'grep x "{p}" 2>&1 >/dev/null'),
                      self.arac('PowerShell', command=f'agy -p "Oku: {p}" > C:/karar.md'),
                      self.arac('Write', file_path='C:/not.md', content=p), 'bozuk "tool_use" ' + p):
            self.assertEqual(self.dur(kayit), {}, kayit)

    def test_yazma_bicimleri(self):
        for i, k in enumerate(("Copy-Item a '{}'", "sed -i s/a/b/ '{}'", "python -c \"open('{}', 'w')\"", "echo a > '{}'",
                               "Path('{}').write_text('a')")):
            p = self.skill(f'y{i}').as_posix()
            self.assertEqual(self.dur(self.arac('Bash', command=k.format(p))).get('decision'), 'block', k)
        p = str(self.skill('betik'))
        self.assertEqual(self.dur(self.arac('Write', file_path='C:/d.py', content=p))['decision'], 'block')

    def test_alt_ajan_duzenlemesi(self):
        p = self.skill()
        alt = self.t.parent / SID / 'subagents/agent-1.jsonl'
        alt.parent.mkdir(parents=True)
        alt.write_text(self.arac('Edit', file_path=str(p)), encoding='utf-8')
        self.assertEqual(self.dur('')['decision'], 'block')

    def test_sistem_dosyasi_ev_kisayoluyla(self):
        d = self.ev / '.sis/a.py'
        d.parent.mkdir()
        d.write_text('a', encoding='utf-8')
        kart = self.root / 'kartlar/a.md'
        kart.write_text('k', encoding='utf-8')
        os.utime(kart, (time.time() - 9999,) * 2)
        self.kayit([{'id': 'a', 'ad': 'A', 'dosyalar': [str(d)], 'kart': 'kartlar/a.md'}])
        self.assertEqual(self.dur(self.arac('PowerShell', command='Get-Content "$HOME\\.sis\\a.py"')), {})
        self.assertIn('karar kartı', self.dur(self.arac('PowerShell', command='Copy-Item x "$HOME\\.sis\\a.py"'))['reason'])

    def test_eski_skill_durdurmaz(self):
        p = self.skill()
        os.utime(p, (time.time() - 9999,) * 2)
        self.assertEqual(self.dur(self.arac('Edit', file_path=str(p))), {})

    def test_kart_istegi_surer(self):
        p = self.skill()
        kart = self.root / 'kartlar/a.md'
        kart.write_text('k', encoding='utf-8')
        os.utime(kart, (time.time() - 9999,) * 2)
        self.kayit([{'id': 'a', 'ad': 'A', 'dosyalar': [str(p)], 'kart': 'kartlar/a.md'}])
        r = self.dur(self.arac('Edit', file_path=str(p)))['reason']
        self.assertEqual(r.count(sh.BITIS), 1)
        self.assertIn('karar kartı güncel değil', r)
        self.assertIn('Skill bakımı', r)

    def test_kurulum_ve_kurulmamis_hal(self):
        ev = Path(self.tmp.name) / 'yeni'
        def kos(*a, girdi=''):
            r = subprocess.run([sys.executable, '-B', str(HEDEF), *a], input=girdi, capture_output=True, encoding='utf-8',
                               env=dict(os.environ, SISTEM_HAFIZASI_HOME=str(ev)))
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout
        self.assertEqual(kos('--app', 'claude-code', girdi='{}').strip(), '{}')
        self.assertFalse(ev.exists())
        kos('--kur')
        (ev / 'kayit.json').write_text('{"sistemler": [{"id": "a", "ad": "A", "dosyalar": ["~/yok"], "kart": "kartlar/a.md"}]}', encoding='utf-8')
        kos('--kur')
        self.assertEqual(json.loads(kos('--durum-goster'))[0]['kart_var'], False)
        self.assertEqual(kos('--app', 'claude-code', girdi='{bozuk').strip(), '{}')


if __name__ == '__main__':
    unittest.main(argv=sys.argv[:1], verbosity=1)
