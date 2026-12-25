#!/usr/bin/env python3
"""Kasa Koruması: ajanın Obsidian kasanıza program, arşiv ve benzeri dosya koymasını engelleyen kanca.

  python kasa_korumasi.py --kur "<kasanın tam yolu>"      ayar dosyasını yazar
  python kasa_korumasi.py [--host claude|codex]           kanca; olayı stdin'den okur

- Dosya kuralı (her oturum): kasaya not dışı dosya yazan Write, Edit ve apply_patch çağrısı engellenir.
- Komut kuralı (yalnız kasanın içinden açılmış oturum): indirme, kurma, klonlama, arşiv ve dosya dönüştürme
  komutları engellenir; yazma izinli bir işçi ajan ya da git worktree başlatılırken kullanıcıya sorulur.
- Güvenlik ağı (yalnız kasa oturumu): komuttan sonra ve oturum sonunda yeni oluşmuş not dışı dosyalar bildirilir.
  Dosya silinmez ve taşınmaz.
Ayar yoksa hiçbir şey yapmaz. Kendi hatasında izin verir ve hatayı hata.log'a yazar.
Ayar: ~/.kasa-korumasi/ayar.json (başka klasör için KASA_KORUMASI_HOME).
"""
import json
import os
import re
import sys
import time
import traceback
import unicodedata

STATE_DIR = os.environ.get("KASA_KORUMASI_HOME") or os.path.join(os.path.expanduser("~"), ".kasa-korumasi")


def ayar_oku():
    try:
        with open(os.path.join(STATE_DIR, "ayar.json"), encoding="utf-8-sig") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}


# Ajanın kasaya serbestçe yazabileceği uzantılar (notlar); ayardaki "serbest_uzantilar" eklenir.
ALLOWED_EXT = {".md", ".canvas", ".base", ".csv", ".txt"}
# Ajan ve Obsidian ayar klasörleri: betik ve ayar dosyası serbest, ağır dosyalar (arşiv, kurulum, medya, ofis) yasak.
# Listede olmayan yeni bir nokta klasörü sıradan klasör gibi denetlenir (".indirilenler/x.zip" geçmez).
ALLOWED_DOT_DIRS = {".agents", ".claude", ".codex", ".gemini", ".kiro", ".obsidian", ".opencode", ".pi", ".workflow",
                    ".kontrol", ".tmp.driveupload", ".tmp.drivedownload"}  # son ikisi Google Drive'ın geçici klasörü
# Tamamen serbest ve taranmayan klasörler: git iç verisi, Obsidian çöp kutusu (kullanıcının sildikleri).
FREE_DIRS = {".git", ".trash"}
HEAVY_EXT = {".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".exe", ".msi", ".iso", ".apk", ".jar", ".mp4", ".mkv",
             ".mov", ".avi", ".webm", ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".docx", ".doc", ".xlsx", ".xls",
             ".pptx", ".pdf"}
# Adı noktayla başlasa da kasaya yazılmayacak dosyalar
DELIVERABLE_EXT = {".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs",
                   ".py", ".js", ".ts", ".html", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".pdf", ".mp4",
                   ".mkv", ".mov", ".avi", ".mp3", ".wav", ".m4a", ".flac", ".png", ".jpg", ".jpeg", ".gif",
                   ".webp", ".svg", ".apk", ".iso", ".jar"}
# Yedek dosya adları serbest; yalnız SON uzantı yedek ise (index.md.yedek-05-12-2026,
# x.bak-20261117). "a.bak.exe" serbest değildir.
BACKUP_EXT_RE = re.compile(r"^\.((yedek|bak)([-_][\w-]*)?|[\w-]*backup[\w-]*)$", re.IGNORECASE)
SCAN_WINDOW_SEC = 300

FILE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}

W = r"(?<![\w-])"  # sözcük başı (tire dahil, -OutFile gibi bayraklar karışmasın)
# Komut başı: satır başı, | ; & ( { sonrası, "$x =" sonrası, ya da sudo/call/start/bash -c sonrası; isteğe bağlı tam yol
# ("C:\\...\\git.exe" clone) ve tırnak. Böylece "echo curl https://..." gibi metin geçen komutlar engellenmez.
KABUK = r"(?:bash|sh|zsh|pwsh|powershell|cmd)(?:\.exe)?[\"']?(?:\s+[-/]\w+(?:\s+\w+)?)*?\s+(?:-command|-c|/c|/k|-lc)"
CS = (r"(?:^\s*|[|;&({]\s*|\$[\w:.$\[\]]+\s*\+?=\s*(?![\"'\s])|(?:^|\s)(?:sudo|call|start|exec|start-process(?:\s+-filepath)?|" + KABUK + r")\s+[\"']?)"
      r"(?:\"[^\"\n]*[\\/]|'[^'\n]*[\\/]|[^\s|;&\"']*[\\/]|[\"'])?")
END = r"(?:\.exe|\.cmd)?[\"']?(?![\w-])"
SEG = r"(?:\s+[^|;&\n]*?)?\s+"  # aynı komut parçasında araya giren her şey
OPT = r"(?:\s+--?[^\s|;&]+(?:\s+[^-\s|;&][^\s|;&]*)?)*\s+"  # yalnız seçenekler (npm --prefix x install); "npm run ci" geçer
# git'in genel seçenekleri (-C klasör, -c ayar, --no-pager); "git log --grep clone" indirme sayılmaz
GIT_OPT = r"(?:\s+(?:-C|-c)\s+(?:\"[^\"\n]*\"|'[^'\n]*'|\S+)|\s+--?[\w.=/-]+)*\s+"
URLISH = r"[^|;&\n]*(https?://|ftp://|\s-o\b|--output|--remote-name)"
COMMAND_PATTERNS = [
    (CS + r"curl" + END + URLISH, "curl ile indirme"),
    (CS + r"wget" + END + URLISH, "wget ile indirme"),
    (CS + r"(invoke-webrequest|iwr)" + END, "Invoke-WebRequest ile indirme"),
    (CS + r"(invoke-restmethod|irm)" + END + r".*(-outfile|\|\s*(iex|invoke-expression))", "Invoke-RestMethod ile indirme"),
    (CS + r"(start-bitstransfer|bitsadmin)" + END, "BITS ile indirme"),
    (CS + r"certutil" + END + r".*-urlcache", "certutil ile indirme"),
    (CS + r"(yt-dlp|youtube-dl|aria2c)" + END, "medya/dosya indirme"),
    (CS + r"git" + END + GIT_OPT + r"(clone|submodule\s+add)(?![\w-])", "git clone"),
    (CS + r"gh" + END + OPT + r"(repo\s+clone|release\s+download)(?![\w-])", "gh ile indirme"),
    (CS + r"(pip3?|pipx)" + END + OPT + r"install(?![\w-])", "pip kurulumu"),
    (CS + r"(py|python[\d.]*)" + END + OPT + r"-m\s+pip" + OPT + r"install(?![\w-])", "pip kurulumu"),
    (CS + r"uv" + END + OPT + r"(pip\s+install|add|tool\s+install|sync)(?![\w-])", "uv kurulumu"),
    (CS + r"npm" + END + OPT + r"(install|i|add|ci)(?![\w-])", "npm kurulumu"),
    (CS + r"(pnpm|yarn|bun)" + END + OPT + r"(add|install|i|dlx)(?![\w-])", "paket kurulumu"),
    (CS + r"(yarn|pnpm\s+i|bun\s+i)" + END + r"\s*(?=$|[|;&])", "paket kurulumu"),
    (CS + r"(npx|bunx|pnpx)" + END + r"\s", "npx ile paket çalıştırma"),
    (CS + r"(winget|choco|scoop)" + END + OPT + r"install(?![\w-])", "program kurulumu"),
    (CS + r"(install-module|install-package|install-script|install-psresource)" + END, "PowerShell modül kurulumu"),
    (CS + r"expand-archive" + END, "arşiv açma"),
    (CS + r"unzip" + END, "arşiv açma"),
    (CS + r"(7z|7za)" + END + r"\s+[ex](?![\w-])", "arşiv açma"),
    (CS + r"tar" + END + r"\s+x[a-z]*(?![\w-])", "arşiv açma"),
    (CS + r"tar" + END + SEG + r"((?<![-\w])(?-i:-[a-zA-Z]*x)|--extract|--get)", "arşiv açma"),
    # arşiv oluşturma (kasa oturumunda paketleme de üretim işidir)
    (CS + r"(compress-archive|rar|zip)" + END, "arşiv oluşturma"),
    (CS + r"(7z|7za)" + END + r"\s+a(?![\w-])", "arşiv oluşturma"),
    (CS + r"tar" + END + r"\s+c[a-z]*(?![\w-])", "arşiv oluşturma"),
    (CS + r"tar" + END + SEG + r"((?<![-\w])(?-i:-[a-zA-Z]*c)|--create)", "arşiv oluşturma"),
    # dosya dönüştürme / medya işleme
    (CS + r"(pandoc|ffmpeg|ffprobe|magick|docx2pdf|pdftotext|pdftoppm|wkhtmltopdf)" + END, "dosya dönüştürme"),
    (CS + r"(soffice|libreoffice)" + END + r".*--convert-to", "dosya dönüştürme"),
    # aracın yolunu değişkene koyup sonra çalıştırma: $ff = "C:\\...\\ffmpeg.exe"; & $ff ...
    (r"=\s*[\"'][^\"'\n]*[\\/](?:ffmpeg|ffprobe|pandoc|magick|pdftotext|pdftoppm|wkhtmltopdf|soffice|yt-dlp|aria2c)(?:\.exe|\.com)?[\"']",
     "indirme ya da dönüştürme aracı"),
    (r"\.downloadfile\s*\(", "betik içinden indirme"),
]
# Yalnız çalıştırılan kod metninde aranır (python -c "...", node -e "...", python <<EOF); not metninde geçmesi sorun değildir
KOD_INDIRME = re.compile(r"(urlretrieve|urlopen\s*\(|requests\.(get|post)\s*\(|httpx\.(get|stream)\s*\(|wget\.download|downloadfile\s*\(|net\.webclient)", re.IGNORECASE)
YORUMCU = r"(?<![\w.-])(?:python[\d.]*|py|node|deno|bun|ruby|perl)(?:\.exe)?[\"']?(?:\s+-[\w=:-]*)*"
KOD_BASI = re.compile(YORUMCU + r"\s+(?:-c|-e|--eval)\s*$", re.IGNORECASE)
KOD_BASI_YERINDE = re.compile(YORUMCU + r"\s*$", re.IGNORECASE)
KABUK_BASI = re.compile(r"(?<![\w-])(?:" + KABUK + r"|eval|iex|invoke-expression)\s*$", re.IGNORECASE)
YERINDE_METIN = re.compile(r"<<-?\s*([\"']?)(\w+)\1([^\n]*)\n(.*?)(?:\n[ \t]*\2(?=\s|$)|\Z)|@([\"'])[ \t]*\n(.*?)\n\5@", re.DOTALL)
BORU_YORUMCU = re.compile(r"\s*\|\s*(?:&\s*)?[\"']?(?:[^\s|;&\"']*[\\/])?" + YORUMCU.replace("(?<![\\w.-])", ""), re.IGNORECASE)
YORUM_SATIRI = re.compile(r"^[ \t]*#.*$", re.MULTILINE)  # "# zip'ler" gibi tek kesme işareti tırnak sanılmasın
TIRNAK_PS = re.compile(r"\"((?:[^\"`]|`.|\"\")*)\"|'((?:[^']|'')*)'", re.DOTALL)  # PowerShell'de ters bölü kaçış değildir
TIRNAK = re.compile(r"\"((?:[^\"\\]|\\.|\"\")*)\"|'([^']*)'", re.DOTALL)

# Kullanıcıya sorulacak (engellenmez, onay istenir) komutlar: kasa oturumundan yazma izinli işçi
# başlatmak ya da kasa içine git worktree açmak.
WORKER_RE = re.compile(CS + r"(?:codex(?:\.ps1)?" + END + r"[^|;&\n]*?(?<![\w-])[\"']?exec[\"']?(?![\w-])|agy" + END + r")",
                       re.MULTILINE | re.IGNORECASE)
WRITE_SANDBOX_RE = re.compile(r"(--sandbox|\s-s)[\"',\s=]+(workspace-write|danger-full-access)|--full-auto|"
                              r"--dangerously-bypass|--yolo", re.IGNORECASE)
READONLY_SANDBOX_RE = re.compile(r"(--sandbox|\s-s)[\"',\s=]+read-only", re.IGNORECASE)
CD_RE = re.compile(r"(?:\s|[\"'(,])(?:-C|--cd)[\"']?[,\s]+(?:\"([^\"]+)\"|'([^']+)'|([^\s,)]+))")  # Codex: -C klasör, -c ayar
WORKTREE_RE = re.compile(CS + r"git" + END + SEG + r"worktree\s+add(?![\w-])", re.MULTILINE | re.IGNORECASE)

GUIDE = (
    "Obsidian kasası yalnız not içindir; bunu başka bir araçla ya da betikle kasada yapmaya çalışma. Kullanıcının istemediği "
    "geçici bir yardımcıysa vazgeç. Gerekli bir dosyaysa kasanın dışında {yer} oluştur; indirme, kurulum ve benzeri komutlar "
    "için orada yeni bir oturum açmasını kullanıcıya öner."
)


def bicim(path):
    """macOS'ta aynı yolun harf ve Unicode farkları tek yazıma iner; Windows'ta normcase yeter."""
    path = os.path.normcase(path)
    return unicodedata.normalize("NFC", path).casefold() if sys.platform == "darwin" else path


def norm(path):
    try:
        return bicim(os.path.realpath(path))
    except Exception:
        return bicim(os.path.abspath(path))


VAULT_N = None  # ayardan gelir, bkz. hazirla()
FREE_TOP = set()


def inside(path, root):
    if not path:
        return False
    p = norm(path)
    return p == root or p.startswith(root + os.sep)


def hazirla():
    """Ayarı yükler; kasa ayarlı değilse False."""
    global VAULT_N, GUIDE
    ayar = ayar_oku()
    if not ayar.get("kasa"):
        return False
    kasa = os.path.expanduser(ayar["kasa"])
    if not os.path.isabs(kasa) or not os.path.isdir(kasa):
        raise ValueError("ayardaki kasa bulunamadı")
    VAULT_N = norm(kasa)
    FREE_TOP.update(bicim(k.strip("/\\")) for k in ayar.get("serbest_klasorler", []))
    ALLOWED_EXT.update(u.lower() for u in ayar.get("serbest_uzantilar", []))
    yer = ayar.get("calisma_klasoru")
    GUIDE = GUIDE.replace("{yer}", f"({yer})" if yer else "bir klasörde")
    return True


def kur(kasa):
    kasa = os.path.abspath(os.path.expanduser(kasa))
    if not os.path.isdir(kasa):
        raise SystemExit(f"Klasör bulunamadı: {kasa}")
    os.makedirs(STATE_DIR, exist_ok=True)
    yol = os.path.join(STATE_DIR, "ayar.json")
    ayar = dict({"serbest_klasorler": [], "serbest_uzantilar": [], "calisma_klasoru": ""}, **ayar_oku())
    ayar["kasa"] = kasa
    with open(yol, "w", encoding="utf-8") as fh:
        json.dump(ayar, fh, ensure_ascii=False, indent=1)
    print(f"Kasa ayarlandı: {yol}")
    return 0


def in_zone(path):
    return inside(path, VAULT_N)


def file_problem(path, resolved=False):
    """Kasaya yazılması yasak bir dosya ise kısa açıklama döndür.
    resolved=True: yol zaten gerçek yol (tarama), pahalı realpath atlanır."""
    p = bicim(path) if resolved else norm(path)
    if not p.startswith(VAULT_N + os.sep):
        return None
    rel = os.path.relpath(p, VAULT_N)
    parts = rel.split(os.sep)
    if any(rel == k or rel.startswith(k + os.sep) for k in map(os.path.normpath, FREE_TOP)):
        return None
    folders = parts[:-1]
    if any(part in FREE_DIRS for part in folders):
        return None
    name = parts[-1]
    ext = os.path.splitext(name)[1].lower()
    if any(part in ALLOWED_DOT_DIRS for part in folders):
        return f"kasanın ayar klasörüne ağır dosya ({ext}): {rel}" if ext in HEAVY_EXT else None
    if name.startswith(".") and ext not in DELIVERABLE_EXT:  # .gitignore, .env, .index.lock gibi sistem dosyaları
        return None
    if ext in ALLOWED_EXT or BACKUP_EXT_RE.match(ext):
        return None
    return f"kasaya not dışı dosya ({ext or 'uzantısız'}): {rel}"


def ayir(command, ps=False, derinlik=0):
    """(komutlar, çalıştırılan kod metinleri). Komutlarda tırnak içi ve yerinde metin tek sözcüğe iner; böylece aranan ya da
    nota yazılan bir söz komut sanılmaz. bash -c "...", eval "..." ve "$(...)" içindeki komutlar ayrıca eklenir."""
    komutlar, kodlar = [], []

    def ic(metin, once, cift, kod=KOD_BASI):
        if derinlik < 3:
            alt = [metin] if KABUK_BASI.search(once) else re.findall(r"\$\(([^()]*)\)", metin) if cift else []
            for a in alt:
                k, m = ayir(a, ps, derinlik + 1)
                komutlar.extend(k)
                kodlar.extend(m)
        if kod.search(once):
            kodlar.append(metin)

    def yerinde(m):
        once = command[command.rfind("\n", 0, m.start()) + 1:m.start()]
        if m[2]:
            ic(m[4], once + (" -c" if re.search(r"(?:bash|sh|zsh)\s*$", once) else ""), not m[1], KOD_BASI_YERINDE)
            if BORU_YORUMCU.match(m[3]):
                kodlar.append(m[4])
            return m[3]
        ic(m[6], once, m[5] == '"')
        if BORU_YORUMCU.match(command, m.end()):
            kodlar.append(m[6])
        return "'_'"

    def tirnak(m):
        metin = m[1] if m[1] is not None else m[2]
        ic(metin, m.string[max(0, m.start() - 200):m.start()], m[1] is not None)
        return m[0][0] + re.sub(r"[|;&(){}=\s\"']", "_", metin) + m[0][0]

    govde = YORUM_SATIRI.sub("", YERINDE_METIN.sub(yerinde, command))
    return [(TIRNAK_PS if ps else TIRNAK).sub(tirnak, govde), *komutlar], kodlar


def okumalar(payload, host="claude"):
    """Tırnak kuralı kabuğa göre değişir; hangi kabuk olduğu bilinmiyorsa iki okuma da denenir."""
    return (False, True) if host == "codex" else (payload.get("tool_name") == "PowerShell",)


def worker_problem(command, payload, ps=False):
    """Kasa oturumunda kasada yazma izniyle işçi (codex exec / agy) ya da kasa içine worktree."""
    komutlar = ayir(command, ps)[0]
    if any(map(WORKTREE_RE.search, komutlar)):
        return "kasa içinde git worktree açılıyor"
    if not any(map(WORKER_RE.search, komutlar)):
        return None
    if READONLY_SANDBOX_RE.search(command) and not WRITE_SANDBOX_RE.search(command):
        return None
    m = CD_RE.search(command)
    target = next((g for g in m.groups() if g), "") if m else ""
    if target and not os.path.isabs(target):
        target = os.path.join(payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or "", target)
    if target and not in_zone(target):
        return None  # işçi kasa dışında çalışacak
    return "kasada yazma izniyle işçi başlatılıyor (codex exec / agy); işçide bu koruma çalışmayabilir"


def command_problem(command, ps=False):
    komutlar, kodlar = ayir(command, ps)
    for pattern, label in COMMAND_PATTERNS:
        if any(re.search(pattern, k, re.MULTILINE | re.IGNORECASE) for k in komutlar):
            return label
    return "betik içinden indirme" if any(map(KOD_INDIRME.search, kodlar)) else None


def session_in_zone(payload, host="claude"):
    # Codex'te CLAUDE_PROJECT_DIR yoktur; Claude'dan devralınmış olabilir, o yüzden yalnız cwd.
    project = os.environ.get("CLAUDE_PROJECT_DIR") if host == "claude" else ""
    return in_zone(project or "") or in_zone(payload.get("cwd") or "")


def emit(obj):
    # -I altında konsol kodlaması (cp1254) emoji/Türkçe yolları yazamaz; ASCII JSON + bayt yazımı.
    sys.stdout.buffer.write(json.dumps(obj, ensure_ascii=True).encode("ascii"))
    sys.stdout.buffer.flush()
    return 0


def deny(reason):
    return emit({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": f"Kasa Koruması engelledi: {reason}. {GUIDE}",
        },
        "systemMessage": f"Kasa Koruması: {reason}. Kasada yalnız not tutulur.",
    })


def ask(reason):
    return emit({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": (
                f"Kasa Koruması soruyor: {reason}. İndirme, kurulum ya da dosya üretimiyse reddedin; not işiyse onaylayın."
            ),
        },
        "systemMessage": "Kasa Koruması: kasada yazma izinli işçi ya da worktree başlatılıyor.",
    })


SESSION_MAX_SEC = 6 * 3600
CODEX_SHELL_TOOLS = {"Bash", "shell", "shell_command", "local_shell", "exec_command", "unified_exec"}
PATCH_PATH_RE = re.compile(r"^\*\*\*\s*(?:Add File|Update File|Move to):\s*(.+?)\s*$", re.MULTILINE)


def _state_path(name):
    return os.path.join(STATE_DIR, name)


def _load_json(name):
    try:
        with open(_state_path(name), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_json(name, data):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = _state_path(name) + f".{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(tmp, _state_path(name))


def session_since(payload, now=None):
    """Kasa oturumunun ilk görüldüğü an (en çok SESSION_MAX_SEC geriye). Taramanın başlangıcı."""
    now = now or time.time()
    sid = str(payload.get("session_id") or "")
    if not sid:
        return now - SCAN_WINDOW_SEC
    data = _load_json("oturumlar.json")
    if sid not in data:
        data = {k: v for k, v in data.items() if now - v < 7 * 24 * 3600}
        data[sid] = now
        _save_json("oturumlar.json", data)
    return max(data[sid], now - SESSION_MAX_SEC)


def recent_foreign_files(since):
    """Kasada `since` anından sonra oluşmuş, kurala uymayan dosyalar."""
    found = []
    for root, dirs, files in os.walk(VAULT_N):
        dirs[:] = [d for d in dirs if os.path.normcase(d) not in FREE_DIRS]
        for name in files:
            if name.lower().startswith("pasted image"):  # Obsidian'a yapıştırılan resim eki (kullanıcının işi)
                continue
            path = os.path.join(root, name)
            if not file_problem(path, resolved=True):
                continue
            try:
                st = os.stat(path)
            except OSError:
                continue
            born = getattr(st, "st_birthtime", st.st_ctime)
            if born >= since:
                found.append(path)
    return found


def foreign_check(payload, when):
    found = recent_foreign_files(session_since(payload))
    if not found:
        return 0
    warned = _load_json("uyarilan.json")
    cutoff = time.time() - 24 * 3600
    warned = {k: v for k, v in warned.items() if v >= cutoff}
    new = [p for p in found if norm(p) not in warned]
    if not new:
        return 0
    stamp = time.time()
    for p in new:
        warned[norm(p)] = stamp
    _save_json("uyarilan.json", warned)
    names = [os.path.relpath(p, VAULT_N) for p in new[:10]]
    listing = "; ".join(names) + (f" (+{len(new) - 10} dosya daha)" if len(new) > 10 else "")
    return emit({
        "decision": "block",
        "reason": (
            f"Kasa Koruması: {when} kasada not dışı dosya oluştu: {listing}. "
            "Bu dosyaları silme ya da taşıma; kullanıcıya hangi dosyaların oluştuğunu söyle ve ne "
            "yapılacağını sor. " + GUIDE
        ),
        "systemMessage": "Kasa Koruması: kasada not dışı dosya oluştu: " + listing,
    })


def as_text(value):
    if isinstance(value, list):
        return " ".join(str(v) for v in value)
    return str(value or "")


def resolve(path, payload):
    path = path.strip().strip("\"'")
    if path and not os.path.isabs(path):  # göreli yol: oturum klasörüne göre çöz
        path = os.path.join(payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or "", path)
    return path


def main(argv):
    if "--kur" in argv[:-1]:
        return kur(argv[argv.index("--kur") + 1])
    if not hazirla():
        return 0
    host = argv[argv.index("--host") + 1] if "--host" in argv[:-1] else "claude"
    raw = sys.stdin.buffer.read().decode("utf-8", errors="replace")
    payload = json.loads(raw or "{}")
    event = payload.get("hook_event_name") or "PreToolUse"
    tool = payload.get("tool_name") or ""
    args = payload.get("tool_input") or {}
    if not isinstance(args, dict):
        args = {"command": args}
    shell_tools = CODEX_SHELL_TOOLS if host == "codex" else SHELL_TOOLS
    zone_session = session_in_zone(payload, host)

    if event == "Stop":
        if zone_session and not payload.get("stop_hook_active"):
            return foreign_check(payload, "bu oturumda")
        return 0

    if event == "PostToolUse":
        if tool in shell_tools and zone_session:
            return foreign_check(payload, "son komuttan sonra")
        return 0

    if zone_session:
        session_since(payload)  # oturumun ilk görüldüğü anı kaydet

    if host == "codex" and tool == "apply_patch":
        text = as_text(args.get("command") or args.get("input") or args.get("patch"))
        for path in PATCH_PATH_RE.findall(text):
            target = resolve(path, payload)
            problem = file_problem(target)
            if problem:
                return deny(problem)
        return 0

    if tool in FILE_TOOLS:
        path = resolve(args.get("file_path") or args.get("notebook_path") or "", payload)
        problem = file_problem(path)
        return deny(problem) if problem else 0

    if tool in shell_tools:
        if not zone_session:
            return 0
        command = as_text(args.get("command") or args.get("cmd"))
        problem = next(filter(None, (command_problem(command, ps) for ps in okumalar(payload, host))), None)
        if problem:
            return deny(problem)
        if host != "codex":
            question = worker_problem(command, payload, *okumalar(payload))
            if question:
                return ask(question)
        return 0

    return 0

def log_error():
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(os.path.join(STATE_DIR, "hata.log"), "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + traceback.format_exc(limit=3) + "\n")
    except Exception:
        pass


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:
        log_error()
        sys.exit(0)  # fail-open: kanca hatası oturumu bozmasın
