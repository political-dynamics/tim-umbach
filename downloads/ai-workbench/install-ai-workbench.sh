#!/bin/sh
# AI Workbench: inspect before running; execute as your normal Linux user.
set -eu
umask 077
unset CONTAINER_HOST CONTAINER_CONNECTION
[ "$(id -u)" -ne 0 ] || { echo 'Run as your normal user, never sudo.' >&2; exit 1; }
case ${1:-} in
  --update-launcher) ;;
  --update-ui)
    image=localhost/ai-workbench:installed
    podman image exists "$image" || { echo 'Install Workbench first.' >&2; exit 1; }
    ;;
  '') ;;
  *) echo "Usage: sh $0 [--update-ui|--update-launcher]" >&2; exit 2 ;;
esac
BASE="$HOME/.local/share/ai-workbench"
BIN="$HOME/.local/bin"
OC_VERSION=${OC_VERSION:-2.6.7}
case "$OC_VERSION" in *[!0-9.]*|'') echo 'Invalid OC_VERSION'; exit 1;; esac
if ! command -v podman >/dev/null || ! command -v python3 >/dev/null || ! command -v bash >/dev/null; then
  printf 'Install Podman and Python 3 using your system package manager? [y/N] '
  read -r answer
  case "$answer" in y|Y|yes) ;; *) exit 1;; esac
  if command -v apt-get >/dev/null; then sudo apt-get update; sudo apt-get install -y podman uidmap python3 bash
  elif command -v dnf >/dev/null; then sudo dnf install -y podman python3 bash
  elif command -v pacman >/dev/null; then sudo pacman -S --needed podman python bash
  elif command -v zypper >/dev/null; then sudo zypper install podman python3 bash
  else echo 'Install podman and python3 manually.'; exit 1; fi
fi
[ "$(podman info --format '{{.Host.Security.Rootless}}')" = true ] || { echo 'Rootless Podman is required.'; exit 1; }
mkdir -p "$BASE/build" "$BIN" "$HOME/AI-Workbench/cloud" "$HOME/AI-Workbench/private"
chmod 700 "$BASE" "$HOME/AI-Workbench" "$HOME/AI-Workbench/cloud" "$HOME/AI-Workbench/private"
if [ "${1:-}" != --update-launcher ]; then
cat > "$BASE/build/Containerfile" <<'EOF'
FROM docker.io/library/node:24-trixie-slim
ARG OC_VERSION=2.6.7
USER root
ENV DEBIAN_FRONTEND=noninteractive \
    PATH=/opt/venv/bin:$PATH \
    PLAYWRIGHT_BROWSERS_PATH=/opt/playwright \
    MPLBACKEND=Agg
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates bash fish tmux git curl socat ripgrep jq nano less coreutils findutils file \
    iproute2 procps ncurses-term python3 python3-venv python3-pip \
    pandoc poppler-utils tesseract-ocr tesseract-ocr-eng tesseract-ocr-deu ghostscript \
    fonts-dejavu fonts-liberation texlive-xetex \
    ffmpeg sox libsox-fmt-all libsndfile1 libimage-exiftool-perl \
    lilypond abcmidi fluidsynth fluid-soundfont-gm \
    && rm -rf /var/lib/apt/lists/*
RUN npm install -g "@opencode/cli@${OC_VERSION}" && opencode --version && npm cache clean --force
RUN python3 -m venv /opt/venv && pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir numpy scipy pandas polars pyarrow duckdb matplotlib \
       openpyxl python-docx pypdf pymupdf beautifulsoup4 lxml requests \
       music21 mido pretty_midi librosa soundfile mutagen playwright \
    && python -m playwright install --with-deps chromium \
    && pip freeze > /opt/python-packages.txt \
    && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /etc/opencode /opt/workbench /workspace /relay /root
COPY tmux.conf fish.conf entrypoint.sh /opt/workbench/
RUN chmod 755 /opt/workbench/entrypoint.sh \
    && mkdir -p /etc/fish/conf.d \
    && cp /opt/workbench/fish.conf /etc/fish/conf.d/workbench.fish
ENV HOME=/root SHELL=/usr/bin/fish
WORKDIR /workspace
ENTRYPOINT ["/opt/workbench/entrypoint.sh"]
EOF
cat > "$BASE/build/tmux.conf" <<'EOF'
set -g default-shell /usr/bin/fish
set -g default-terminal tmux-256color
set -as terminal-features ',xterm-256color:RGB'
set -g mouse on
set -g history-limit 20000
set -g base-index 1
setw -g pane-base-index 1
set -g renumber-windows on
set -g status-position top
set -g status-interval 5
set -g status-style 'bg=#1a1b26,fg=#c0caf5'
set -g status-left-length 38
set -g status-right '#[fg=#bb9af7] C-b ?  #[fg=#7dcfff]%H:%M '
setw -g window-status-format '#[fg=#7aa2f7] #I #[fg=#c0caf5]#W '
setw -g window-status-current-format '#[bg=#ff9ecb,fg=#1a1b26,bold] #I #W #[default]'
set -g pane-border-style 'fg=#787cbd'
set -g pane-active-border-style 'fg=#2ac3de,bold'
set -g pane-border-status top
set -g pane-border-format ' #{pane_index} #{pane_title} '
set -g message-style 'bg=#bb9af7,fg=#1a1b26'
set -g mode-style 'bg=#7dcfff,fg=#1a1b26'
set -g set-titles off
set -g allow-rename off
setw -g automatic-rename off
bind-key -r H resize-pane -L 5
bind-key -r J resize-pane -D 5
bind-key -r K resize-pane -U 5
bind-key -r L resize-pane -R 5
bind-key | split-window -h -c '#{pane_current_path}'
bind-key - split-window -v -c '#{pane_current_path}'
EOF
cat > "$BASE/build/fish.conf" <<'EOF'
if status is-interactive
    set -g fish_greeting
    function fish_prompt
        set_color 7dcfff
        printf '[%s] ' "$AI_MODE"
        set_color bb9af7
        printf '%s' (prompt_pwd)
        set_color normal
        printf ' > '
    end
    abbr -a ll 'ls -lah'
    abbr -a py python
    abbr -a score lilypond
    function neko
        set_color ff9ecb
        echo '     /\_/\     ♪'
        set_color ffc789
        echo '    ( o.o )  ♫'
        set_color 7dcfff
        echo '    / >o< \  /)'
        set_color bb9af7
        echo '   (_/   \\_)/'
        set_color 9ece6a
        echo '  Welcome back, Till'
        set_color normal
        echo
    end
    function umbach
        python3 -c '
import random, sys
if sys.argv[1:] not in ([], ["--midi"]):
    raise SystemExit("Usage: umbach [--midi]")
scale = ["D", "F", "G", "A", "C", "D"]
phrase = [0] + random.sample(range(1, 6), 4) + [2, 1, 0]
print("D minor   | " + " ".join(scale[i] for i in phrase[:4]) +
      " | " + " ".join(scale[i] for i in phrase[4:]) + " |")
if sys.argv[1:]:
    from mido import Message, MidiFile, MidiTrack
    song = MidiFile()
    track = MidiTrack()
    song.tracks.append(track)
    for i in phrase:
        pitch = [62, 65, 67, 69, 72, 74][i]
        track.append(Message("note_on", note=pitch, velocity=76))
        track.append(Message("note_off", note=pitch, time=song.ticks_per_beat))
    try:
        with open("umbach.mid", "xb") as output:
            song.save(file=output)
    except FileExistsError:
        raise SystemExit("umbach.mid already exists. Rename it before saving again.")
    except OSError as error:
        raise SystemExit(f"Cannot save umbach.mid. Use a writable project (--rw). {error}")
    print("Saved umbach.mid")
' $argv
    end
    set_color ff9ecb
    printf 'Welcome back, Till\n'
    set_color normal
    printf 'AI Workbench | %s mode | /workspace\n' "$AI_MODE"
end
EOF
cat > "$BASE/build/entrypoint.sh" <<'EOF'
#!/bin/sh
set -eu
if [ "${AI_MODE:-}" = cloud ]; then
  socat TCP-LISTEN:18765,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:/relay/api.sock &
  i=0
  until curl -fsS --max-time 2 http://127.0.0.1:18765/v1/models >/dev/null; do
    i=$((i+1)); [ "$i" -lt 15 ] || { echo 'Relay unavailable; refusing to start.'; exit 1; }; sleep 1
  done
fi
# Sanity check: the only non-loopback routes must be absent.
python3 - <<'PY'
import socket
for target in [('198.51.100.1',443), ('2001:db8::1',443)]:
    s=socket.socket(socket.AF_INET6 if ':' in target[0] else socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(target)
    except OSError:
        pass
    else:
        raise SystemExit('Unexpected external route; refusing to start.')
    finally:
        s.close()
PY
# Keep unrelated preferences and existing theme choices.
python3 - <<'PREFS'
import json
from pathlib import Path
path = Path.home() / ".config/opencode/cli.json"
try:
    path.parent.mkdir(parents=True, exist_ok=True)
    prefs = json.loads(path.read_text()) if path.exists() else {}
    before = json.dumps(prefs)
    prefs.setdefault("theme", {"name":"tokyonight", "mode":"dark"})
    prefs.setdefault("mini", {}).setdefault("splash", "hide")
    if json.dumps(prefs) != before:
        tmp = path.with_suffix(".aiw.tmp")
        tmp.write_text(json.dumps(prefs, indent=2))
        tmp.replace(path)
except (ValueError, AttributeError, OSError):
    print("Keeping existing OpenCode settings.")
PREFS
if [ "${AI_UI:-tmux}" = shell ]; then exec fish; fi
if [ "${AI_UI:-tmux}" = plain ]; then exec opencode; fi
# Use a unique socket in this container; do not inherit a host tmux session.
unset TMUX TMUX_PANE
mux() { tmux -L workbench -f /opt/workbench/tmux.conf "$@"; }
mux new-session -d -s "$AI_MODE" -n Agent -c /workspace
if [ "$AI_MODE" = cloud ]; then
  mux set-option -g status-left '#[bg=#ffb269,fg=#1a1b26,bold] CLOUD #[default] #[fg=#ffb269] API only  '
else
  mux set-option -g status-left '#[bg=#9ece6a,fg=#1a1b26,bold] PRIVATE #[default] #[fg=#9ece6a] OFFLINE  '
fi
mux select-pane -t "$AI_MODE:1.1" -T 'OpenCode'
# Start the agent from a shell so it can be restarted if it exits.
mux split-window -h -l 32% -t "$AI_MODE:1.1" -c /workspace
mux select-pane -t "$AI_MODE:1.2" -T 'Sandbox shell'
mux new-window -d -t "$AI_MODE" -n Music -c /workspace
mux select-pane -t "$AI_MODE:Music" -T 'Audio / scores'
mux new-window -d -t "$AI_MODE" -n Research -c /workspace
mux select-pane -t "$AI_MODE:Research" -T 'Python / documents'
mux select-window -t "$AI_MODE:1"
mux select-pane -t "$AI_MODE:1.1"
mux send-keys -t "$AI_MODE:1.1" 'clear; neko; opencode mini' Enter
exec tmux -L workbench attach-session -t "$AI_MODE"
EOF
if [ "${1:-}" = --update-ui ]; then
  # Only replace the terminal assets. Reuse the installed software layer.
  podman build --pull=never -t "$image" -f - "$BASE/build" <<'UI'
FROM localhost/ai-workbench:installed
COPY tmux.conf fish.conf entrypoint.sh /opt/workbench/
RUN chmod 755 /opt/workbench/entrypoint.sh \
    && cp /opt/workbench/fish.conf /etc/fish/conf.d/workbench.fish \
    && fish -n /opt/workbench/fish.conf && sh -n /opt/workbench/entrypoint.sh
UI
  echo 'Updated terminal layout. Restart Workbench to see it.'
  exit 0
fi
fi
# A small, intentionally narrow host-side relay. No general HTTP proxy.
cat > "$BASE/relay.py" <<'PY'
import http.client
import http.server
import json
import os
import re
import secrets
import socketserver
import ssl
import sys
from urllib.parse import urlsplit

MAX_BODY = 24 * 1024 * 1024

def endpoint(url):
    u = urlsplit(url)
    if (u.scheme != 'https' or not u.hostname or u.username or u.password
            or u.query or u.fragment or u.port not in (None, 443)
            or not re.fullmatch(r'(/[A-Za-z0-9._~-]+)*/?', u.path)
            or any(p in ('.','..') for p in u.path.split('/'))):
        raise ValueError('Use an HTTPS API base URL on port 443, without query or credentials.')
    return u.hostname, u.path.rstrip('/')

class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    def handle_error(self, request, client_address):
        # Do not log request content, paths or stack traces.
        pass

def provider_headers(server, session):
    headers = {'Authorization': 'Bearer ' + server.key,
               'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
               'Accept-Encoding': 'identity'}
    if server.host == 'opencode.ai' and server.prefix == '/inference/go/openai/v1':
        headers['User-Agent'] = 'AI-Workbench/1.0'
        headers['x-opencode-session'] = (session if re.fullmatch(r'[A-Za-z0-9_-]{1,128}', session or '')
                                         else server.session_id)
    return headers

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'
    def address_string(self): return 'local'
    def log_message(self, *args): pass
    def setup(self):
        super().setup()
        self.connection.settimeout(900)
    def reply(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path == '/v1/models':
            self.reply(200, {'object':'list','data':[{'id':self.server.model,'object':'model'}]})
        else: self.reply(403, {'error':'Path not allowed'})
    def do_POST(self):
        if self.path != '/v1/chat/completions':
            return self.reply(403, {'error':'Path not allowed'})
        try:
            if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) != 1:
                raise ValueError()
            length = int(self.headers['Content-Length'])
            if not 0 < length <= MAX_BODY: raise ValueError()
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict) or payload.get('model') != self.server.model:
                return self.reply(403, {'error':'Model not allowed'})
            # Text-only local function tools. No hosted tools, plugins or URL inputs.
            if any(not isinstance(t, dict) or t.get('type') != 'function' for t in payload.get('tools', [])):
                raise ValueError()
            for msg in payload.get('messages', []):
                content = msg.get('content')
                if isinstance(content, list) and any(not isinstance(p, dict) or p.get('type') != 'text' for p in content):
                    raise ValueError()
            # Provider extensions may activate server-side tools; accept standard fields only.
            allowed = {'model','messages','tools','tool_choice','parallel_tool_calls','stream','stream_options',
                       'max_tokens','max_completion_tokens','temperature','top_p','stop','seed','n',
                       'frequency_penalty','presence_penalty','response_format','reasoning_effort',
                       'reasoning','logprobs','top_logprobs','store','user','prompt_cache_key'}
            payload = {k:v for k,v in payload.items() if k in allowed}
            if payload.get('store') is True: payload['store'] = False
            body = json.dumps(payload, ensure_ascii=False).encode()
        except (ValueError, TypeError, AttributeError, KeyError, OSError):
            return self.reply(400, {'error':'Invalid or unsupported request'})
        conn = http.client.HTTPSConnection(self.server.host, 443, timeout=900, context=ssl.create_default_context())
        started = False
        try:
            conn.request('POST', self.server.prefix + '/chat/completions', body=body,
                         headers=provider_headers(self.server, self.headers.get('x-opencode-session')))
            response = conn.getresponse()
            # http.client never follows redirects. Do not forward Location or cookies.
            if 300 <= response.status < 400:
                return self.reply(502, {'error':'Upstream redirect refused'})
            self.send_response(response.status)
            self.send_header('Content-Type', response.getheader('Content-Type','application/json'))
            self.send_header('Connection','close')
            self.end_headers(); started = True
            while True:
                data = response.read1(65536)
                if not data: break
                self.wfile.write(data); self.wfile.flush()
        except (OSError, http.client.HTTPException, ValueError):
            if not started:
                try: self.reply(502, {'error':'Upstream connection failed'})
                except OSError: pass
        finally: conn.close()

if __name__ == '__main__':
    path, url, model = sys.argv[1:]
    host, prefix = endpoint(url)
    key = os.environ.pop('AI_RELAY_KEY')
    if not key or '\n' in key or '\r' in key: raise SystemExit('Invalid key')
    os.umask(0o077)
    with Server(path, Handler) as server:
        server.host, server.prefix, server.model, server.key = host, prefix, model, key
        server.session_id = secrets.token_hex(16)
        server.serve_forever()
PY
cat > "$BASE/resources.py" <<'RESOURCES'
"""Read-only hardware inventory. No network calls or project access."""
import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys

GIB = 1024**3

def read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""

def run(*cmd):
    try:
        return subprocess.check_output(cmd, text=True, timeout=6, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""

def gpu_report():
    free = []
    smi = shutil.which("nvidia-smi") or "/usr/lib/wsl/lib/nvidia-smi"
    info = run(smi, "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits")
    for row in csv.reader(info.splitlines(), skipinitialspace=True):
        if len(row) != 3:
            continue
        name, total, unused = row
        try:
            print(f"GPU: {name} · VRAM {float(total)/1024:.1f} GiB total, {float(unused)/1024:.1f} GiB free")
            free.append(float(unused)/1024)
        except ValueError:
            print(f"GPU: {name} · VRAM unavailable")
    if free:
        return max(free)
    found = False
    for device in Path("/sys/class/drm").glob("card[0-9]*/device"):
        total = read(device/"mem_info_vram_total")
        used = read(device/"mem_info_vram_used")
        if total.isdigit():
            name = read(device/"product_name") or device.parent.name
            detail = f", {(int(total)-int(used))/GIB:.1f} GiB free" if used.isdigit() else ""
            print(f"GPU: {name} · VRAM {int(total)/GIB:.1f} GiB total{detail}")
            found = True
    if not found:
        names = [line for line in run("lspci").splitlines()
                 if any(k in line for k in ("VGA compatible", "3D controller", "Display controller"))]
        if not names and "microsoft" in read("/proc/version").lower():
            names = run("powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                        "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name").splitlines()
        for name in names:
            print(f"GPU: {name} · dedicated VRAM unavailable")
        if not names:
            print("GPU and VRAM unavailable to this Linux session.")
    return 0

# Largest first. Estimates for RAM (GiB), CPU threads, free disk and free VRAM
# at 16K context. Reserve space for the runtime and a working project.
FAMILIES = {
    "qwen3": ("Qwen 3", [
        ("14b", 20, 8, 13, 14), ("8b", 12, 4, 9, 9),
        ("4b", 7, 2, 6, 6), ("1.7b", 4, 1, 4, 4)]),
    "llama3.2": ("Llama 3.2", [
        ("3b", 6, 2, 5, 5), ("1b", 4, 1, 4, 4)]),
    "ministral-3": ("Ministral 3", [
        ("14b", 20, 8, 13, 14), ("8b", 13, 4, 10, 10), ("3b", 8, 2, 6, 6)]),
    "gemma4": ("Gemma 4", [
        ("31b", 36, 12, 25, 28), ("26b", 32, 8, 24, 26),
        ("12b", 18, 6, 12, 13), ("e4b", 16, 4, 13, 12), ("e2b", 12, 3, 11, 10)]),
    "gpt-oss": ("GPT-OSS", [
        ("120b", 96, 24, 78, 80), ("20b", 24, 8, 19, 20)]),
}

def fits(family, ram, cpu, disk, vram, installed):
    for size, minimum, cores, space, video in FAMILIES[family][1]:
        tag = f"{family}:{size}"
        if ram >= minimum and (vram >= video if vram else cpu >= cores):
            if disk >= (1 if tag in installed else space):
                yield tag

def report():
    mem = {l.split(":")[0]: int(l.split()[1])/1048576 for l in
           read("/proc/meminfo").splitlines() if l.startswith(("MemTotal:", "MemAvailable:"))}
    total, ram = mem["MemTotal"], mem["MemAvailable"]
    cpu = len(os.sched_getaffinity(0))
    root = Path("/sys/fs/cgroup")
    group = next((l[3:] for l in read("/proc/self/cgroup").splitlines() if l.startswith("0::")), "/")
    node = root / group.lstrip("/")
    while node == root or root in node.parents:
        limit, used = read(node/"memory.max"), read(node/"memory.current")
        if limit.isdigit() and used.isdigit():
            ram = min(ram, max(0, int(limit)-int(used))/GIB)
        quota = read(node/"cpu.max").split()
        if len(quota) == 2 and quota[0].isdigit():
            cpu = min(cpu, int(quota[0])/int(quota[1]))
        node = node.parent
    print(f"Linux RAM: {total:.1f} GiB total, {ram:.1f} GiB available · CPU capacity: {cpu:g} threads")
    store = run("podman", "volume", "inspect", "--format", "{{.Mountpoint}}", "ai-workbench-ollama-models")
    if not os.path.isabs(store):
        store = run("podman", "info", "--format", "{{.Store.VolumePath}}")
    if not os.path.isabs(store):
        store = run("podman", "info", "--format", "{{.Store.GraphRoot}}")
    try:
        disk = shutil.disk_usage(store).free/GIB
        print(f"Podman storage: {disk:.1f} GiB free")
    except OSError:
        disk = 0
        print("Podman storage unavailable. Check disk space before downloading.")
    gpu = gpu_report()
    print("Estimates assume a 16K context. GPU access still needs a container check.")
    return ram, cpu, disk, gpu

def options(family, hardware, installed):
    ram, cpu, disk, gpu = hardware
    for device, video in (("CPU", 0), ("NVIDIA", gpu)):
        if device == "NVIDIA" and not video:
            continue
        for index, tag in enumerate(fits(family, ram, cpu, disk, video, installed)):
            label = "recommended" if index == 0 else "smaller"
            if tag in installed:
                label += ", installed"
            yield device, tag, label

if __name__ == "__main__":
    if sys.argv[1:] == ["--families"]:
        for key, (title, sizes) in FAMILIES.items():
            print(key, title, "·", " / ".join(row[0].upper() for row in reversed(sizes)))
    elif len(sys.argv) > 1:
        from contextlib import redirect_stdout
        with redirect_stdout(sys.stderr):
            hardware = report()
        for row in options(sys.argv[1], hardware, sys.argv[2:]):
            print(*row)
    else:
        hardware = report()
        for key, (title, _) in FAMILIES.items():
            best = [f"{device} {tag}" for device, tag, label in options(key, hardware, [])
                    if label == "recommended"]
            print(title, "·", ", ".join(best) or "No comfortable fit detected")

RESOURCES
cat > "$BIN/ai-workbench" <<'BASH'
#!/usr/bin/env bash
set -euo pipefail
umask 077
unset CONTAINER_HOST CONTAINER_CONNECTION
base="$HOME/.local/share/ai-workbench"
image=localhost/ai-workbench:installed
ollama_image=docker.io/ollama/ollama:latest
models=ai-workbench-ollama-models
fail(){ printf 'Error: %s\n' "$*" >&2; exit 1; }
usage(){ cat <<'EOF'
AI Workbench (rootless Podman)
  ai-workbench                         # guided startup
  ai-workbench cloud [DIRECTORY] [--rw] [--plain|--shell]
  ai-workbench private [DIRECTORY] [--rw] [--plain|--shell]
  ai-workbench pull-model [MODEL]       # online model download, no project mounted
  ai-workbench resources               # RAM, CPU, GPU, VRAM and disk estimate
  ai-workbench status                  # inspect active model processor usage
  ai-workbench gpu-check               # test NVIDIA CDI in the local Ollama image
  ai-workbench check                   # image versions and network isolation probe
  ai-workbench help
Default: read-only project; tmux UI. --rw permits project edits.
Cloud mode prompts for API URL, model, and API key each launch.
Environment: AI_LOCAL_MODEL=qwen3:8b, AI_CONTEXT=16384 (local) / 65536 (cloud),
             AI_OUTPUT=4096, AI_SELINUX_RELABEL=1 (only dedicated project folders).
EOF
}
mode=${1:-menu}; [[ $# -eq 0 ]] || shift
case "$mode" in resources) python3 "$base/resources.py"; exit;; help|-h|--help) usage; exit 0;; esac
[[ $(id -u) != 0 && $(podman info --format '{{.Host.Security.Rootless}}') == true ]] || fail 'Rootless Podman required.'
podman image exists "$image" || fail 'Run install-ai-workbench.sh first.'
# Refuse automatically configured secret mounts rather than silently exposing them.
for cfg in "${XDG_CONFIG_HOME:-$HOME/.config}/containers/mounts.conf" /etc/containers/mounts.conf /usr/share/containers/mounts.conf; do
  if [[ -f $cfg ]]; then
    if grep -Eq '^[[:space:]]*[^#[:space:]]' "$cfg"; then
      fail "Automatic host mounts configured in $cfg. Review it and use an empty user mounts.conf if appropriate."
    fi
    break
  fi
done
# No explicit mounts from host credentials, sockets, environment or device nodes.
common=(--user 0:0 --cap-drop=ALL --security-opt=no-new-privileges --http-proxy=false --env-host=false --pull=never)
if [[ $mode == status ]]; then
  running=$(podman ps --filter label=ai-workbench.local=true --format '{{.ID}}')
  if [[ -z $running ]]; then echo 'No active local Workbench session.'; exit 0; fi
  while read -r id; do podman exec "$id" ollama ps; done <<< "$running"
  exit 0
fi
if [[ $mode == check ]]; then
  podman run --rm "${common[@]}" --network none --shm-size=512m --entrypoint /bin/sh "$image" -ec 'opencode --version; fish --version; tmux -V; python3 --version; pandoc --version | head -1; lilypond --version | head -1; ffmpeg -version | head -1; ip route 2>/dev/null || true; if curl --max-time 3 -fsS https://example.com >/dev/null 2>&1; then echo "FAIL: Internet reachable"; exit 1; fi; echo "External HTTPS probe failed as expected"; python -c "import pandas, music21, librosa, soundfile, duckdb; from playwright.sync_api import sync_playwright; p=sync_playwright().start(); b=p.chromium.launch(); page=b.new_page(); page.set_content(\"<title>Offline test</title>\"); assert page.title()==\"Offline test\"; b.close(); p.stop(); print(\"Python and local Chromium smoke tests passed\")"'
  exit
fi
session=$(mktemp -d "${TMPDIR:-/tmp}/aiw.XXXXXXXX")
name="aiw-$(basename "$session" | tr . -)"
agent="$name-agent"; llm="$name-llm"; relaypid=''
cleanup(){
  podman rm -f "$agent" "$llm" >/dev/null 2>&1 || true
  if [[ -n $relaypid ]]; then kill "$relaypid" 2>/dev/null || true; wait "$relaypid" 2>/dev/null || true; fi
  rm -rf -- "$session"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
wait_llm(){
  for ((i=0;i<60;i++)); do
    if podman exec "$llm" ollama list >/dev/null 2>&1; then return; fi
    sleep 1
  done
  fail 'Ollama failed to start.'
}
validate_model(){ [[ $1 =~ ^[a-zA-Z0-9][a-zA-Z0-9._:/-]*$ && $1 != *:cloud && $1 != *-cloud ]] || fail 'Use a valid local/API model identifier.'; }
if [[ $mode == pull-model ]]; then
  model=${1:-qwen3:8b}; validate_model "$model"; [[ $# -le 1 ]] || fail 'Too many arguments.'
  echo 'Online setup only: the Ollama registry will receive a model download request.'
  podman pull "$ollama_image"
  podman volume create --ignore "$models" >/dev/null
  podman run -d --name "$llm" "${common[@]}" -e OLLAMA_NO_CLOUD=1 -v "$models:/root/.ollama" "$ollama_image" serve >/dev/null
  wait_llm
  podman exec -it "$llm" ollama pull "$model"
  echo "Local model available: $model"
  exit
fi
gpu_args=()
gpu_check(){
  local devices
  devices=$(podman run --rm "${common[@]}" --network none --device nvidia.com/gpu=all \
    --entrypoint nvidia-smi "$ollama_image" -L) || return 1
  [[ $devices == *"GPU "* ]] || return 1
  printf '%s\n' "$devices"
}
gpu_help(){
  echo 'GPU unavailable. Check nvidia-smi and nvidia-ctk cdi list in Linux, and install the Ollama image via pull-model.' >&2
}
if [[ $mode == gpu-check ]]; then
  gpu_check || { gpu_help; exit 1; }
  echo 'NVIDIA device visible inside the Ollama image. Check ollama ps during inference for actual usage.'
  exit 0
fi
start_local(){
  podman run -d --name "$llm" "${common[@]}" "${gpu_args[@]}" --label ai-workbench.local=true --network none -e OLLAMA_NO_CLOUD=1 \
    -e OLLAMA_HOST=127.0.0.1:11434 -e "OLLAMA_CONTEXT_LENGTH=${AI_CONTEXT:-16384}" \
    -v "$models:/root/.ollama" "$ollama_image" serve >/dev/null
  wait_llm
  local_running=true
}
pink='' cyan='' reset=''
if [[ -t 1 && -z ${NO_COLOR:-} && ${TERM:-} != dumb ]]; then
  pink=$'\e[1;38;5;218m'; cyan=$'\e[38;5;117m'; reset=$'\e[0m'
fi
choose(){
  local default_choice=1
  if [[ $1 == --default ]]; then default_choice=$2; shift 2; fi
  local heading=$1 item number
  shift
  printf '\n%s%s%s\n' "$pink" "$heading" "$reset"
  number=0
  for item in "$@"; do
    ((++number))
    printf '  %s%d%s  %s\n' "$cyan" "$number" "$reset" "$item"
  done
  while true; do
    printf 'Choose [%s] or q to quit: ' "$default_choice"
    read -r choice || exit 0
    choice=${choice:-$default_choice}
    case "$choice" in q|Q) exit 0;; esac
    if [[ $choice =~ ^[1-9][0-9]{0,3}$ ]] && (( choice <= number )); then return; fi
    echo "Enter a number from 1 to $number."
  done
}
local_menu(){
  local listing name rest report
  local -a available=() options=()
  if podman image exists "$ollama_image" && podman volume exists "$models"; then
    start_local
    listing=$(podman exec "$llm" ollama list)
    while read -r name rest; do
      [[ -n $name && $name != NAME ]] || continue
      available+=("$name")
    done <<< "$listing"
  fi
  local family title catalog device tag label
  local -a families=() labels=() devices=() tags=()
  catalog=$(python3 "$base/resources.py" --families)
  while read -r family title; do
    families+=("$family")
    labels+=("$title")
  done <<< "$catalog"
  for name in "${available[@]}"; do labels+=("Installed · $name"); done
  while true; do
    choose 'Local AI · choose a family to check hardware' "${labels[@]}" 'Enter an Ollama model ID'
    if (( choice <= ${#families[@]} )); then
      family=${families[choice-1]}
      report=$(python3 "$base/resources.py" "$family" "${available[@]}")
      if [[ -z $report ]]; then
        echo "No comfortable fit for $family. Check free space or choose a smaller family."
        continue
      fi
      options=(); devices=(); tags=()
      while read -r device tag label; do
        options+=("$device · $tag · $label")
        devices+=("$device")
        tags+=("$tag")
      done <<< "$report"
      choose 'Estimated fits' "${options[@]}" 'Back to families'
      if (( choice > ${#options[@]} )); then continue; fi
      AI_LOCAL_MODEL=${tags[choice-1]}
      AI_GPU=${devices[choice-1],,}
      break
    elif (( choice <= ${#labels[@]} )); then
      AI_LOCAL_MODEL=${available[choice-${#families[@]}-1]}
    else
      read -r -p 'Ollama model ID: ' AI_LOCAL_MODEL
    fi
    choose 'Run on' 'CPU' 'NVIDIA GPU · test device access before starting'
    AI_GPU=cpu
    if (( choice == 2 )); then AI_GPU=nvidia; fi
    break
  done
  validate_model "$AI_LOCAL_MODEL"
  for name in "${available[@]}"; do
    if [[ $AI_LOCAL_MODEL == "$name" ]]; then return; fi
  done
  printf 'Download %s online without sharing a project? [y/N] ' "$AI_LOCAL_MODEL"
  read -r answer
  [[ $answer == [yY] ]] || exit 0
  if $local_running; then podman rm -f "$llm" >/dev/null; local_running=false; fi
  bash "$0" pull-model "$AI_LOCAL_MODEL"
}
local_running=false
guided=false
client=''
workspace=''; access=ro; ui=tmux
if [[ $mode == menu ]]; then
  (( $# == 0 )) || fail 'Run ai-workbench without arguments for the menu.'
  guided=true
  printf '%s\n' "$cyan"'   /\_/\    ♪   AI WORKBENCH' '  ( o.o )  ♫    Welcome back, Till'"$reset"
  choose 'Choose your AI' 'Local AI · offline' 'OpenCode Go' 'OpenRouter' 'Custom provider' 'Use a subscription · direct internet access'
  mode=cloud
  case $choice in
    1) mode=private; local_menu ;;
    2)
      url=https://opencode.ai/inference/go/openai/v1
      echo 'Go subscription required. Models share your allowance. No free tier through this relay.'
      choose --default 3 'OpenCode Go' \
        'Economy         · Claude Haiku 5.5' \
        'Balanced        · DeepSeek V4 Pro' \
        'Research        · Kimi K3.1 Pro (recommended)' \
        'Advanced coding · GLM-5.4' \
        'Enter a Go model ID'
      case $choice in
        1) model=claude-haiku-5-5 ;;
        2) model=deepseek-v4-pro ;;
        3) model=kimi-k3.1-pro ;;
        4) model=glm-5.4 ;;
        5) read -r -p 'Go model ID: ' model ;;
      esac ;;
    3)
      url=https://openrouter.ai/api/v1
      echo 'Estimated USD per million input / output tokens. Rates vary. All options require a key.'
      choose 'OpenRouter' \
        'Free     · Free Models Router · variable models, rate limited' \
        'Economy  · GPT-4.1 Mini       · $0.40 / $1.60' \
        'Balanced · GPT-4.1            · $2 / $8' \
        'Premium  · GPT-6.3 Astra      · from $8 / $40' \
        'Balanced · Claude Sonnet 5    · $2 / $10' \
        'Enter an OpenRouter model ID'
      case $choice in
        1) model=openrouter/free ;;
        2) model=openai/gpt-4.1-mini ;;
        3) model=openai/gpt-4.1 ;;
        4) model=openai/gpt-6.3-astra ;;
        5) model=anthropic/claude-sonnet-5 ;;
        6) read -r -p 'OpenRouter model ID: ' model ;;
      esac ;;
    4)
      read -r -p 'OpenAI-compatible HTTPS base URL: ' url
      read -r -p 'Model ID: ' model ;;
    5)
      choose 'Official client · opens instead of OpenCode' \
        'ChatGPT · Codex CLI' 'Claude · Claude Code' 'Google AI · Antigravity CLI (Gemini)'
      case $choice in
        1) client=codex ;;
        2) client=claude ;;
        3) client=agy ;;
      esac ;;
  esac
  if [[ $mode == cloud && -z $client ]]; then
    validate_model "$model"
    printf 'Provider: %s  Model: %s\n' "$url" "$model"
  fi
  root="$HOME/AI-Workbench/$mode"
  folders=(Music Research Documents)
  choose "Workspace in $root" "${folders[@]}" 'Existing folder elsewhere' 'Entire default workspace (includes all three folders)'
  case $choice in
    1|2|3)
      workspace="$root/${folders[choice-1]}"
      [[ ! -L $workspace ]] || fail 'Choose the actual folder instead of a symlink.'
      mkdir -p -- "$workspace" ;;
    4)
      read -r -e -p 'Folder (Tab completes paths, e.g. ~/Music): ' workspace
      [[ -n $workspace ]] || fail 'Folder required.'
      if [[ $workspace == '~/'* ]]; then workspace="$HOME/${workspace:2}"; fi
      if [[ $workspace =~ ^[A-Za-z]:[\\/] ]]; then
        command -v wslpath >/dev/null || fail 'Use a Linux path.'
        workspace=$(wslpath -u "$workspace")
      fi ;;
    5) workspace="$root" ;;
  esac
  choose "Access to $workspace" 'Read only' 'Read and write · can change or delete files'
  if [[ $choice == 2 ]]; then access=rw; fi
fi
[[ $mode == cloud || $mode == private ]] || { usage; exit 2; }
while (($#)); do
  case "$1" in --rw) access=rw;; --plain) ui=plain;; --shell) ui=shell;; --*) fail "Unknown option $1";; *) [[ -z $workspace ]] || fail 'Only one project directory is supported.'; workspace=$1;; esac
  shift
done
workspace=$(realpath -e -- "${workspace:-$HOME/AI-Workbench/$mode}") || fail 'Project directory must exist.'
[[ -d $workspace && $workspace != / && $workspace != "$HOME" && $workspace != *:* && $workspace != *,* && $workspace != *$'\n'* ]] || fail 'Choose a specific directory (no colon, comma or newline in the path).'
# Prevent selection of system trees, hidden home directories, workbench state, and opposite-mode default workspace.
case "$workspace/" in /etc/*|/proc/*|/sys/*|/dev/*|/run/*|/var/*|/usr/*|/boot/*|/root/*|/home/|/mnt/|/media/|"$HOME"/.*|"$HOME/AI-Workbench/" ) fail 'Refusing a broad, system or hidden directory.';; esac
case "$base/" in "$workspace/"*) fail 'Do not share the workbench installation.';; esac
other=private; [[ $mode != private ]] || other=cloud
case "$workspace/" in "$HOME/AI-Workbench/$other/"*) fail 'Do not share the other mode’s default workspace.';; esac
# Filesystem sockets and special devices could bypass network/filesystem isolation.
# Reject them and nested mounts; do not follow symbolic links during this scan.
python3 - "$workspace" <<'PYSCAN'
import os, stat, sys
root=sys.argv[1]
def fail(exc): raise exc
for base, dirs, files in os.walk(root, followlinks=False, onerror=fail):
    for name in dirs + files:
        p=os.path.join(base,name)
        mode=os.lstat(p).st_mode
        if stat.S_ISLNK(mode): continue
        if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)) or os.path.ismount(p):
            raise SystemExit('Refusing special file or nested mount: '+p)
PYSCAN
printf '\nMode: %s\nProject: %s (%s)\n' "$mode" "$workspace" "$access"
if [[ -n $client ]]; then
  printf 'Official client: %s. First use downloads its installer or package.\n' "$client"
  echo 'This container has direct internet and network access. The relay and OpenCode policies do not apply.'
  echo 'Use only trusted projects. The client and its tools can read and transmit project files and saved credentials.'
  echo 'Sign-in data and history persist in a separate Podman volume for this client and folder. Plan limits may apply.'
  read -r -p 'Type ONLINE to proceed: ' answer
  [[ $answer == ONLINE ]] || fail 'Cancelled.'
elif [[ $mode == cloud ]]; then
  printf 'All selected project data, cloud history and tool output may be sent to the configured provider. Provider charges or usage limits may apply.\nType CLOUD to authorize this session: '
  read -r answer; [[ $answer == CLOUD ]] || fail 'Cancelled.'
fi
suffix=''; sessionlabel=''
if command -v getenforce >/dev/null && [[ $(getenforce) == Enforcing ]]; then
  sessionlabel=',Z'
  case "$workspace/" in "$HOME/AI-Workbench/$mode/"*) suffix=',Z';; *) [[ ${AI_SELINUX_RELABEL:-0} == 1 ]] || fail 'SELinux: use a dedicated AI-Workbench folder or explicitly allow relabel with AI_SELINUX_RELABEL=1.'; suffix=',Z';; esac
fi
# Separate persistent histories for each mode and canonical project path.
# Explicit non-recursive bind: do not inherit nested host mounts.
workmount="type=bind,src=$workspace,dst=/workspace,bind-nonrecursive"
if [[ $access == ro ]]; then workmount+=",ro=true"; fi
if [[ -n $suffix ]]; then workmount+=",relabel=private"; fi
projectid=$(printf '%s\0%s' "$mode" "$workspace" | sha256sum | cut -c1-24)
state="ai-workbench-$mode-$projectid"
if [[ -n $client ]]; then state="ai-workbench-$client-$projectid"; fi
podman volume create --ignore "$state" >/dev/null
# Official clients authenticate in a separate run without a project mount.
if [[ -n $client ]]; then
  online=("${common[@]}" --read-only --pids-limit=512 --shm-size=512m
          --tmpfs /tmp:rw,exec,nosuid,nodev,size=2g -e HOME=/root -e TERM=xterm-256color
          -e SHELL=/bin/bash -v "$state:/root:rw")
  setup=$(cat <<'SETUP'
set -eu
export PATH="$HOME/.local/bin:$PATH"
mkdir -p "$HOME/.local/bin"
case "$1" in
  codex)
    if [ ! -x "$HOME/.local/bin/codex" ]; then
      npm install --prefix "$HOME/.local" -g @openai/codex@latest
    fi
    codex login status >/dev/null 2>&1 || codex login --device-auth ;;
  claude)
    if [ ! -x "$HOME/.local/bin/claude" ]; then
      npm install --prefix "$HOME/.local" -g @anthropic-ai/claude-code@latest
    fi
    claude auth status >/dev/null 2>&1 || claude auth login ;;
  agy)
    if [ ! -x "$HOME/.local/bin/agy" ]; then
      curl -fsSL https://antigravity.google/cli/install.sh -o /tmp/install-agy.sh
      bash /tmp/install-agy.sh
    fi
    agy login --status >/dev/null 2>&1 || agy login --no-browser ;;
  *) exit 2 ;;
esac
SETUP
)
  echo 'Preparing the official client and checking login without your project mounted.'
  podman run --rm -it --name "$agent" "${online[@]}" --entrypoint /bin/bash \
    -w /tmp "$image" -c "$setup" setup "$client"
  podman run --rm -it --name "$agent" "${online[@]}" --mount "$workmount" \
    --entrypoint "/root/.local/bin/$client" -w /workspace "$image"
  exit 0
fi

context=${AI_CONTEXT:-16384}; output=${AI_OUTPUT:-4096}
net=(--network none); extra=()
if [[ $mode == cloud ]]; then
  context=${AI_CONTEXT:-65536}
  if ! $guided; then
    read -r -p 'OpenAI-compatible HTTPS base URL (e.g. https://openrouter.ai/api/v1): ' url
    read -r -p 'Exact model ID from that provider: ' model
  fi
  validate_model "$model"
  # Validate the endpoint before requesting a secret.
  PYTHONPATH="$base" python3 -c 'import sys; from relay import endpoint; endpoint(sys.argv[1])' "$url" || fail 'Invalid API base URL.'
  read -r -s -p 'API key (not stored, input hidden): ' key; printf '\n'; [[ -n $key ]] || fail 'No API key.'
  mkdir "$session/relay"
  AI_RELAY_KEY="$key" python3 "$base/relay.py" "$session/relay/api.sock" "$url" "$model" &
  relaypid=$!; unset key
  for ((i=0;i<30;i++)); do [[ ! -S $session/relay/api.sock ]] || break; kill -0 "$relaypid" 2>/dev/null || fail 'Relay failed.'; sleep .1; done
  [[ -S $session/relay/api.sock ]] || fail 'Relay did not start.'
  extra+=(-v "$session/relay:/relay:ro$sessionlabel")
  api=http://127.0.0.1:18765/v1
else
  model=${AI_LOCAL_MODEL:-qwen3:8b}; validate_model "$model"
  podman image exists "$ollama_image" || fail 'Run ai-workbench pull-model first.'
  podman volume exists "$models" || fail 'Run ai-workbench pull-model first.'
  case ${AI_GPU:-cpu} in
    cpu) ;;
    nvidia)
      if gpu_check; then
        gpu_args=(--device nvidia.com/gpu=all)
        if $local_running; then podman rm -f "$llm" >/dev/null; local_running=false; fi
        echo 'NVIDIA enabled for offline Ollama. Run ai-workbench status after the first prompt to inspect usage.'
      else
        gpu_help
        $guided || exit 1
        read -r -p 'Continue with this model on CPU instead? [y/N] ' answer
        [[ $answer == [yY] ]] || exit 0
      fi ;;
    *) fail 'AI_GPU must be cpu or nvidia.' ;;
  esac
  if ! $local_running; then start_local; fi
  podman exec "$llm" ollama show "$model" >/dev/null || fail "Model missing. Run ai-workbench pull-model $model first."
  net=(--network "container:$llm")
  api=http://127.0.0.1:11434/v1
fi
# Managed V2 config. No secrets; network is the independent security boundary.
mkdir "$session/config"
python3 - "$session/config/opencode.json" "$mode" "$api" "$model" "$context" "$output" <<'PY'
import json,sys
path,mode,api,model,context,output=sys.argv[1:]
context,output=int(context),int(output)
if not 1024 <= output < context <= 2000000: raise SystemExit('Invalid token limits')
def rule(action,effect,resource='*'): return dict(action=action,resource=resource,effect=effect)
settings={'baseURL':api,'encoding':'none','apiKey':'local-placeholder'}
config={'$schema':'https://opencode.ai/config.json','model':'workbench/selected',
 'shell':'/bin/bash','update':'disable', 'share':'disabled',
 'providers':{'workbench':{'name':mode.title(),'package':'@opencode/ai/providers/openai-compatible',
 'settings':settings,'models':{'selected':{'name':model,'modelID':model,
 'capabilities':{'tools':True,'input':['text'],'output':['text']},'limit':{'context':context,'output':output}}}}},
 'permissions':[rule('shell','ask'),rule('edit','ask'),rule('external_directory','ask'),rule('read','ask','*.env*')],
 'policies':[rule('provider.use','deny'),rule('provider.use','allow','workbench'),rule('mcp.use','deny'),
 rule('plugin.use','deny'),rule('websearch.use','deny'),rule('integration.connect','deny'),
 rule('experimental.server.pair','deny'),
 rule('tool.use','deny','webfetch:*'),rule('tool.use','deny','websearch:*')]}
with open(path,'w') as f: json.dump(config,f,indent=2)
PY
podman run --rm -it --name "$agent" "${common[@]}" "${net[@]}" --pids-limit=512 \
  --read-only --shm-size=512m --tmpfs /tmp:rw,exec,nosuid,nodev,size=2g \
  -e "AI_MODE=$mode" -e "AI_UI=$ui" -e HOME=/root -e TERM=xterm-256color \
  -v "$state:/root:rw" --mount "$workmount" \
  -v "$session/config:/etc/opencode:ro$sessionlabel" "${extra[@]}" \
  -w /workspace "$image"
BASH
chmod 700 "$BIN/ai-workbench"
if [ "${1:-}" = --update-launcher ]; then
  echo 'Launcher updated. Run ~/.local/bin/ai-workbench to open the menu.'
  exit 0
fi
printf '\nBuilding OpenCode %s with fish, styled tmux, research and music tools.\n' "$OC_VERSION"
podman build --pull=always --build-arg "OC_VERSION=$OC_VERSION" -t localhost/ai-workbench:installed "$BASE/build"
"$BIN/ai-workbench" check
printf '\nInstalled: %s\n' "$BIN/ai-workbench"
cat <<'EOF'
From Tim Tom, for Till Jonas

Run:
  ~/.local/bin/ai-workbench
  ~/.local/bin/ai-workbench cloud
  ~/.local/bin/ai-workbench pull-model qwen3:8b
  ~/.local/bin/ai-workbench private
  ~/.local/bin/ai-workbench help
No model is downloaded automatically. No provider account or key has been configured.
EOF
