# Hermes plugin restore list

Every Hermes plugin on theww's machine, its source, and install command.
Lives in this repo so it is on GitHub when the PC needs a reset.

Verified 2026-12-09 against `~/.hermes/plugins/` and profile symlinks.

| Plugin | Source | Install | Notes |
|---|---|---|---|
| `toolbox-audio` | this repo | `hermes plugins install TheWhiteWord/toolbox#toolbox/audio` | symlink into each profile's `plugins/` dir, then `hermes -p <profile> plugins enable toolbox-audio` |
| `toolbox-vision` | this repo | `hermes plugins install TheWhiteWord/toolbox#toolbox/vision` | same per-profile symlink + enable pattern |
| `toolbox-web` | this repo | `hermes plugins install TheWhiteWord/toolbox#toolbox/web` | searxng tools; config key `toolbox_web.searxng_url` (default `http://127.0.0.1:8888`); new 2026-12-09, per-profile symlink + enable pending |
| `swap-audio` | local only (no remote — see below) | copy `~/.hermes/plugins/swap-audio` (backup: `Plugins/Hermes/swap-audio` dev copy) | TTS/STT providers for all 7 profiles; symlinked per profile |
| `obsidian-vault` | github.com/TheWhiteWord/Obsidian-Vault | `hermes plugins install TheWhiteWord/Obsidian-Vault` | per-profile symlinks |
| `toolbox` (old, disabled) | github.com/TheWhiteWord/tts-toolbox-stream | `hermes plugins install TheWhiteWord/tts-toolbox-stream` | reference only; its `:8000` API is retired |
| `ponytail` | github.com/DietrichGebert/ponytail | `hermes plugins install DietrichGebert/ponytail` | |
| `white-words-scriptwriting` | git@github.com:TheWhiteWord/White-Words-Scriptwriting.git | `hermes plugins install TheWhiteWord/White-Words-Scriptwriting` | dev copy `Plugins/Hermes/white-words-scriptwriting` |

## Config keys the plugins read (Hermes config.yaml)

| Key | Used by |
|---|---|
| `toolbox_audio: {base_url, output_dir, voice}` | toolbox-audio |
| `tts.provider`, `tts.<provider>.voice`, `stt.provider` | swap-audio |

## Known gaps (not a priority, per owner 2026-12-09)

- `swap-audio` has **no git remote** — the most critical plugin (all TTS/STT)
  is single-point-of-failure until pushed. Dev copy in `Plugins/Hermes/swap-audio`
  shares the risk (same disk).
- `agent-communication` (`Plugins/Hermes/agent-communication`): no remote.
