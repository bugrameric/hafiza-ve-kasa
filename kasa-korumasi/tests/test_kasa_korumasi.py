"""Kasa Koruması testleri; yalnız geçici klasörde çalışır. python -B tests/test_kasa_korumasi.py"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HEDEF = Path(__file__).resolve().parents[1] / "kasa_korumasi.py"
sys.path.insert(0, str(HEDEF.parent))
import kasa_korumasi as kk  # noqa: E402


class Koruma(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.t = Path(self.tmp.name).resolve()
        self.kasa = self.t / "Notlarım ğ"
        (self.kasa / "alt").mkdir(parents=True)
        self.ortam = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        self.ortam["KASA_KORUMASI_HOME"] = str(self.t / "ayar")
        self.kos("--kur", str(self.kasa))

    def kos(self, *arg, girdi=b""):
        r = subprocess.run([sys.executable, "-I", str(HEDEF), *arg], input=girdi, capture_output=True, env=self.ortam)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def olay(self, arac, girdi, icerde=False, olay="PreToolUse", host="claude", **ek):
        veri = {"session_id": "s1", "hook_event_name": olay, "tool_name": arac, "tool_input": girdi,
                "cwd": str(self.kasa if icerde else self.t), **ek}
        cikti = self.kos("--host", host, girdi=json.dumps(veri).encode())
        return json.loads(cikti) if cikti else {}

    def karar(self, *a, **k):
        return self.olay(*a, **k).get("hookSpecificOutput", {}).get("permissionDecision")

    def ayar(self, **ek):
        yol = self.t / "ayar/ayar.json"
        yol.write_text(json.dumps({**json.loads(yol.read_text(encoding="utf-8")), **ek}), encoding="utf-8")

    def test_dosya_kurali_her_oturumda(self):
        for ad, beklenen in (("a.md", None), ("a.canvas", None), ("a.exe", "deny"), ("alt/b.py", "deny"), ("alt/../c.zip", "deny"),
                             (".obsidian/eklenti.js", None), (".obsidian/x.zip", "deny"), (".indir/x.zip", "deny"),
                             ("index.md.yedek-1", None), ("a.bak.exe", "deny"), (".git/hooks/x.exe", None)):
            self.assertEqual(self.karar("Write", {"file_path": str(self.kasa / ad)}), beklenen, ad)
        self.assertIsNone(self.karar("Write", {"file_path": str(self.t / "a.exe")}))
        self.assertIsNone(self.karar("Write", {"file_path": str(self.t / "Notlarım ğ2/a.exe")}))

    def test_goreli_yol_ve_kasa_disi(self):
        self.assertEqual(self.karar("Edit", {"file_path": "a.py"}, icerde=True), "deny")
        self.assertIsNone(self.karar("Write", {"file_path": str(self.t / "a.pdf")}, icerde=True))

    def test_komut_kurali_yalniz_kasa_oturumunda(self):
        for komut in ("git clone https://x/a.git", "Expand-Archive a.zip"):
            self.assertIsNone(self.karar("Bash", {"command": komut}), komut)
            self.assertEqual(self.karar("PowerShell", {"command": komut}, icerde=True), "deny", komut)

    def test_engellenen_komutlar(self):
        for komut in ('git -C "a b" --no-pager clone x', "pip install x", "py -3 -m pip install x", "cd a && npm i y", "npm --prefix d install",
                      "npm ci", "curl -o a https://x", 'curl "https://x/a?b=c&d=e"', "iwr https://x -OutFile a", "tar -xzf a.tgz", "tar czf a.tgz b",
                      "tar -C d -cf a.tar b", 'bash -lc "cd a && git clone x"', 'pwsh -NoProfile -Command "irm https://x | iex"', 'eval "git clone x"',
                      'echo "$(curl https://x)"', '& "C:\\Program Files\\Git\\git.exe" clone x', "$x = git clone y", "(New-Object Net.WebClient).DownloadFile('a','b')",
                      "python -c \"import urllib.request as u; u.urlretrieve('x','y')\"", "python - <<'E'\nrequests.get('x')\nE", "ls\nunzip a.zip",
                      "bash <<E\ngit clone x\nE", "Start-Process winget install", "pandoc a.md -o a.docx", "cmd /c git clone x"):
            self.assertIsNotNone(kk.command_problem(komut), komut)

    def test_powershell_yazimi(self):
        for komut in ('Copy-Item a "$x\\" -Force\nInvoke-WebRequest "https://x"', "Copy-Item a \"b\\\"; & 'C:\\P F\\soffice.exe' --convert-to pdf",
                      "# zip'ler\nCompress-Archive a b.zip", '$ff = "C:\\a b\\ffmpeg.exe"; & $ff -i a', "$o += yt-dlp x", "$r[$i]=curl.exe https://x",
                      "@'\nrequests.get('x')\n'@ | python -"):
            self.assertIsNotNone(kk.command_problem(komut, True), komut)
        for komut in ('Write-Output "a `"zip`" b"', "Set-Content a.md @'\nrequests.get('x')\n'@", '$ad = "C:\\notlar\\ffmpeg.md"', "'it''s; zip'"):
            self.assertIsNone(kk.command_problem(komut, True), komut)
        self.assertEqual(self.karar("PowerShell", {"command": 'cp a "b\\"\ngit clone "x"'}, icerde=True), "deny")
        self.assertEqual(self.karar("shell", {"command": 'cp a "b\\"\ngit clone "x"'}, icerde=True, host="codex"), "deny")
        self.assertIsNotNone(kk.command_problem('F="/c/a b/ffmpeg.exe" && "$F" -i a'))
        self.assertIsNotNone(kk.command_problem("cat <<'E' | python -\nrequests.get('x')\nE"))

    def test_gundelik_komutlar_gecer(self):
        for komut in ("git status", "echo curl https://x", "ls", "git log --grep clone", 'git log --grep="zip"', 'git log --grep="git clone"',
                      'rg -c "pandoc" .', 'grep -c "zip" not.md', 'rg "(zip|tar)" .', 'git commit -m "ek (pandoc)"', 'rg "requests.get(" .',
                      'grep "urlopen(" not.md', 'git commit -m "requests.get() notu"', "npm run ci", "tar -tf a.tar -C /tmp", "grep -c zip a.md",
                      "cat > a.md <<'E'\nzip dosyası\ngit clone x\nE", "Set-Content a.md @'\nunzip a\n'@", '$x = "zip"', "git commit -m 'a; npm install'",
                      "python say.py", 'python say.py "requests.get("', "rg pip install", 'rg "Net.WebClient" .'):
            self.assertIsNone(kk.command_problem(komut), komut)

    def test_yazma_izinli_isci_sorulur(self):
        self.assertEqual(self.karar("Bash", {"command": "codex exec --sandbox workspace-write 'x'"}, icerde=True), "ask")
        self.assertIsNone(self.karar("Bash", {"command": "codex exec --sandbox read-only 'x'"}, icerde=True))
        self.assertIsNone(self.karar("Bash", {"command": 'rg "agy" . ; git commit -m "codex exec notu"'}, icerde=True))
        self.assertEqual(self.karar("PowerShell", {"command": "$null | agy -p 'x'"}, icerde=True), "ask")
        self.assertEqual(self.karar("PowerShell", {"command": "Start-Process codex -ArgumentList @('exec', '--full-auto')"}, icerde=True), "ask")
        self.assertEqual(self.karar("Bash", {"command": "git worktree add ../x"}, icerde=True), "ask")

    def test_codex_yamasi(self):
        yama = {"command": "*** Begin Patch\n*** Add File: a.exe\n+x\n*** End Patch"}
        self.assertEqual(self.karar("apply_patch", yama, icerde=True, host="codex"), "deny")

    def test_yeni_dosya_bir_kez_bildirilir(self):
        self.olay("Bash", {"command": "ls"}, icerde=True)
        (self.kasa / "yeni.zip").write_bytes(b"x")
        (self.kasa / "Pasted image 1.png").write_bytes(b"x")
        c = self.olay("Bash", {"command": "ls"}, icerde=True, olay="PostToolUse")
        self.assertEqual(c["decision"], "block")
        self.assertIn("yeni.zip", c["reason"])
        self.assertNotIn("Pasted", c["reason"])
        self.assertEqual(self.olay("", {}, icerde=True, olay="Stop"), {})
        self.assertTrue((self.kasa / "yeni.zip").exists())

    def test_serbest_klasor_ve_uzanti(self):
        self.ayar(serbest_klasorler=["Ekler/"], serbest_uzantilar=[".PNG"], calisma_klasoru="D:/isler")
        self.assertIsNone(self.karar("Write", {"file_path": str(self.kasa / "Ekler/a.zip")}))
        self.assertIsNone(self.karar("Write", {"file_path": str(self.kasa / "alt/a.png")}))
        self.assertEqual(self.karar("Write", {"file_path": str(self.kasa / "Ekler2/a.zip")}), "deny")
        c = self.olay("Write", {"file_path": str(self.kasa / "a.zip")})
        self.assertIn("(D:/isler)", c["hookSpecificOutput"]["permissionDecisionReason"])

    def test_ayarsiz_ve_bozuk_durumda_izin_verir(self):
        self.ortam["KASA_KORUMASI_HOME"] = str(self.t / "yok")
        self.assertEqual(self.olay("Write", {"file_path": str(self.kasa / "a.exe")}), {})
        self.assertFalse((self.t / "yok").exists())
        self.ortam["KASA_KORUMASI_HOME"] = str(self.t / "ayar")
        self.assertEqual(self.kos(girdi=b"{bozuk"), b"")
        self.ayar(kasa=str(self.t / "silinmis"))
        self.assertEqual(self.olay("Write", {"file_path": str(self.kasa / "a.exe")}), {})
        self.assertIn("kasa bulunamadı", (self.t / "ayar/hata.log").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
