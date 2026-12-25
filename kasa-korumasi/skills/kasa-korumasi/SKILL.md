---
name: kasa-korumasi
description: Set up or adjust the guard that keeps programs, archives and other non-note files out of the user's Obsidian vault. Use when the user wants to set the vault path, allow a folder or file type, or asks why a write was blocked. Türkçe - kasa koruması, kasa yolunu ayarla, neden engellendi.
---

# Kasa Koruması

The hook does nothing until the vault path is set. Ask the user for it, then run:

```
python "${CLAUDE_PLUGIN_ROOT}/kasa_korumasi.py" --kur "<full path of the vault>"
```

Settings are in `~/.kasa-korumasi/ayar.json`:

- `serbest_klasorler`: folders in the vault where any file is allowed, such as `["Ekler"]`.
- `serbest_uzantilar`: extra allowed file types, such as `[".png"]`. Notes (`.md`, `.canvas`, `.base`, `.csv`, `.txt`) are always allowed.
- `calisma_klasoru`: a folder outside the vault that is suggested for downloads and builds.

Change these only when the user asks.

What it does: in every session, writing a non-note file into the vault is denied. In a session opened inside the vault, commands that download, install, clone, pack, unpack or convert files are denied whatever their target, and starting a worker agent with write access or a git worktree asks the user.

When something is blocked, do not look for another way around it. Say what was blocked. A file can be written outside the vault; a blocked command needs a new session opened in a folder outside the vault. Errors are in `~/.kasa-korumasi/hata.log`; on an error the hook allows the action.
