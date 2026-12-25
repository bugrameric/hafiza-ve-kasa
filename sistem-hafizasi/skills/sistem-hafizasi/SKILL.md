---
name: sistem-hafizasi
description: Read and update the decision cards of the systems the user has built (hooks, scripts, automations). Use before changing one of these systems, after setting up a new one, and when the Sistem Hafızası hook asks for a card update. Türkçe - sistem hafızası, karar kartı, bu sistem neden böyle kuruldu.
---

# Sistem Hafızası

Lasting knowledge about a system lives in its decision card, not in a conversation: what it does, why it was built this way, what was tried and dropped, what to watch out for.

Files in `~/.sistem-hafizasi/`: `kayit.json` (the registry), `kartlar/<id>.md` (the cards), `kart-sablonu.md` (the template). If the folder is missing, offer to create it:

```
python "${CLAUDE_PLUGIN_ROOT}/sistem_hafizasi.py" --kur
```

`--durum-goster` lists every system and whether its card is missing or outdated.

## Before you change a system

1. Find which system the file belongs to in `kayit.json`, and which others share it.
2. Read those cards. "Denenen ama vazgeçilen yollar" (tried and dropped) and "Değiştirmeden önce dikkat" (watch out) matter most.
3. If the card does not answer a "why?" your change depends on, ask the user. Do not guess.

## After you change it

Add a dated line to "Değişiklik notları", update "Neden böyle kuruldu" and "Denenen ama vazgeçilen yollar" if they changed, and refresh "Son güncelleme". If you forget, the hook stops you once and asks.

## When you set up a new system

1. Add it to `kayit.json`:

   ```json
   {"sistemler": [{"id": "yedekleme", "ad": "Gece yedeği", "dosyalar": ["~/betikler/yedek.py"], "kart": "kartlar/yedekleme.md"}]}
   ```

   Leave shared settings files out of `dosyalar`; they change in every job and would trigger the hook each time.
2. Write the card from the template.

## Rules

- Do not invent reasons. Put what you do not know under "Bilinmeyenler".
- Never write keys, tokens or passwords into a card; point to the file and line instead.
- When new information makes an old line wrong, fix or delete the old line.
