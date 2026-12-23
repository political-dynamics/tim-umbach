#!/usr/bin/env bash
# Post-install checks. No model, account or project required.
set -euo pipefail
umask 077
unset CONTAINER_HOST CONTAINER_CONNECTION
fail() { echo "FAIL: $*" >&2; exit 1; }
trap 'echo "FAIL: post-install check stopped at line $LINENO" >&2' ERR
app="$HOME/.local/bin/ai-workbench"
image=localhost/ai-workbench:installed
echo '1/4 Checking rootless Podman and installed image'
(( EUID != 0 )) || fail 'Run as your normal user.'
[[ -x $app ]] || fail "Missing launcher at $app"
command -v podman >/dev/null || fail 'Podman is missing.'
rootless=$(podman info --format '{{.Host.Security.Rootless}}')
[[ $rootless == true ]] || fail 'Podman must be rootless.'
podman image exists "$image" || fail 'Workbench image unavailable. Check that the build finished.'
echo '2/4 Running installed checks including OpenCode, Python and Chromium'
"$app" check
work=$(mktemp -d /tmp/aiw-test.XXXXXXXX)
trap 'rm -rf -- "$work"' EXIT
echo workbench-test > "$work/input"
mount="type=bind,src=$work,dst=/workspace,bind-nonrecursive"
if command -v getenforce >/dev/null && [[ $(getenforce) == Enforcing ]]; then
    mount+=",relabel=private"
fi
run_test() {
    podman run --rm --pull=never --network none --user 0:0 --cap-drop=ALL \
        --security-opt=no-new-privileges --http-proxy=false --env-host=false \
        --read-only --tmpfs /root:rw --mount "$mount$1" --entrypoint /bin/sh \
        -w /workspace "$image" -ec "$2"
}
echo '3/4 Testing read-only workspace and checking network interfaces'
run_test ',ro=true' '
    test "$(cat input)" = workbench-test
    if touch forbidden 2>/dev/null; then echo "Unexpected write access"; exit 1; fi
    python -c "import socket; assert {name for _,name in socket.if_nameindex()} == {\"lo\"}"
'
[[ ! -e $work/forbidden ]] || fail 'Read-only mount accepted a write.'
echo '4/4 Creating MIDI and PDF files in a disposable writable workspace'
run_test '' '
    python -c "from music21 import note, stream; stream.Stream([note.Note(\"C4\")]).write(\"midi\", fp=\"test.mid\")"
    if grep -q "function umbach" /opt/workbench/fish.conf; then
        AI_MODE=private TERM=xterm fish -ic "umbach --midi"
        python -c "import mido; assert sum(m.type == \"note_on\" for m in mido.MidiFile(\"umbach.mid\")) == 8"
    fi
    echo "Workbench test" | pandoc -f markdown --pdf-engine=xelatex -o test.pdf
'
[[ $(head -c4 "$work/test.mid") == MThd ]] || fail 'Invalid MIDI output.'
[[ $(head -c5 "$work/test.pdf") == %PDF- ]] || fail 'Invalid PDF output.'
echo 'PASS: all post-install checks passed. Model inference and interactive sessions were not tested.'
