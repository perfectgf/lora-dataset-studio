#!/bin/bash
# LoRA Dataset Studio on a vast.ai machine: first-boot provisioning.
#
# Runs on vast.ai's ComfyUI image (vastai/comfy), as the template's
# PROVISIONING_SCRIPT or from an on-start script. It installs the public LDS
# beside the image's ComfyUI, points LDS at that ComfyUI and hands LDS to
# supervisor. The image's Instance Portal (Caddy) publishes LDS behind the
# instance's own authentication, so LDS itself listens on loopback only: an
# unauthenticated request never reaches it.
#
# Safe to run again: every step checks what is already there and keeps the
# user's settings. Outside the trial diagnostics (LDS_PROVISION_DIAG=1), the
# script reads, prints and stores no credential.
set -u

LDS_REPO=${LDS_REPO:-https://github.com/perfectgf/lora-dataset-studio.git}
LDS_BRANCH=${LDS_BRANCH:-v2}
LDS_DIR=${LDS_DIR:-/workspace/lora-dataset-studio}
LDS_DATA=${LDS_DATA:-/workspace/lds-data}
LDS_INTERNAL_PORT=${LDS_INTERNAL_PORT:-15050}
COMFY_DIR=${COMFY_DIR:-/workspace/ComfyUI}
COMFY_INTERNAL_PORT=${COMFY_INTERNAL_PORT:-18188}
SUPERVISOR_CONF=/etc/supervisor/conf.d/lora-dataset-studio.conf
LOG=/var/log/portal/lora-dataset-studio.log
REPORT=$LDS_DATA/cloud-provision.json
T0=$(date +%s)
SUDO=""
[ "$(id -u)" -ne 0 ] && SUDO="sudo"
# Report writer: the system Python if there is one, else the image's.
PYBIN=$(command -v python3 || echo /venv/main/bin/python)

say() { echo "[lds-provision] $(date -u +%H:%M:%S) $*"; }
elapsed() { echo $(( $(date +%s) - T0 )); }
FAILED=""
fail() { say "FAILED: $1"; FAILED="${FAILED}${FAILED:+,}$1"; }

$SUDO mkdir -p /var/log/portal
mkdir -p "$LDS_DATA"
rm -f "$REPORT"    # the previous start's: LDS shows its failed steps

# 1. OpenCV needs libGL: insightface pulls the non-headless opencv-python.
if ! ldconfig -p 2>/dev/null | grep -q 'libGL.so.1'; then
  say "installing libGL for OpenCV"
  { $SUDO apt-get update -qq \
    && $SUDO apt-get install -y -qq --no-install-recommends libgl1 \
    && { $SUDO apt-get install -y -qq --no-install-recommends libglib2.0-0t64 \
         || $SUDO apt-get install -y -qq --no-install-recommends libglib2.0-0; }; } >/dev/null 2>&1 \
    || fail libgl
fi
T_APT=$(elapsed)

# 2. The public LDS, as a Git checkout: "Update & restart" and the Patreon
#    channel both move a Git installation forward by fast-forward.
#    Cloned aside, then renamed: a machine stopped halfway starts over next time.
if [ ! -d "$LDS_DIR/.git" ]; then
  for try in 1 2 3 4 5; do
    say "cloning $LDS_BRANCH, attempt $try"
    rm -rf "$LDS_DIR.part"
    if git clone --quiet --branch "$LDS_BRANCH" --single-branch "$LDS_REPO" "$LDS_DIR.part" \
       && mv -T "$LDS_DIR.part" "$LDS_DIR"; then
      break
    fi
    sleep $((try * 15))
  done
  [ -d "$LDS_DIR/.git" ] || fail clone
fi
T_CLONE=$(elapsed)

# 3. LDS's own environment, never ComfyUI's: insightface pins numpy<2 and LDS
#    pins Pillow, both of which ComfyUI moves on its own schedule. Built on the
#    image's Python 3.12 (it ships pip), then filled with the core requirements,
#    so start.sh finds a healthy .venv and keeps it instead of rebuilding it
#    from whatever python3 the PATH offers.
VPY=$LDS_DIR/.venv/bin/python
if [ -d "$LDS_DIR/backend" ] && [ ! -x "$VPY" ]; then
  for base in /venv/main/bin/python3.12 /venv/main/bin/python python3.12 python3.11; do
    if command -v "$base" >/dev/null 2>&1 \
       && "$base" -c 'import sys; sys.exit(0 if (3, 11) <= sys.version_info[:2] <= (3, 12) else 1)' 2>/dev/null; then
      "$base" -m venv "$LDS_DIR/.venv" && break
      rm -rf "$LDS_DIR/.venv"
    fi
  done
fi
if [ -x "$VPY" ]; then
  "$VPY" -m pip install -q --disable-pip-version-check -r "$LDS_DIR/backend/requirements.txt" || fail requirements
else
  [ -d "$LDS_DIR/backend" ] && fail venv
fi
T_VENV=$(elapsed)

# 4. First boot only: point LDS at the image's ComfyUI. Every folder (models,
#    LoRAs, input, output) derives from comfyui.base_dir. An existing
#    config.json is the user's and stays untouched.
if [ ! -s "$LDS_DATA/config.json" ]; then
  cat > "$LDS_DATA/config.json" <<EOF
{
  "server": {"host": "127.0.0.1", "port": $LDS_INTERNAL_PORT},
  "comfyui": {"api_url": "http://127.0.0.1:$COMFY_INTERNAL_PORT", "base_dir": "$COMFY_DIR"}
}
EOF
fi

# 5. Supervisor runs LDS through start.sh, which keeps backend/supervise.py in
#    charge of "Update & restart" and plugin changes. Photo imports go in
#    requests under 90 MiB: the portal's Cloudflare tunnel carries at most
#    about 100 MB in one request. The image's Python 3.12
#    closes the PATH so start.sh always finds a supported interpreter.
$SUDO tee "$SUPERVISOR_CONF" >/dev/null <<EOF
[program:lora-dataset-studio]
command=/bin/bash $LDS_DIR/start.sh
directory=$LDS_DIR
environment=PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/venv/main/bin",LDS_HOST="127.0.0.1",LDS_PORT="$LDS_INTERNAL_PORT",LDS_OPEN_BROWSER="0",LDS_DATA_DIR="$LDS_DATA",LDS_CONFIG="$LDS_DATA/config.json",PYTHONUNBUFFERED="1",LDS_DATASET_IMPORT_MAX_UPLOAD_BYTES="94371840",LDS_CLOUD_MACHINE="1"
autostart=true
autorestart=true
startsecs=10
startretries=1000
stopasgroup=true
killasgroup=true
stopwaitsecs=30
stdout_logfile=$LOG
stdout_logfile_maxbytes=20MB
stdout_logfile_backups=2
redirect_stderr=true
EOF
# During a PROVISIONING_SCRIPT run supervisord may not be up yet: it then
# reads this file when it starts. Otherwise, load the program now.
for _ in $(seq 1 60); do
  if $SUDO supervisorctl reread >/dev/null 2>&1 && $SUDO supervisorctl update >/dev/null 2>&1; then
    break
  fi
  sleep 5
done
if [ -f /etc/portal.yaml ] && ! grep -q ":$LDS_INTERNAL_PORT" /etc/portal.yaml; then
  say "the Instance Portal does not publish LDS: add localhost:5050:$LDS_INTERNAL_PORT:/:LoRA Dataset Studio to PORTAL_CONFIG"
fi

# 6. Wait for LDS to answer (the first start installs nothing more), then
#    write a short report for the user and for support.
UP=false
for _ in $(seq 1 180); do
  if curl -fsS --max-time 3 "http://127.0.0.1:$LDS_INTERNAL_PORT/api/health" >/dev/null 2>&1; then
    UP=true
    break
  fi
  sleep 5
done
T_UP=$(elapsed)
say "LDS answering: $UP after ${T_UP}s"

# 7. Ollama, for automatic captions: the public LDS captions through the local
#    Ollama server at its default address, 127.0.0.1:11434. The same release
#    the LDS members runtime pins, checked by size and SHA-256 before it is
#    unpacked; GitHub first, the LDS mirror if GitHub fails. LDS is already
#    usable while this downloads; Setup then pulls the captioning model.
OLLAMA_VERSION=0.40.18
OLLAMA_FILE=ollama-linux-amd64.tar.zst
OLLAMA_SHA=b82649006cb5b54ed1237fa2d1a26a7f939a4fd03150033759acbff7ff315adf
OLLAMA_BYTES=1648243083
OLLAMA_DIR=/opt/lds-ollama
OLLAMA_MODELS_DIR=/workspace/ollama-models
if [ "$(uname -m)" = "x86_64" ] && [ ! -x "$OLLAMA_DIR/bin/ollama" ]; then
  say "installing Ollama $OLLAMA_VERSION"
  command -v zstd >/dev/null 2>&1 || { $SUDO apt-get update -qq && $SUDO apt-get install -y -qq --no-install-recommends zstd; } >/dev/null 2>&1
  PART=/workspace/.lds-ollama.part
  rm -f "$PART"
  for url in "https://github.com/ollama/ollama/releases/download/v$OLLAMA_VERSION/$OLLAMA_FILE" \
             "https://lds.perfectgf.fr/models/tools/$OLLAMA_SHA/$OLLAMA_FILE"; do
    if curl -fsSL --retry 3 --connect-timeout 15 -o "$PART" "$url" \
       && [ "$(stat -c %s "$PART")" = "$OLLAMA_BYTES" ] \
       && echo "$OLLAMA_SHA  $PART" | sha256sum -c - >/dev/null 2>&1; then
      break
    fi
    rm -f "$PART"
  done
  if [ -s "$PART" ] && $SUDO mkdir -p "$OLLAMA_DIR" && $SUDO tar --zstd -xf "$PART" -C "$OLLAMA_DIR"; then
    rm -f "$PART"
  else
    rm -f "$PART"
    fail ollama
  fi
fi
if [ -x "$OLLAMA_DIR/bin/ollama" ] && [ ! -f /etc/supervisor/conf.d/lds-ollama.conf ]; then
  mkdir -p "$OLLAMA_MODELS_DIR"
  $SUDO tee /etc/supervisor/conf.d/lds-ollama.conf >/dev/null <<EOC
[program:lds-ollama]
command=$OLLAMA_DIR/bin/ollama serve
environment=OLLAMA_HOST="127.0.0.1:11434",OLLAMA_MODELS="$OLLAMA_MODELS_DIR",HOME="/root"
autostart=true
autorestart=true
startsecs=5
stopasgroup=true
killasgroup=true
stdout_logfile=/var/log/portal/lds-ollama.log
stdout_logfile_maxbytes=10MB
stdout_logfile_backups=1
redirect_stderr=true
EOC
  $SUDO supervisorctl reread >/dev/null 2>&1 && $SUDO supervisorctl update >/dev/null 2>&1
fi
OLLAMA_UP=false
for _ in $(seq 1 24); do
  if curl -fsS --max-time 3 http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
    OLLAMA_UP=true
    break
  fi
  sleep 5
done
T_OLLAMA=$(elapsed)
say "Ollama answering: $OLLAMA_UP after ${T_OLLAMA}s"

DIAG_FILE=""
if [ "${LDS_PROVISION_DIAG:-0}" = "1" ]; then
  # Trial only. The instance record is read with the instance's own scoped key
  # to learn whether that key can see the price; only a few public numbers are
  # kept and the response is deleted at once (it carries access tokens).
  DIAG_FILE=$(mktemp)
  KEY_CODE=none
  if [ -n "${CONTAINER_API_KEY:-}" ] && [ -n "${CONTAINER_ID:-}" ]; then
    KEY_CODE=$(curl -s -o "$DIAG_FILE.inst" -w '%{http_code}' --max-time 20 \
      -H "Authorization: Bearer $CONTAINER_API_KEY" \
      "https://console.vast.ai/api/v0/instances/$CONTAINER_ID/") || KEY_CODE=error
  fi
  "$PYBIN" - "$DIAG_FILE" "$DIAG_FILE.inst" "$KEY_CODE" "$LDS_INTERNAL_PORT" <<'PY'
import json, os, subprocess, sys
out, inst_path, code, lds_port = sys.argv[1:5]
def run(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception as exc:
        return f'unavailable: {exc}'
price = {}
try:
    with open(inst_path, encoding='utf-8') as fh:
        rec = json.load(fh).get('instances') or {}
    if isinstance(rec, list):
        rec = rec[0] if rec else {}
    price = {k: rec.get(k) for k in ('dph_total', 'dph_base', 'storage_cost', 'storage_total_cost',
                                     'inet_down_cost', 'inet_up_cost', 'disk_space', 'gpu_name',
                                     'actual_status') if k in rec}
except Exception as exc:
    price = {'unreadable': type(exc).__name__}
finally:
    try:
        os.remove(inst_path)
    except OSError:
        pass
listeners = []
for line in run(['ss', '-ltnpH']).splitlines():
    parts = line.split()
    if len(parts) >= 4:
        listeners.append({'local': parts[3], 'process': (parts[5] if len(parts) > 5 else '')[:60]})
if not listeners:
    # No ss in the image: read the kernel's table of listening TCP sockets.
    import socket, struct
    for table, family in (('/proc/net/tcp', socket.AF_INET), ('/proc/net/tcp6', socket.AF_INET6)):
        try:
            rows = open(table, encoding='ascii').read().splitlines()[1:]
        except OSError:
            continue
        for row in rows:
            cols = row.split()
            if len(cols) < 4 or cols[3] != '0A':
                continue
            addr_hex, port_hex = cols[1].split(':')
            raw = bytes.fromhex(addr_hex)
            if family == socket.AF_INET:
                ip = socket.inet_ntop(family, raw[::-1])
            else:
                ip = socket.inet_ntop(family, b''.join(raw[i:i + 4][::-1] for i in range(0, 16, 4)))
            listeners.append({'local': f'{ip}:{int(port_hex, 16)}', 'process': ''})
diag = {
    'env': {'CONTAINER_ID': bool(os.environ.get('CONTAINER_ID')),
            'CONTAINER_API_KEY': bool(os.environ.get('CONTAINER_API_KEY')),
            'PORTAL_CONFIG_has_lds': (':' + lds_port) in os.environ.get('PORTAL_CONFIG', ''),
            'vastai_cli': bool(run(['bash', '-lc', 'command -v vastai']))},
    'container_key_instance_read': {'http': code, 'fields': price},
    'listeners': listeners,
    'gpu': run(['nvidia-smi', '--query-gpu=name,memory.total,driver_version', '--format=csv,noheader']),
    'disk': run(['df', '-h', '/workspace']).splitlines()[-1:],
}
with open(out, 'w', encoding='utf-8') as fh:
    json.dump(diag, fh)
PY
fi

HEAD=$(git -C "$LDS_DIR" rev-parse --short HEAD 2>/dev/null || echo none)
VENV_PY=$("$VPY" -c 'import platform; print(platform.python_version())' 2>/dev/null || echo none)
"$PYBIN" - "$REPORT" "$DIAG_FILE" <<PY
import json, sys
report, diag_file = sys.argv[1], sys.argv[2]
data = {'ok': "$UP" == "true" and not "$FAILED", 'failed': [s for s in "$FAILED".split(',') if s],
        'lds_answering': "$UP" == "true", 'lds_head': "$HEAD", 'lds_python': "$VENV_PY",
        'ollama_answering': "$OLLAMA_UP" == "true",
        'seconds': {'apt': $T_APT, 'clone': $T_CLONE, 'venv': $T_VENV, 'answering': $T_UP, 'ollama': $T_OLLAMA}}
if diag_file:
    try:
        with open(diag_file, encoding='utf-8') as fh:
            data['diag'] = json.load(fh)
    except (OSError, ValueError) as exc:
        data['diag'] = {'unreadable': type(exc).__name__}
with open(report, 'w', encoding='utf-8') as fh:
    json.dump(data, fh, indent=1)
PY
[ -n "$DIAG_FILE" ] && rm -f "$DIAG_FILE"
if [ "${LDS_PROVISION_DIAG:-0}" = "1" ]; then
  # Trial only: ComfyUI's /view serves its input folder, the one door the
  # trial harness has into the machine.
  mkdir -p "$COMFY_DIR/input/lds_cloud" && cp -f "$REPORT" "$COMFY_DIR/input/lds_cloud/provision.json"
fi
say "done in $(elapsed)s, failed steps: ${FAILED:-none}"
