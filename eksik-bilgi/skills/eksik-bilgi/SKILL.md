---
name: eksik-bilgi
description: Show and close the questions agents looked for in the user's notes and could not find, or set up which note folders are watched. Use when the user asks what is missing in their notes. Türkçe - eksik bilgi, notlarımda ne eksik, eksikleri göster.
---

# Eksik Bilgi

```
python "${CLAUDE_PLUGIN_ROOT}/eksik_bilgi.py" kur "<note folder>" ["<folder>" ...]
python "${CLAUDE_PLUGIN_ROOT}/eksik_bilgi.py" liste
python "${CLAUDE_PLUGIN_ROOT}/eksik_bilgi.py" kapat <id>
```

- Nothing is recorded until `kur` has set the folders. If the user searches notes with their own command, add it as `--komut "search.py find"`; options between the words are fine.
- When showing the list, first check whether the answer is already in the notes: the agent that recorded a question may have searched badly. Say which ones you found.
- Offer to write the missing notes from what the user tells you. Never make up an answer. Close a question only after its note exists or the user drops it.
