# AI Workbench

A rootless Podman-based OpenCode workspace for research, programming, documents, audio and music notation. No account or payment required to install. Run as your normal Linux user, not root.

## Install

Inspect `install-ai-workbench.sh` first. Then:

```sh
sh install-ai-workbench.sh
```

The installer asks before using a system package manager to install missing host dependencies (Podman, Python and Bash), builds a Debian-based container, and runs its smoke checks. It installs the launcher at `~/.local/bin/ai-workbench`. Add that directory to PATH if needed (fish: `fish_add_path ~/.local/bin`; Bash/Zsh: `export PATH="$HOME/.local/bin:$PATH"`). The script can be rerun to rebuild; it overwrites the generated launcher and build files but retains named volumes. OpenCode is pinned to 2.6.7; other dependencies use the selected distribution or package-index versions at build time. Building and pulling models requires internet access and several GB of storage. The full image includes TeX, Chromium, and scientific/audio dependencies.

## Guided startup on Linux

Run `ai-workbench` or `~/.local/bin/ai-workbench`. To upgrade an existing installation without rebuilding its image, run `sh install-ai-workbench.sh --update-launcher` first.

1. Choose Local AI, [OpenCode Go](https://opencode.ai/docs/console/go/), [OpenRouter](https://openrouter.ai/openai/gpt-4.1-mini), or a custom provider. Pick a preset or enter a custom model ID. Review the endpoint, confirm with `CLOUD` and enter a provider key when prompted.
2. Under Local AI choose [Qwen 3](https://ollama.com/library/qwen3), [Llama 3.2](https://ollama.com/library/llama3.2), [Ministral 3](https://ollama.com/library/ministral-3), [Gemma 4](https://ollama.com/library/gemma4) or [GPT-OSS](https://ollama.com/library/gpt-oss). The launcher estimates which sizes fit available RAM, CPU capacity, storage and NVIDIA VRAM. It marks the largest estimated fit per device and lists smaller alternatives. The estimates assume a 16K context and cannot guarantee performance. Select Back to families to compare. Installed models and custom Ollama IDs can also be chosen directly without a size check. Downloads require confirmation.
3. Choose Music, Research, Documents or an existing folder. Local and cloud presets use separate folders under `~/AI-Workbench`. Read-only is the default. Write access allows deletion. A cloud provider may receive file contents even in read-only mode.

## Cloud presets

| Tier | OpenCode Go | OpenRouter |
| --- | --- | --- |
| Free | Unavailable via the relay | [Free Models Router](https://openrouter.ai/openrouter/free) |
| Economy | Claude Haiku 5.5 | [GPT-4.1 Mini](https://openrouter.ai/openai/gpt-4.1-mini) |
| Balanced | DeepSeek V4 Pro | [GPT-4.1](https://openrouter.ai/openai/gpt-4.1) or [Claude Sonnet 5](https://openrouter.ai/anthropic/claude-sonnet-5) |
| Research | Kimi K3.1 Pro | — |
| Advanced coding | GLM-5.4 | — |
| Premium | — | [GPT-6.3 Astra](https://openrouter.ai/openai/gpt-6.3-astra) |

Press Enter for Research (Kimi K3.1 Pro) on Go or Free on OpenRouter. Go models [share a subscription allowance](https://opencode.ai/console/go). [Go limits free chat to native clients](https://opencode.ai/docs/console/harnesses). OpenRouter Free still needs an API key and may change models between requests. The launcher never switches to a paid preset automatically. Prices shown are estimates. Set spending limits with the provider.

## Use an existing subscription

Choose **5 · Use a subscription** in the startup menu. This opens an official client directly in the terminal instead of the OpenCode layout. Check that your plan includes the client you choose.

| Account | Client | Sign-in |
| --- | --- | --- |
| ChatGPT | [Codex CLI](https://developers.openai.com/codex/auth/) | Open the displayed link and complete device authorization. |
| Claude | [Claude Code](https://code.claude.com/docs/en/cli-reference) | Follow the Claude account login link and choose your subscription. |
| Google AI | [Antigravity CLI](https://antigravity.google/docs/cli/reference/) | Open the sign-in link and paste the authorization code into the client. |

Select a trusted folder and review its permissions. Type `ONLINE` to allow **direct network access** for the session. On first use the launcher installs the selected client inside a Podman volume. Codex and Claude Code use their official npm packages. Antigravity uses Google's shell installer. The launcher checks login without the project mounted, then starts the client with the selected folder at `/workspace`.

The client, its tools and code run in the session can access the network, selected files and saved credentials. Read-only access protects files from edits but still permits disclosure. Workbench's relay and OpenCode permission rules do not apply. Avoid untrusted projects.

Each client and project pair has its own persistent volume for the client, credentials and history. Reopen the same folder to reuse it. Standard uninstall keeps these volumes. Revoke logins through the provider before giving up access to the machine. Purging removes local credentials and history but does not cancel subscriptions or revoke remote sessions.

## Optional NVIDIA acceleration

CPU mode works without GPU drivers. For NVIDIA on native Linux, install the distribution's driver and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) with [CDI support](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/cdi-support.html). Run these checks as the user who runs Workbench.

```bash
nvidia-smi
nvidia-ctk cdi list
ai-workbench resources
ai-workbench gpu-check
```

The last check needs the Ollama image from a model download. Select NVIDIA in the local menu or run `AI_GPU=nvidia ai-workbench private`. Only the offline Ollama service and its device probe receive GPU access. If the probe fails, the menu offers CPU mode. After sending a prompt, run `ai-workbench status` in another terminal. Look for GPU use in the PROCESSOR column. A successful device check alone cannot confirm inference speed or GPU use. AMD and Intel acceleration are currently unsupported.

## Direct commands

```sh
ai-workbench check
ai-workbench cloud                      # choose API endpoint, model, key
ai-workbench cloud ~/research/sample   # read-only project
ai-workbench cloud ~/research/sample --rw
ai-workbench pull-model qwen3:8b         # online download, no project attached
ai-workbench private                    # local model, no external network
ai-workbench private ~/scores --rw
AI_LOCAL_MODEL=qwen3:14b ai-workbench private ~/scores --rw
```

Default cloud and private folders are `~/AI-Workbench/cloud` and `~/AI-Workbench/private`. Copy the files you want to share into the appropriate folder. `--rw` allows changes to those originals; use a copy or version control. `--plain` launches the OpenCode TUI alone, and `--shell` starts only fish. If your shell cannot find the command, use `~/.local/bin/ai-workbench`.

Cloud accepts an OpenAI-compatible HTTPS Chat Completions endpoint (e.g. `https://openrouter.ai/api/v1`), exact tool-capable model ID, and key. The key is prompted for each launch, kept in the host relay process, and not passed to the container. The relay is intentionally restrictive: no direct native Anthropic/Responses-only API, images, remote tools, arbitrary HTTP proxying, or provider-specific extensions. Provider compatibility and real inference must be tested separately; use a low-limit prepaid key. The relay does not impose a monetary cap or guarantee zero retention.

Private mode uses an isolated Ollama container, CPU-only by default. Pull the model first; try Qwen3 8B on a machine with sufficient RAM (roughly 16 GB system memory is a starting point, not a guarantee). Override context via `AI_CONTEXT` and max output via `AI_OUTPUT`; default contexts are 16,384 local and 65,536 cloud, with 4,096 output tokens. Select values appropriate to the model and available memory. Cloud and private histories are separate per canonical project path, but do not mount a private project in cloud mode if it contains sensitive material.

## Terminal

Run `sh install-ai-workbench.sh --update-ui` to refresh the terminal using the installed image. Restart Workbench afterwards. The Agent pane opens OpenCode Mini with a musical cat and defaults to Tokyo Night. Type `neko` in a fish shell to see the cat again. Use `--plain` for full-screen OpenCode.

The tmux layout has a two-pane Agent window and Music and Research windows. The top bar identifies CLOUD / API only in amber or PRIVATE / OFFLINE in green. Mouse navigation is enabled. Fish runs in the human-facing panes; Bash is used for agent shell tools for compatibility.

| Shortcut | Action |
|---|---|
| Ctrl-b, 1 / 2 / 3 | Agent / Music / Research |
| Ctrl-b, arrow | Move between panes |
| Ctrl-b, z | Zoom current pane |
| Ctrl-b, H/J/K/L | Resize pane |
| Ctrl-b, ? | Help |
| Ctrl-b, d | Detach (the launcher then cleans up the container; start again to resume saved OpenCode history) |

## Music and research tools

- LilyPond (engrave source into PDF/SVG, optional MIDI), music21 (score parsing, MusicXML, theory and musicological analysis), ABC notation via abcmidi, mido/pretty_midi, FluidSynth with GM SoundFont.
- FFmpeg/ffprobe, SoX, librosa, soundfile, mutagen, ExifTool, SciPy (waveforms, spectrograms, metadata, signal analysis and conversion).
- Python with numpy, pandas, polars, DuckDB, PyArrow, matplotlib, openpyxl, python-docx, pypdf and PyMuPDF.
- Pandoc, XeLaTeX, Poppler, Ghostscript, Tesseract English/German, HTML parsing, and local Chromium/Playwright. Browser use is offline in both OpenCode modes, for local HTML/PDF and testing, not browsing websites. Chromium's own sandbox is not enabled by Playwright's default launch; use only trusted local content.
- Git, Node.js/npm, curl, jq, ripgrep, nano, file and common Unix utilities. Installing additional dependencies inside a running session is intentionally not supported: extend the generated Containerfile and rebuild online without mounting private data.

Examples (use `--rw` for persistent project outputs):

```sh
lilypond piece.ly
abc2midi melody.abc -o melody.mid
fluidsynth -ni /usr/share/sounds/sf2/FluidR3_GM.sf2 melody.mid -F melody.wav -r 44100
ffprobe -hide_banner recording.wav
pandoc notes.md -o notes.docx
pandoc notes.md --pdf-engine=xelatex -o notes.pdf
python -c 'from music21 import converter; s=converter.parse("score.musicxml"); print(s.analyze("key"))'
```

MuseScore Studio, Audacity and Sonic Visualiser are best installed natively if wanted for interactive editing or listening. This setup deliberately does not mount display or sound-server sockets, and does not install a DAW or a GUI browser on the host.

## Security model and limitations

**Subscription clients have direct network access.** The following isolation rules cover the private and cloud OpenCode modes. Both lack external network interfaces. Cloud has one Unix socket to a narrowly scoped HTTPS relay, and private shares only the offline Ollama network namespace. The launcher checks for external routes before starting the UI. No general host home, SSH agent, Podman socket, display socket, or GPU is passed through. Read-only image, dropped capabilities, no-new-privileges, and explicit nonrecursive workspace mount are defense-in-depth; OpenCode managed permission rules add prompts for shell/edit and block MCP/plugins and other providers. A user or agent with shell access can still read the entire mounted project and send any of it to the selected API in cloud mode, or modify anything in the writable mount. Do not mount credentials or a directory containing files you do not intend to disclose. Avoid concurrent changes to the workspace during launch, and do not run untrusted images or local project code. Host Podman configuration is trusted; the launcher rejects recognized automatic mount configurations. Rootless containers share the host kernel and are not a VM-grade boundary. Use a VM for genuinely hostile code or higher-assurance isolation. A compromised provider or model can return malicious instructions. There is no per-message human approval or automatic redaction. No encryption of local volumes is configured; use host disk encryption if needed.

On SELinux systems the script labels dedicated workspace folders. To permit relabeling another project, set `AI_SELINUX_RELABEL=1` only if you understand the consequences; prefer the dedicated directories. Unusual Podman, distribution or SELinux configurations may need adaptation. No external Strands Box, remote MCP, browser web access or localhost web UI is enabled by default.

## Testing and maintenance

Run `bash tests/smoke.sh` as a regular Linux user with Bash, Python 3 and curl. It uses a temporary home, simulated Podman commands and dummy credentials. No images or models are downloaded. In restricted environments, `SKIP_SOCKET_BIND=1 bash tests/smoke.sh` skips cloud startup while retaining in-memory relay tests.

The delivered installer and embedded Bash/Python passed static syntax checks; the relay's endpoint validation, local `/v1/models`, rejection of disallowed paths, wrong models and non-function tools were tested over a local Unix socket. The complete Podman image build, tmux interaction, Ollama inference and commercial API calls have NOT been tested in the authoring environment. The installer runs a version report, an external HTTPS failure check, Python imports and a local Chromium smoke test. Before trusting it with sensitive files, test both modes with dummy files, check `podman inspect` and review the resulting mounts and network configuration. Use `podman volume ls` to find histories and model storage; remove only deliberately selected volumes if you want to erase them. Rebuilding does not remove existing state.

Sources: OpenCode documentation (https://opencode.ai/docs/config/ and https://opencode.ai/docs/providers/), Podman run documentation (https://docs.podman.io/en/latest/markdown/podman-run.1.html), Ollama container documentation (https://docs.ollama.com/docker).

## After installation

Run `bash test-ai-workbench.sh` as the user who installed Workbench. It runs the installed checks, checks network interfaces and read-only access, then creates a MIDI file and a PDF in a temporary directory that it removes on exit. No model or API key is required. Test inference separately.

## Uninstall

Close Workbench sessions first. Run these commands from the repository as your normal user.

- `bash uninstall-ai-workbench.sh --dry-run` previews removal.
- `bash uninstall-ai-workbench.sh` asks for `UNINSTALL` and removes the launcher, generated files and tagged Workbench image.
- `bash uninstall-ai-workbench.sh --purge --dry-run` also lists history, subscription client and model volumes.
- `bash uninstall-ai-workbench.sh --purge` asks for `PURGE` and permanently deletes those volumes, including any files saved only in the container home.

All options keep project folders, Podman, shared images such as Ollama, and the repository itself.
