#!/usr/bin/env python3
"""Sistem Hafızası: kurduğunuz sistemler için karar kartı kontrolü.

  python sistem_hafizasi.py --kur            kayıt dosyasını ve kart klasörünü oluşturur (varsa dokunmaz)
  python sistem_hafizasi.py --durum-goster   kayıt ve kart tazeliği, JSON
  python sistem_hafizasi.py --app claude-code|codex   Stop kancası; olayı stdin'den okur

Kanca: bu oturum kayıtlı bir sistemin dosyasını değiştirdiyse ve sistemin karar kartı o dosyadan eskiyse, modeli bir
kez durdurup kartı güncellemesini ister. Oturum bir SKILL.md değiştirdiyse geçersiz kalan eski metni ayıklamasını da ister.
Veri: ~/.sistem-hafizasi (başka klasör için SISTEM_HAFIZASI_HOME). Ağ ya da model çağrısı yapmaz; oturum kaydından
yalnız dosyayı bu oturumun yazıp yazmadığına bakar, metnini saklamaz.
"""
import argparse
import errno
import json
import os
import re
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(os.environ.get('SISTEM_HAFIZASI_HOME') or Path.home() / '.sistem-hafizasi')
TRANSCRIPT_LIMIT = 40_000_000  # en fazla son 40 MB okunur
SKILL_KOKLERI = ('.agents/skills', '.claude/skills', '.codex/skills', '.gemini/config/skills')
YAZAN_ARACLAR = {'edit', 'write', 'multiedit', 'notebookedit', 'apply_patch'}
BETIK_UZANTILARI = ('.py', '.ps1', '.sh', '.js', '.mjs', '.cmd', '.bat')
# Kabuk komutunda dosya yazma, kopyalama ya da silme izi; ">" yönlendirmesinde yalnız hedef dosya sayılır (YONLENDIRME)
YAZAN_KOMUT = re.compile(
    r'\b(?:set-content|add-content|out-file|clear-content|(?:copy|move|new|remove|rename)-item|writeall\w+|appendall\w+|'
    r'cp|mv|rm|tee|patch|robocopy|xcopy|git\s+(?:checkout|restore|apply|pull|merge|stash))\b'
    r'|\bsed\s+(?:-\w+\s+)*-i|\.write(?:_text|_bytes|lines)?\(|\bos\.(?:replace|rename)\(|\bshutil\.'
    r'|\bopen\([^)\n]*,\s*["\'][rb]*[wax+]')
YONLENDIRME = re.compile(r'(?<![-=>])>{1,2}\s*("[^"\n]*"|\'[^\'\n]*\'|[^\s;|&<>]+)')
# Durdurma metinlerinin ortak sonu: "cevabını aynen tamamla" denince ajan bütün cevabı ikinci kez yazıyordu.
BITIS = ('Kullanıcı önceki cevabını zaten görüyor; onu tekrarlama ve özetleme. Henüz cevap yazmadıysan şimdi yaz. '
         'Yazdıysan yalnız tek kısa cümle yaz; önceki cevabın bir soruyla bitiyorsa o soruyu son satırda yinele.')
GRACE = 60  # kart dosyadan en fazla bu kadar saniye eski olabilir (aynı işte peş peşe yazım)


def now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')


def norm(text):
    return unicodedata.normalize('NFC', str(text)).casefold()


def resolve(entry):
    """'~/...' ev klasörüne göre çözülür."""
    return Path(os.path.expanduser(str(entry)))


def load_registry(root=ROOT):
    data = json.loads((root / 'kayit.json').read_text(encoding='utf-8-sig'))
    systems = data.get('sistemler')
    if not isinstance(systems, list):
        raise ValueError('invalid_registry')
    return systems


def mtime(path):
    try:
        return path.stat().st_mtime
    except (OSError, AttributeError):
        return None


def freshness(system, root=ROOT):
    """Sistemin kartı ile dosyalarının değişme zamanlarını karşılaştırır."""
    card = root / system['kart']
    card_time = mtime(card)
    files = []
    for entry in system.get('dosyalar', []):
        path = resolve(entry)
        files.append((entry, path, mtime(path)))
    newest = max((t for _, _, t in files if t), default=None)
    stale = bool(card_time and newest and newest > card_time + GRACE)
    return dict(card=card, card_time=card_time, files=files, newest=newest, stale=stale)


def path_forms(path):
    """Transkriptte geçebilecek yazılış biçimleri (eğik çizgi yönü, JSON kaçışı, bağlantının gerçek yolu)."""
    text = norm(path)
    forms = set()
    variants = {text}
    real = norm(os.path.realpath(path)) if Path(path).is_absolute() else text
    variants.add(real)  # bağlantı (junction, symlink) üzerinden yazılmış olabilir
    for v in variants:
        forward = v.replace('\\', '/')
        back = forward.replace('/', '\\')
        forms.update({forward, back, back.replace('\\', '\\\\')})
        # JSON'da Türkçe harf ğ gibi kaçışlı da yazılabilir
        forms.update({json.dumps(forward)[1:-1].casefold(), json.dumps(back)[1:-1].casefold()})
    return forms


def _trie_regex(words):
    """Ortak öneki bir kez yazan (sıkıştırılmış ağaç) desen; her dal tek harften ayrılır, uzun biçim tercih edilir."""
    tail = '' in words
    groups = {}
    for w in words:
        if w:
            groups.setdefault(w[0], []).append(w[1:])
    parts = []
    for ch, rest in groups.items():
        lead = ch
        while rest and all(r and r[0] == rest[0][0] for r in rest) and '' not in rest:
            lead += rest[0][0]
            rest = [r[1:] for r in rest]
        sub = _trie_regex(rest) if rest != [''] else ''
        parts.append(re.escape(lead) + sub)
    body = parts[0] if len(parts) == 1 else '(?:' + '|'.join(parts) + ')'
    return '(?:' + body + ')?' if tail and body else body


def found_forms(text, forms):
    """forms içinden metinde geçenleri bulur: tüm biçimler ortak önekleri paylaşan tek derlenmiş desende
    toplanır, metin bir kez taranır. Her başlangıç konumunda en uzun eşleşme bulunur; onun öneki olan
    kısa biçimler de aynı konumda sayılır. Çakışan başlangıçlar için arama bir sonraki konumdan sürer."""
    forms = {f for f in forms if f}
    if not forms:
        return set()
    pattern = re.compile(_trie_regex(sorted(forms)))
    shorter = {}
    found, pos = set(), 0
    while len(found) < len(forms):
        m = pattern.search(text, pos)
        if not m:
            break
        hit = m.group(0)
        if hit not in shorter:
            shorter[hit] = [f for f in forms if hit.startswith(f)]
        found.update(shorter[hit])
        pos = m.start() + 1
    return found


def oturum_basi(path):
    """Oturum kaydının oluştuğu an. Linux'ta st_ctime her yazmada değişir; orada kayıttaki ilk zaman damgası okunur."""
    st = path.stat()
    if os.name == 'nt' or hasattr(st, 'st_birthtime'):
        return getattr(st, 'st_birthtime', st.st_ctime)
    return ilk_damga(path)


def ilk_damga(path):
    with path.open('rb') as handle:
        m = re.search(rb'"timestamp"\s*:\s*"([^"]+)"', handle.read(200_000))
    try:
        return datetime.fromisoformat(m[1].decode().replace('Z', '+00:00')).timestamp() if m else None
    except ValueError:
        return None


def read_transcript(path):
    try:
        p = Path(path)
        size = p.stat().st_size
        with p.open('rb') as handle:
            if size > TRANSCRIPT_LIMIT:
                handle.seek(size - TRANSCRIPT_LIMIT)
            raw = handle.read()
        return norm(raw.decode('utf-8', errors='replace')), oturum_basi(p)
    except (OSError, TypeError, ValueError):
        return None, None


def written_text(transcript):
    """Oturumun dosya yazan araç çağrıları: düzenlenen yollar, yazılan betikler ve yazma izi taşıyan komutlar.
    Okunan, listelenen ya da sohbette adı geçen dosyalar girmez. Metin norm() edilmiş JSONL'dir."""
    out = []
    for line in transcript.splitlines():
        if '"tool_use"' not in line:
            continue
        try:
            content = json.loads(line)['message']['content']
        except (ValueError, KeyError, TypeError):
            continue
        for item in content if isinstance(content, list) else ():
            args = item.get('input') if isinstance(item, dict) and item.get('type') == 'tool_use' else None
            if not isinstance(args, dict):
                continue
            if item.get('name') in YAZAN_ARACLAR:
                path = str(args.get('file_path') or args.get('notebook_path') or '')
                out.append(path)
                if path.endswith(BETIK_UZANTILARI) or not path:  # betik başka dosyayı değiştirebilir
                    out.append('\n'.join(v for v in args.values() if isinstance(v, str)))
            elif isinstance(args.get('command'), str):
                command = args['command']
                out.extend([command] if YAZAN_KOMUT.search(command) else YONLENDIRME.findall(command))
    return '\n'.join(out)


@contextmanager
def state_lock(state, deadline=None):
    # Aynı dosya üzerinde süreçler arası kilit; kilit dosyasını silmeyiz.
    with (state / 'sorulan.lock').open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt
            while True:
                try:
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK) and getattr(exc, 'winerror', None) != 33:
                        raise
                    if deadline is not None and time.monotonic() >= deadline:
                        raise TimeoutError('state_lock')
                    time.sleep(min(0.05, max(0, deadline - time.monotonic())) if deadline is not None else 0.05)
        else:
            import fcntl
            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if deadline is not None and time.monotonic() >= deadline:
                        raise TimeoutError('state_lock')
                    time.sleep(min(0.05, max(0, deadline - time.monotonic())) if deadline is not None else 0.05)
        try:
            yield
        finally:
            if os.name == 'nt':
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def stop_gate(app, event, root=ROOT, deadline=None):
    """Bu oturumun değiştirdiği sistemin kartı eskiyse bir kez durdur."""
    sid = event.get('session_id')
    path = event.get('transcript_path')
    if not isinstance(sid, str) or not re.fullmatch(r'[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}', sid) or not isinstance(path, str):
        return {}
    try:
        p = Path(path).resolve(strict=True)
        codex, claude = os.environ.get('CODEX_HOME'), os.environ.get('CLAUDE_CONFIG_DIR')
        base = Path(codex or Path.home() / '.codex') / 'sessions' if app == 'codex' else Path(claude or Path.home() / '.claude') / 'projects'
        parts = p.relative_to(base.resolve(strict=True)).parts
        if app == 'codex':
            valid = len(parts) == 4 and all(x.isdigit() and len(x) == n for x, n in zip(parts[:3], (4, 2, 2))) and re.fullmatch(r'rollout-\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}-' + re.escape(sid) + r'\.jsonl', parts[-1])
        else:
            valid = app == 'claude-code' and len(parts) == 2 and parts[-1] == sid + '.jsonl'
        if not valid or not p.is_file():
            return {}
    except (OSError, ValueError, RuntimeError):
        return {}
    transcript, started = read_transcript(p)
    if transcript is None:
        return {}
    if app == 'claude-code':  # Codex'in kayıt biçimi farklı; orada yolun geçmesi yeterli sayılır
        parts = [transcript, *(read_transcript(x)[0] or '' for x in (p.parent / sid / 'subagents').glob('*.jsonl')
                              if deadline is None or time.monotonic() < deadline - 5)]
        transcript = '\n'.join(map(written_text, parts))
    state = root / 'state'
    state.mkdir(parents=True, exist_ok=True)
    try:
        with state_lock(state, deadline):
            return _stop_gate_locked(app, sid, transcript, started, root, state)
    except TimeoutError:
        return {}


def changed_skills(started, already, home=None):
    """Oturum başladıktan sonra değişen skill'ler: [(kimlik, yol, yazılış biçimleri)]; bağlantılar tek skill sayılır."""
    groups = {}
    for base in SKILL_KOKLERI:
        folder = (home or Path.home()) / base
        for path in [*folder.glob('*/SKILL.md'), *folder.glob('*/*/SKILL.md')]:  # kategori klasörleri dahil
            changed = mtime(path)
            if not changed or not started or changed <= started:
                continue
            key = 'skill:' + norm(os.path.realpath(path))
            if key in already:
                continue
            # Köke göre yazılır; böylece tam yol, ~ ve $env:USERPROFILE biçimlerinin hepsi yakalanır
            groups.setdefault(key, (path, set()))[1].update(path_forms(f'{base}/{path.relative_to(folder).as_posix()}'))
    return [(key, path, forms) for key, (path, forms) in groups.items()]


def _stop_gate_locked(app, sid, transcript, started, root, state):
    asked_path = state / 'sorulan.json'
    try:
        asked = json.loads(asked_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        asked = {}
    if not isinstance(asked, dict):
        asked = {}
    now = time.time()
    # 30 günden eski oturum kayıtları okunurken atılır
    asked = {k: v for k, v in asked.items() if isinstance(v, dict) and now - v.get('t', 0) < 30 * 86400}
    key = app + ':' + sid
    entry = asked.get(key)
    already = set(entry.get('ids', []) if isinstance(entry, dict) else entry or [])
    due = []
    candidates = []  # (sistem, dosya girdisi, yazılış biçimleri); transkript bir kez taranır
    for system in load_registry(root):
        if system['id'] in already:
            continue
        info = freshness(system, root)
        if not info['card_time']:
            continue  # kartı hiç yazılmamış sistem --durum-goster çıktısında görünür; burada durdurmayız
        for entry, path, changed in info['files']:
            if not changed or changed <= info['card_time'] + GRACE:
                continue
            if started and changed <= started:
                continue  # bu oturum başlamadan önce değişmiş
            forms = path_forms(path)
            if path.is_relative_to(Path.home()):  # ~, $HOME ve $env:USERPROFILE ile yazılan yollar
                forms |= path_forms(path.relative_to(Path.home()))
            candidates.append((system, entry, forms))
    skills = changed_skills(started, already)
    wanted = set().union(*(f for _, _, f in candidates), *(f for _, _, f in skills))
    found = found_forms(transcript, wanted) if wanted else set()
    skills = [(key, path) for key, path, forms in skills if forms & found]
    done = set()
    for system, entry, forms in candidates:
        if system['id'] not in done and forms & found:
            due.append((system, entry))
            done.add(system['id'])
    if not due and not skills:
        return {}
    asked[key] = {'ids': sorted(already | {s['id'] for s, _ in due} | {k for k, _ in skills}), 't': now}
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=state, prefix='sorulan-', suffix='.tmp', delete=False) as handle:
            tmp = Path(handle.name)
            handle.write(json.dumps(asked, ensure_ascii=False))
        os.replace(tmp, asked_path)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()
    reasons = []
    if skills:
        log({'olay': 'skill_bakimi_istendi', 'app': app, 'skiller': [p.parent.name for _, p in skills]}, root)
        reasons.append(skill_reason([p for _, p in skills]))
    if not due:
        return {'decision': 'block', 'reason': reasons[0] + '\n\n' + BITIS}
    log({'olay': 'kart_istendi', 'app': app, 'sistemler': [s['id'] for s, _ in due]}, root)
    lines = '\n'.join(f"- {s['ad']}: değişen dosya {entry} -> kart: {(root / s['kart']).as_posix()}" for s, entry in due)
    reason = ('Sistem Hafızası: Bu oturumda aşağıdaki sistemin dosyasını değiştirdin ama karar kartı güncel değil. '
              'Bitirmeden önce kartı aç ve bu işte ne değiştiğini, nedenini ve (varsa) vazgeçilen yolları ilgili bölümlere kısaca ekle; '
              '"Son güncelleme" satırını yenile. Değişikliği sen yapmadıysan ya da yalnız biçimsel bir dokunuşsa karta bir satır '
              '"Not: <tarih> küçük değişiklik, karar etkisi yok" yaz.\n'
              + lines)
    return {'decision': 'block', 'reason': '\n\n'.join([reason, *reasons, BITIS])}


def skill_reason(paths):
    return ('Skill bakımı: Bu oturumda şu skill dosyası değişti:\n' + '\n'.join(f'- {p.as_posix()}' for p in paths) + '\n'
            'Dosyayı sen değiştirmediysen dokunma. Sen değiştirdiysen bitirmeden önce: '
            '(1) Dosyayı baştan sona oku; değişikliğinin geçersiz kıldığı adımı, uyarıyı, yolu, "ileride yapılacak" notunu ve çelişen cümleyi '
            'sil ya da düzelt. Yeni bilgiyi eskisinin yanına ekleyip bırakma. '
            '(2) Aynı eski bilgiyi diğer skill\'lerde ara (~/.agents, ~/.claude, ~/.codex ve ~/.gemini/config altındaki skills klasörleri); bulursan düzelt, yetkin yoksa raporda söyle. '
            'Bunları zaten yaptıysan yeniden yapma; ek bir şey düzelttiysen son cümlende söyle.')


def log(record, root=ROOT):
    state = root / 'state'
    state.mkdir(parents=True, exist_ok=True)
    record = dict(zaman=now_iso(), **record)
    with (state / 'gunluk.jsonl').open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + '\n')


def status(root=ROOT):
    out = []
    for system in load_registry(root):
        info = freshness(system, root)
        out.append(dict(id=system['id'], ad=system['ad'], kart_var=bool(info['card_time']),
                        kart_eski=info['stale'], eksik_dosya=[e for e, _, t in info['files'] if not t]))
    return out


def read_event(deadline):
    data = bytearray()
    changed = threading.Event()
    done = threading.Event()

    def pump():
        try:
            while len(data) < 1_000_000:
                chunk = os.read(0, min(65536, 1_000_000 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
                changed.set()
        except OSError:
            pass
        finally:
            done.set()
            changed.set()

    threading.Thread(target=pump, daemon=True).start()
    while True:
        changed.wait(max(0, deadline - time.monotonic()))
        changed.clear()
        try:
            text = bytes(data).decode('utf-8-sig').lstrip()
            event, end = json.JSONDecoder().raw_decode(text)
            if isinstance(event, dict) and not text[end:].strip():
                return event
        except ValueError:
            pass
        if done.is_set() or time.monotonic() >= deadline:
            return None


KART_SABLONU = """# <Sistem adı>: karar kartı

Son güncelleme: <YYYY-AA-GG>

## Ne yapar
<2-4 cümle: işi, kim için, ne zaman çalışır.>

## Dosyalar ve dokunduğu yerler
- Kod: <dosyalar>
- Ayar ve kanca: <hangi ayar dosyasının hangi satırı>
- Veri ve çıktı: <veri tabanı, klasör, günlük>
- Bağlı sistemler: <neyi etkiler, neyden etkilenir>

## Neden böyle kuruldu
- <tarih>: <karar>. Nedeni: <neden>

## Denenen ama vazgeçilen yollar
- <yol>: <neden bırakıldı>

## Değiştirmeden önce dikkat
- <kırılgan noktalar, izinler, yedek>

## Bilinmeyenler
- <bilinmeyen nedenler; uydurmayın, "bilinmiyor" yazın>

## Değişiklik notları
- <tarih>: <ne değişti, neden>
"""


def setup(root=ROOT):
    (root / 'kartlar').mkdir(parents=True, exist_ok=True)
    for name, body in (('kayit.json', '{"sistemler": []}\n'), ('kart-sablonu.md', KART_SABLONU)):
        try:
            with (root / name).open('x', encoding='utf-8') as handle:
                handle.write(body)
        except FileExistsError:
            pass
    return root


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--app', choices=('codex', 'claude-code'))
    p.add_argument('--kur', action='store_true')
    p.add_argument('--durum-goster', action='store_true')
    args = p.parse_args()
    state = ROOT / 'state'
    if args.kur:
        print(f'Hazır: {setup()}')
        return
    if args.durum_goster:
        if not (ROOT / 'kayit.json').is_file():
            p.error('önce --kur çalıştırın')
        print(json.dumps(status(), ensure_ascii=False, indent=1))
        return
    if not (ROOT / 'kayit.json').is_file():  # kurulmamış: sessiz kal
        print('{}')
        return
    output = {}
    deadline = time.monotonic() + 10.0
    try:
        event = read_event(min(deadline, time.monotonic() + 2.0))
        if isinstance(event, dict) and event.get('hook_event_name') == 'Stop' and args.app:
            output = stop_gate(args.app, event, deadline=deadline)
    except Exception as exc:  # kanca asla oturumu bozmasın
        try:
            state.mkdir(parents=True, exist_ok=True)
            (state / 'last-error.json').write_text(json.dumps({'type': type(exc).__name__, 'at': now_iso()}), encoding='utf-8')
        except OSError:
            pass
        output = {}
    print(json.dumps(output, ensure_ascii=True))


if __name__ == '__main__':
    main()
