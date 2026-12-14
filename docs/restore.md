# Hermes plugin restore list

Every Hermes plugin on theww's machine, its source, and install command.
Lives in this repo so it is on GitHub when the PC needs a reset.

Verified 2026-12-09 against `~/.hermes/plugins/` and profile symlinks;
plugin convention added 2026-12-10.

## Plugin install convention (owner, 2026-12-10)

Plugins are installed **once, in the main profile** (the system owner —
it must be aware of everything available) and exposed to other profiles
by **symlink**. One copy per machine; `hermes plugins update <name>`
updates every profile at once. Never install per-profile copies.

```bash
# 1. install once — in the main profile, never with -p
hermes plugins install <source>#<subdir>

# 2. expose it to a profile: symlink the main install in
ln -s ~/.hermes/plugins/<name> ~/.hermes/profiles/<profile>/plugins/<name>

# 3. enable it for that profile
hermes -p <profile> plugins enable <name>
```

If the profile already has a copy (old pattern), remove it first —
verify it holds nothing unique, then swap:

```bash
rm -rf ~/.hermes/profiles/<profile>/plugins/<name>
ln -s ~/.hermes/plugins/<name> ~/.hermes/profiles/<profile>/plugins/<name>
hermes -p <profile> plugins enable <name>   # the swap resets enablement
```

Done example (toolbox-web → researcher, 2026-12-10):

```bash
ln -s ~/.hermes/plugins/toolbox-web ~/.hermes/profiles/researcher/plugins/toolbox-web
hermes -p researcher plugins enable toolbox-web
```

| Plugin | Source | Install | Notes |
|---|---|---|---|
| `toolbox-audio` | this repo | `hermes plugins install TheWhiteWord/toolbox#toolbox/audio` | symlink into each profile's `plugins/` dir, then `hermes -p <profile> plugins enable toolbox-audio` |
| `toolbox-vision` | this repo | `hermes plugins install TheWhiteWord/toolbox#toolbox/vision` | same per-profile symlink + enable pattern |
| `toolbox-web` | this repo | `hermes plugins install TheWhiteWord/toolbox#toolbox/web` | v0.2.0 (search + extraction tools); main-profile install symlinked to `researcher` 2026-12-10; config key `toolbox_web: {searxng_url, firecrawl_url, screenshot_dir}` |
| `toolbox-utils` | this repo | `hermes plugins install TheWhiteWord/toolbox#toolbox/utils` | **no per-profile symlink needed** — its providers/hooks are consumed by the gateway and desktop, default-home processes that multiplex every profile (verified 2026-12-14: the graphic profile's copy was removed and everything kept working); its `stt.provider` / `stt.streaming` / `tts.*` intent is applied per profile by the plugin's session-start hook |
| `swap-audio` | local only (no remote — see below) | copy `~/.hermes/plugins/swap-audio` (backup: `Plugins/Hermes/swap-audio` dev copy) | TTS/STT providers for all 7 profiles; symlinked per profile |
| `obsidian-vault` | github.com/TheWhiteWord/Obsidian-Vault | `hermes plugins install TheWhiteWord/Obsidian-Vault` | per-profile symlinks |
| `toolbox` (old, disabled) | github.com/TheWhiteWord/tts-toolbox-stream | `hermes plugins install TheWhiteWord/tts-toolbox-stream` | reference only; its `:8000` API is retired |
| `ponytail` | github.com/DietrichGebert/ponytail | `hermes plugins install DietrichGebert/ponytail` | |
| `white-words-scriptwriting` | git@github.com:TheWhiteWord/White-Words-Scriptwriting.git | `hermes plugins install TheWhiteWord/White-Words-Scriptwriting` | dev copy `Plugins/Hermes/white-words-scriptwriting` |

## Config keys the plugins read (Hermes config.yaml)

| Key | Used by |
|---|---|
| `toolbox_audio: {base_url, output_dir, voice}` | toolbox-audio |
| `toolbox_web: {searxng_url, firecrawl_url, screenshot_dir}` | toolbox-web (defaults `http://127.0.0.1:8888`, `http://localhost:3002`, `/home/davide/Pictures/firecrawl`) |
| `tts.provider`, `tts.<provider>.voice`, `stt.provider` | swap-audio |

## Machine services the tools depend on (outside Hermes)

| Service | Unit | Critical config |
|---|---|---|
| SearXNG (`:8888`) | `/home/davide/searxng/docker-compose.yml` (docker) | `searxng/settings.yml`: json format enabled; `general.contact_url` **required** or the wikipedia/wikidata/openstreetmap engines silently fail to register |
| firecrawl-local (`:3002`) | systemd user `firecrawl-local.service` | `FIRECRAWL_CLOUD=off`; `FIRECRAWL_CHROME_PATH=/home/davide/.local/share/flatpak/app/com.google.Chrome/current/active/files/extra/chrome` (flatpak Chrome — without it: no screenshot, no JS rendering) |

## Known gaps (not a priority, per owner 2026-12-09)

- `swap-audio` has **no git remote** — the most critical plugin (all TTS/STT)
  is single-point-of-failure until pushed. Dev copy in `Plugins/Hermes/swap-audio`
  shares the risk (same disk).
- `agent-communication` (`Plugins/Hermes/agent-communication`): no remote.
