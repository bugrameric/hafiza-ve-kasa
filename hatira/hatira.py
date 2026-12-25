#!/usr/bin/env python3
"""Hatıra: yazdığınız mesajları bu bilgisayarda biriktirir; ajan sonra okuyup hafızaya alınacakları size önerir.

    python hatira.py kur                         toplamayı açar (kurulana kadar hiçbir şey kaydedilmez)
    python hatira.py durum                       bekleyen mesaj sayısı ve tarih aralığı
    python hatira.py aktar --klasor <klasör>     bekleyenleri okunacak parçalara yazar
    python hatira.py isaretle --klasor <klasör>  aktarılanları kuyruktan ve klasörden siler
    python hatira.py durdur [--sil]              toplamayı kapatır; --sil bekleyen mesajları da siler
    python hatira.py kanca                       UserPromptSubmit kancası; olayı stdin'den okur

Yalnız sizin yazdığınız mesaj saklanır; ajanın cevabı, dosya yolu ve oturum kimliği saklanmaz. Ağ ve model çağrısı yapmaz.
Veri: ~/.hatira (başka klasör için HATIRA_HOME). 60 günü geçen mesaj kendiliğinden silinir.
"""
import argparse
import contextlib
from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets
import sys
import time

EV = Path(os.environ.get('HATIRA_HOME') or Path.home() / '.hatira')
KUYRUK = EV / 'bekleyen'
AYAR = EV / 'ayar.json'
KAYIT_ADI = re.compile(r'\d{13}-[0-9a-f]{12}\.json')
PARCA_ADI = re.compile(r'parca-\d+\.txt')
GUN = 24 * 60 * 60
EN_KISA, EN_UZUN = 80, 32_000  # karakter
PARCA_BOYU = 55_000
MESAJ_BOYU = 2_000  # aktarırken tek mesajdan en çok bu kadarı yazılır

# "Bunu kaydetme" anlamına gelen sözler; mesajın tamamını dışarıda bırakır
KAYDETME = re.compile(r"(?<!\w)(?:kaydetme|hat[ıi]rlama|saklama|no-memory|do not (?:save|remember)|don['’]t (?:save|remember))(?!\w)", re.I)
# Gizli değere benzeyen mesaj temizlenmez, hiç kaydedilmez. Her gizli değeri tanımaz.
GIZLI = re.compile(
    r"\b(?:[srp]k|gh[oprsu]|github_pat|glpat|npm|hf|xox[a-z])[-_][\w-]{10,}|AIza[\w-]{30,}|\bAKIA[0-9A-Z]{12,}|\beyJ[\w-]{10,}|-----BEGIN"
    r"|\b(?:password|passwd|passphrase|secret|api[ _-]?key|parola|şifre|sifre|gizli\s+anahtar)\w*"
    r"|\b(?:access|refresh|bearer)?[ _-]?token\s*[:=]\s*\S|\bBearer\s+\S{12,}"
    r"|\bTR\d{2}(?:\s?\d){22}\b|\b(?:\d[ -]?){13,19}\b|\b[1-9]\d{10}\b", re.I)
# İstemcinin kullanıcı mesajının çevresine eklediği bloklar
EK_BLOK = re.compile(r'<(system-reminder|in-app-browser-context|ide_\w+)\b[^>]*>.*?</\1>', re.S)
# Araçların ve başka ajanların yazdığı mesajlar
MAKINE = re.compile(r'\s*(?:<(?:task-notification|agent-message|cross-session-message|command-name|local-command|heartbeat|task)\b'
                    r'|You are a (?:reviewer )?worker|İşçisin|Automation: |/\w)')
KATLA = str.maketrans('ıİşŞğĞüÜöÖçÇ', 'iissgguuoocc')
# Kısa mesaj yalnız bunlardan birini taşıyorsa saklanır
KISISEL = re.compile(
    r"\b(?:bundan (?:sonra|boyle)|her zaman|hicbir zaman|asla|her seferinde|tercih\w*|sev(?:iyorum|miyorum|erim|mem)|nefret\w*"
    r"|hosuma git\w*|rahatsiz\w*|bir daha|unutma|aklinda tut|hatirla|ben bir|benim \w+|aliskanlig\w*|genelde|kendimi?"
    r"|prefer\w*|from now on|always|never|i (?:like|love|hate|dislike|am a)|don'?t like|call me|remember)\b")


def dogrudan(metin):
    """Kod bloğu ve alıntı dışındaki metin: kullanıcının kendi sözü."""
    metin = re.sub(r'```.*?```', ' ', metin, flags=re.S)
    return '\n'.join(s for s in metin.splitlines() if not s.lstrip().startswith('>'))


def uygun(metin):
    """Saklanacak metin; saklanmayacaksa None."""
    metin = EK_BLOK.sub('', metin).strip()
    soz = dogrudan(metin)
    if not soz.strip() or len(metin) > EN_UZUN or MAKINE.match(metin) or KAYDETME.search(soz.replace('İ', 'i')) or GIZLI.search(metin.replace('İ', 'i')):
        return None
    if len(metin) < EN_KISA and not KISISEL.search(soz.translate(KATLA).lower()):
        return None
    return metin


def ozel_klasor(klasor):
    klasor.mkdir(parents=True, exist_ok=True)
    if os.name != 'nt':
        klasor.chmod(0o700)


def yaz(yol, metin, kip='x'):
    with open(yol, kip, encoding='utf-8', opener=lambda y, b: os.open(y, b, 0o600)) as f:
        f.write(metin)


def bekleyenler():
    """[(dosya, zaman, metin)], eskiden yeniye. Okunamayan dosya atlanır."""
    if KUYRUK.is_dir():
        eskileri_sil()
    sonuc = []
    for ad in sorted(os.listdir(KUYRUK)) if KUYRUK.is_dir() else ():
        if KAYIT_ADI.fullmatch(ad):
            with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
                veri = json.loads((KUYRUK / ad).read_text(encoding='utf-8'))
                sonuc.append((ad, float(veri['an']), str(veri['mesaj'])))
    return sonuc


def eskileri_sil():
    gun = int(ayar_oku().get('gun', 60))
    for ad in os.listdir(KUYRUK):
        if KAYIT_ADI.fullmatch(ad) and time.time() - int(ad[:13]) / 1000 > gun * GUN:
            with contextlib.suppress(OSError):  # başka bir kanca o anda silmiş olabilir
                os.unlink(KUYRUK / ad)


def ayar_oku():
    try:
        return json.loads(AYAR.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return {}


def acik():
    return ayar_oku().get('acik') is True


def kanca(args):
    if not acik():
        return
    olay = json.loads(sys.stdin.buffer.read().decode('utf-8-sig'))
    metin = uygun(str(olay.get('prompt') or ''))
    ozel_klasor(KUYRUK)
    eskileri_sil()
    if metin:
        yaz(KUYRUK / f'{int(time.time() * 1000):013d}-{secrets.token_hex(6)}.json',
            json.dumps({'an': time.time(), 'mesaj': metin}, ensure_ascii=False))


def kur(args):
    ozel_klasor(EV)
    yaz(AYAR, json.dumps({'acik': True, 'gun': args.gun}), 'w')
    print(f'Toplama açıldı. Mesajlar {KUYRUK} içinde {args.gun} gün tutulur.')


def durdur(args):
    if EV.is_dir():
        yaz(AYAR, json.dumps({**ayar_oku(), 'acik': False}), 'w')
    silinen = 0
    if args.sil and KUYRUK.is_dir():
        for ad in os.listdir(KUYRUK):
            if KAYIT_ADI.fullmatch(ad):
                os.unlink(KUYRUK / ad)
                silinen += 1
    print('Toplama kapalı.' + (f' {silinen} mesaj silindi.' if args.sil else ''))


def gun_yaz(an):
    return f'{datetime.fromtimestamp(an):%Y-%m-%d %H:%M}'


def durum(args):
    b = bekleyenler()
    print('Toplama ' + ('açık' if acik() else 'kapalı') + f', {len(b)} mesaj bekliyor'
          + (f' ({gun_yaz(b[0][1])} - {gun_yaz(b[-1][1])}).' if b else '.'))


def aktar(args):
    klasor = Path(args.klasor).expanduser().resolve()
    if klasor.exists() and any(klasor.iterdir()):
        raise ValueError('klasör boş ya da yeni olmalı')
    b = bekleyenler()
    if not b:
        print('Bekleyen mesaj yok.')
        return
    parcalar, boy = [[]], 0
    for _, an, metin in b:
        blok = f'\n=== {gun_yaz(an)}\n' + (metin if len(metin) <= MESAJ_BOYU else metin[:MESAJ_BOYU] + ' [kısaltıldı]') + '\n'
        if boy and boy + len(blok) > PARCA_BOYU:
            parcalar.append([])
            boy = 0
        parcalar[-1].append(blok)
        boy += len(blok)
    ozel_klasor(klasor)
    for i, p in enumerate(parcalar, 1):
        yaz(klasor / f'parca-{i}.txt', ''.join(p))
    yaz(klasor / 'aktarim.json', json.dumps([ad for ad, _, _ in b]))
    print(f'{len(b)} mesaj, {len(parcalar)} parça: {klasor}')


def isaretle(args):
    klasor = Path(args.klasor).expanduser().resolve()
    adlar = json.loads((klasor / 'aktarim.json').read_text(encoding='utf-8'))
    if not isinstance(adlar, list) or not all(isinstance(a, str) and KAYIT_ADI.fullmatch(a) for a in adlar):
        raise ValueError('aktarim.json bozuk, hiçbir şey silinmedi')
    for ad in adlar:
        (KUYRUK / ad).unlink(missing_ok=True)
    for ad in os.listdir(klasor):  # yalnız aktar komutunun yazdıkları
        if PARCA_ADI.fullmatch(ad) or ad == 'aktarim.json':
            (klasor / ad).unlink()
    with contextlib.suppress(OSError):  # içinde başka dosya varsa klasör kalır
        klasor.rmdir()
    print(f'{len(adlar)} mesaj kuyruktan silindi.')


def main(argv=None):
    for akis in (sys.stdout, sys.stderr):
        if hasattr(akis, 'reconfigure'):
            akis.reconfigure(encoding='utf-8', errors='replace')
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    alt = p.add_subparsers(dest='komut', required=True)
    for ad, is_ in (('kanca', kanca), ('kur', kur), ('durum', durum), ('aktar', aktar), ('isaretle', isaretle), ('durdur', durdur)):
        a = alt.add_parser(ad)
        a.set_defaults(is_=is_)
        if ad in ('aktar', 'isaretle'):
            a.add_argument('--klasor', required=True)
        if ad == 'kur':
            a.add_argument('--gun', type=int, choices=range(1, 366), default=60, metavar='1-365')
        if ad == 'durdur':
            a.add_argument('--sil', action='store_true')
    try:
        args = p.parse_args(argv)
        args.is_(args)
    except SystemExit as cikis:  # argparse hatası 2 döner; istemci bunu engel sayardı
        return 1 if cikis.code else 0
    except Exception as hata:  # hata metnine mesaj içeriği karışmasın
        print(f'hatira: {hata if type(hata) is ValueError else type(hata).__name__}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
