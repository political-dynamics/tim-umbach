#!/usr/bin/env bash
set -euo pipefail
unset CONTAINER_HOST CONTAINER_CONNECTION
preview=false
purge=false
for arg in "$@"; do
    case "$arg" in
        --dry-run) preview=true ;;
        --purge) purge=true ;;
        *) echo "Usage: bash $0 [--dry-run] [--purge]" >&2; exit 2 ;;
    esac
done
[[ $EUID != 0 && $HOME == /* && $HOME != / ]] || { echo 'Run as your normal user.' >&2; exit 1; }
base="$HOME/.local/share/ai-workbench"
image=localhost/ai-workbench:installed
for dir in "$base" "$base/build" "$base/__pycache__"; do
    [[ ! -L $dir ]] || { echo "Refusing symlink: $dir" >&2; exit 1; }
done
shopt -s nullglob
files=()
for path in "$HOME/.local/bin/ai-workbench" "$base/relay.py" "$base/resources.py" "$base/build/"{Containerfile,entrypoint.sh,fish.conf,tmux.conf} "$base"/__pycache__/relay.*.pyc; do
    if [[ -f $path || -L $path ]]; then files+=("$path"); fi
done
volumes=()
remove_image=false
if command -v podman >/dev/null; then
    rootless=$(podman info --format '{{.Host.Security.Rootless}}')
    [[ $rootless == true ]] || { echo 'Rootless Podman required.' >&2; exit 1; }
    if podman image exists "$image"; then remove_image=true
    else
        status=$?
        [[ $status == 1 ]] || exit "$status"
    fi
    if $purge; then
        names=$(podman volume ls --format '{{.Name}}')
        while read -r name; do
            if [[ $name == ai-workbench-ollama-models || $name =~ ^ai-workbench-(cloud|private|codex|claude|agy)-[0-9a-f]{24}$ ]]; then
                volumes+=("$name")
            fi
        done <<< "$names"
    fi
else
    echo 'Podman unavailable. Images and volumes cannot be removed.' >&2
    if $purge; then exit 1; fi
fi
echo 'Project folders and Podman will be kept.'
if ! $purge; then echo 'Histories, subscription client logins and models will be kept.'; fi
if $remove_image; then echo "Remove image: $image"; fi
for file in "${files[@]}"; do echo "Remove file: $file"; done
for volume in "${volumes[@]}"; do echo "Permanently delete volume: $volume"; done
if $preview; then echo 'Preview only. Nothing removed.'; exit 0; fi
if ! $remove_image && (( ${#files[@]} + ${#volumes[@]} == 0 )); then echo 'Nothing to remove.'; exit 0; fi
confirm=UNINSTALL
if $purge; then confirm=PURGE; fi
read -r -p "Close all Workbench sessions, then type $confirm to proceed: " answer
[[ $answer == "$confirm" ]] || { echo 'Cancelled.'; exit 1; }
if $remove_image; then podman image rm "$image"; fi
for volume in "${volumes[@]}"; do podman volume rm "$volume"; done
for file in "${files[@]}"; do rm -f -- "$file"; done
for dir in "$base/__pycache__" "$base/build" "$base"; do
    if [[ -d $dir ]]; then rmdir -- "$dir" 2>/dev/null || echo "Kept directory: $dir"; fi
done
echo 'AI Workbench uninstalled.'
