#!/bin/sh
# Install the Mistral Vibe voice bridge into ~/.vibe.
#
#   ./install.sh
#
# Idempotent: re-running refreshes the files and never duplicates config.
# Vibe (the VS Code extension) re-reads config when a window reloads, so no
# restart is needed beyond reloading the VS Code window after installing.
set -eu

SRC="$(cd "$(dirname "$0")" && pwd)"
VIBE_HOME="${VIBE_HOME:-$HOME/.vibe}"
DEST="$VIBE_HOME/voice-bridge"
CONFIG="$VIBE_HOME/config.toml"
HOOKS="$VIBE_HOME/hooks.toml"

[ -x "$HOME/.local/bin/uv" ] || command -v uv >/dev/null 2>&1 || {
    echo "uv is required (https://docs.astral.sh/uv/)"; exit 1; }

# 1. Files ---------------------------------------------------------------
mkdir -p "$DEST"
cp "$SRC/vibe_voice_bridge.py" "$SRC/start.sh" "$SRC/autostart.sh" "$DEST/"
chmod 755 "$DEST/start.sh" "$DEST/autostart.sh"

# 2. Hook: start the bridge at every Vibe session start ------------------
if [ ! -f "$HOOKS" ] || ! grep -q "voice-bridge-autostart" "$HOOKS"; then
    touch "$HOOKS"
    cat >>"$HOOKS" <<'EOF'

# The voice-bridge entry starts the local STT/TTS bridge (llama-swap backed)
# whenever a session opens and it is not already running.

[[hooks]]
name = "voice-bridge-autostart"
type = "session_start"
command = "~/.vibe/voice-bridge/autostart.sh"
EOF
    echo "hooks.toml: added voice-bridge-autostart"
fi

# 3. Config: providers, models, actives ----------------------------------
# Vibe's voice clients require a resolved credential before they connect,
# even for a local provider: with no API key env var and no Mistral OIDC
# sign-in they abort with "No Mistral credential". The dummy key below
# satisfies that check without any Mistral involvement (the bridge ignores
# the Authorization header), so voice works whatever the account state.
VIBE_ENV="$VIBE_HOME/.env"
if [ ! -f "$VIBE_ENV" ]; then
    printf 'VOICE_BRIDGE_API_KEY=local\n' > "$VIBE_ENV"
    echo ".env: created with dummy VOICE_BRIDGE_API_KEY"
elif ! grep -q "^VOICE_BRIDGE_API_KEY=" "$VIBE_ENV"; then
    printf 'VOICE_BRIDGE_API_KEY=local\n' >> "$VIBE_ENV"
    echo ".env: added dummy VOICE_BRIDGE_API_KEY"
fi

# Scalars must sit before the first table header; tables append at the end.
# Both placements are checked with a real TOML parse, so re-runs are no-ops.
VIBE_CONFIG="$CONFIG" SRC_DIR="$SRC" uv run --quiet --python 3.12 python - <<'PYEOF'
import os
import tomllib

config_path = os.environ["VIBE_CONFIG"]
with open(config_path, "rb") as fh:
    raw = fh.read()
text = raw.decode("utf-8")
data = tomllib.loads(text)

# A voice block from an older installer (api_key_env_var = "") must be
# replaced: without the named dummy key the dictation client aborts with
# "No Mistral credential". The block always lives at EOF, so cut there.
MARKER = "# Voice: local inference via"
stale = ("voice-bridge" in text and "VOICE_BRIDGE_API_KEY" not in text
         and MARKER in text)
if stale:
    backup = config_path + ".bak"
    with open(backup, "w") as fh:
        fh.write(text)
    text = text[:text.index(MARKER)].rstrip() + "\n"
    data = tomllib.loads(text)
    with open(config_path, "w") as fh:
        fh.write(text)
    print("config.toml: replaced the stale voice block (backup at config.toml.bak)")
    raw = text.encode("utf-8")

scalars = []
if "active_transcribe_model" not in data:
    scalars.append(('active_transcribe_model', '"qwen3_asr"'))
if "active_tts_model" not in data:
    scalars.append(('active_tts_model', '"pocket_tts"'))

blocks = []
if not any(p.get("name") == "voice-bridge" for p in data.get("transcribe_providers", [])):
    blocks.append("""
[[transcribe_providers]]
name = "voice-bridge"
api_base = "http://127.0.0.1:8766"
api_key_env_var = "VOICE_BRIDGE_API_KEY"
client = "mistral"
""")
if not any(m.get("alias") == "qwen3_asr" for m in data.get("transcribe_models", [])):
    blocks.append("""
[[transcribe_models]]
name = "qwen3_asr"
provider = "voice-bridge"
alias = "qwen3_asr"
sample_rate = 16000
encoding = "pcm_s16le"
""")
if not any(p.get("name") == "voice-bridge" for p in data.get("tts_providers", [])):
    blocks.append("""
[[tts_providers]]
name = "voice-bridge"
api_base = "http://127.0.0.1:8766"
api_key_env_var = "VOICE_BRIDGE_API_KEY"
client = "mistral"
""")
if not any(m.get("alias") == "pocket_tts" for m in data.get("tts_models", [])):
    blocks.append("""
[[tts_models]]
name = "pocket_tts"
provider = "voice-bridge"
alias = "pocket_tts"
voice = "eve"
response_format = "wav"
""")

if not scalars and not blocks:
    print("config.toml: already up to date")
else:
    lines = raw.decode("utf-8").splitlines(keepends=True)
    if scalars:
        insert_at = None
        for i, line in enumerate(lines):
            if line.startswith("active_model"):
                insert_at = i + 1
                break
        if insert_at is None:
            for i, line in enumerate(lines):
                if line.startswith("["):
                    insert_at = i
                    break
        if insert_at is None:
            insert_at = len(lines)
        lines.insert(insert_at, "".join(f"{k} = {v}\n" for k, v in scalars))
    text = "".join(lines)
    if blocks:
        text += "\n# Voice: local inference via ~/.vibe/voice-bridge (llama-swap)." \
                "\n# Dictation -> qwen3_asr, narration -> pocket_tts/eve." \
                " No Mistral billing involved.\n"
        text += "".join(blocks)
    with open(config_path + ".bak", "w") as fh:  # pre-install state
        fh.write(raw.decode("utf-8"))
    with open(config_path, "w") as fh:
        fh.write(text)
    print(f"config.toml: added {len(scalars)} setting(s), "
          f"{len(blocks)} table block(s) (backup at config.toml.bak)")
PYEOF

# 4. Restart any running bridge so the new code takes effect -------------
if curl -sf -m 2 http://127.0.0.1:8766/health >/dev/null 2>&1; then
    pgrep -f "$DEST/vibe_voice_bridge.py" | xargs -r kill
    sleep 1
fi

# 5. Start it (detached survives this script) ----------------------------
setsid "$DEST/autostart.sh" >/dev/null 2>&1 < /dev/null &
sleep 3
if curl -sf -m 3 http://127.0.0.1:8766/health >/dev/null 2>&1; then
    echo "bridge: running on http://127.0.0.1:8766"
else
    echo "bridge: not up yet - check $DEST/bridge.log"
fi

# 6. Sanity check llama-swap ---------------------------------------------
if curl -sf -m 3 http://127.0.0.1:8080/health >/dev/null 2>&1; then
    echo "llama-swap: reachable"
else
    echo "llama-swap: NOT reachable on http://127.0.0.1:8080 - start it first"
fi

echo
echo "Done. Reload the VS Code window so Vibe re-reads config.toml,"
echo "then use voice input / narration as usual."
