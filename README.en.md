# Hafıza ve Kasa (Memory and Vault)

[Türkçe](README.md) · **English**

**Small tools that help your agent remember why things were done, search your notes, and protect your Obsidian vault.** Each tool installs on its own; take only what you want. Skills are in English, messages from the tools are in Turkish.

| Tool | What it does |
| --- | --- |
| [Sistem Hafızası](sistem-hafizasi) (System Memory) | Keeps a card on why each system you built is the way it is, and has the agent update it when the system changes |
| [Not Bul](notbul) (Find a Note) | Searches your notes with everyday Turkish questions and measures how well that search works |
| [Kasa Koruması](kasa-korumasi) (Vault Guard) | Stops the agent from putting programs, archives and similar files into your Obsidian vault |
| [Eksik Bilgi](eksik-bilgi) (Missing Notes) | Collects the questions the agent looked for in your notes and could not find |
| [Hatıra](hatira) (Keepsake) | Collects your own messages so the agent can later propose what is worth remembering |

## Install

With the Claude Code CLI; skip the lines you do not want:

```text
claude plugin marketplace add bugrameric/hafiza-ve-kasa
claude plugin install sistem-hafizasi@hafiza-ve-kasa
claude plugin install kasa-korumasi@hafiza-ve-kasa
claude plugin install eksik-bilgi@hafiza-ve-kasa
claude plugin install hatira@hafiza-ve-kasa
claude plugin install notbul@hafiza-ve-kasa
```

Needs Python 3.11 or later, reachable as `python`, and no extra packages. The tools do nothing until you ask your agent to set them
up. None of the scripts make network or model calls.

## Sistem Hafızası

Each system gets a card: what it does, why it was built this way, what was tried and dropped, what to watch out for. If the agent
changes a registered file and tries to finish without updating the card, the hook stops it once and asks. When a skill file changes,
it also asks the agent to clear out sentences that are no longer true. Cards live in `~/.sistem-hafizasi`.

## Not Bul

Finds a note when you no longer remember the words you used in it. It compares the first five letters of each word, which suits
Turkish suffixes, scores long notes in parts, and also reads a `Böyle de sorulur:` ("also asked as") line at the end of a note.
`karne.py` runs your own questions and tells you how often the right note is among the first five results.

- It matches words, not meaning. Measured on one person's 428 notes; the numbers are in the Turkish README.
- Notes marked private and folders with sensitive names are skipped. An agent that can open files can still read them.
- It keeps shortened words of your notes in a local cache; `--onbelleksiz` turns that off.

## Kasa Koruması

- In any session, the agent can write only notes to the vault (`.md`, `.canvas`, `.base`, `.csv`, `.txt`).
- In a session opened inside the vault, commands that download, install, pack, unpack or convert files (`pandoc`, `ffmpeg`) are
  blocked whatever their target. Starting a worker agent that can write (`codex exec`, `agy`) or a git worktree asks you first.
- Other files that appear in the vault after a command are reported, not deleted.
- Allow more file types or folders in `~/.kasa-korumasi/ayar.json`.

It prevents accidents; it is not a security boundary. It recognises commands by their text, so a download written another way can
pass. If the hook fails, it allows the action.

## Eksik Bilgi

When the agent searches your notes, the hook reminds it once per session to write down what it could not find. Later you ask what is
missing. The agent decides what counts as missing, so it can forget or be wrong. Questions are kept as plain text in
`~/.eksik-bilgi`. Known key and password formats are refused, but the filter does not recognise personal details such as health or
money.

## Hatıra

Your own messages collect on this computer in `~/.hatira` for 60 days. When you ask, the agent reads them and proposes memories with
evidence; nothing is stored without your approval. Reviewed messages are deleted from the queue.

- Messages are stored as **plain text**. A message that looks like it holds a password, key, IBAN, card or ID number is never
  stored, but the filter cannot catch everything.
- A message containing "don't save" or "kaydetme" is not stored.
- During a review the messages go to the model you use.

## Codex

The plugins are for Claude Code. The same scripts can be hooked up by hand in `~/.codex/hooks.json`; the Turkish README lists the
commands. This setup has not been tested in a real Codex session.

## Tested on

Windows 10, Python 3.13 and Claude Code 2.1.325. Not tested on macOS or Linux.

## License

[MIT](LICENSE)
