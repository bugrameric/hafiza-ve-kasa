---
name: notbul
description: Search the user's Markdown or Obsidian notes with an everyday question, or measure how often that search finds the right note. Use when the answer may be in the user's notes. Türkçe - notlarımda ara, notlarımda var mı, not bul, karne çıkar.
---

# Not Bul

```
python "${CLAUDE_PLUGIN_ROOT}/notbul.py" --klasor "<note folder>" [--haric "<folder>"] "<question>"
python "${CLAUDE_PLUGIN_ROOT}/karne.py" --klasor "<note folder>" --sorular "<questions.json>"
```

- Ask for the note folder once. To remember it, offer to set the `NOTBUL_KLASOR` environment variable; then `--klasor` can be left out.
- Search with the user's own words, in the language of the notes. Open the note that comes up and read it before answering.
- If it prints `UYARI`, or the notes do not answer the question, search again with three different wordings. Still nothing: say it is not in the notes.
- Notes marked private and folders with sensitive names are left out on purpose. Do not open them to get around this.
- To make a note easier to find, propose a last line `Böyle de sorulur: ...` with the ways the user would ask for it. Write it only after the user agrees.
- For a scorecard, help the user write 20-30 questions without looking at the notes. Format: `${CLAUDE_PLUGIN_ROOT}/ornek/sorular.json`.
