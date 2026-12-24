# Till’s first session with AI Workbench

Hi Till,

I thought you might enjoy putting a twelve-tone row through its paces before trusting the software with a real score. I’ve picked a little experiment where you can check the answer yourself, on paper or at the piano.

Tim Tom

## Start with the menu

On Linux, open a terminal and run `~/.local/bin/ai-workbench`. Choose **Local AI → Qwen 3** or another family. Pick a CPU or NVIDIA size from the hardware check and approve the download if needed. Choose **Music** and **Read and write** to save the exercise in `~/AI-Workbench/private/Music`. Use a folder with no important originals. Skip to step 3 to try the prompt.

The steps below show how to open a shell manually in a separate row-study folder.

## 1. Get ready in Linux

After installing AI Workbench, open an Linux terminal as your regular user. Private mode runs locally. You can skip the OpenCode account and API key.

Run these two lines whenever you open a fresh terminal. Without the second line, Workbench looks for the larger 8B model.

```bash
export PATH="$HOME/.local/bin:$PATH"
export AI_LOCAL_MODEL=qwen3:1.7b
```

Download the small model once while online. Even the standalone shell in private mode needs a downloaded model.

```bash
ai-workbench pull-model "$AI_LOCAL_MODEL"
```

## 2. Open a shell inside the container

Give the experiment its own folder. The `--rw` flag lets OpenCode change or delete files there. Leave it off when you only want to read a project.

```bash
mkdir -p ~/AI-Workbench/private/row-study
ai-workbench private ~/AI-Workbench/private/row-study --shell --rw
```

You’re now in the container’s fish shell. Run these commands one at a time. The first should print `/workspace`. The last opens OpenCode.

```fish
pwd
ls -la
python --version
opencode --version
opencode
```

## 3. Try a row study

Paste this into OpenCode. Review any commands it asks to run.

> Take the pitch classes 0, 2, 7, 3, 9, 1, 8, 4, 10, 5, 11, 6, with C = 0. Show the original row, its retrograde and its inversion around C. Check that each contains all twelve pitch classes exactly once.

The inversion should start **0, 10, 5**. If that looks right, try a second prompt.

> Write and run a Python script using music21 to save the three rows in sequence as row-study.mid in /workspace. Use quarter notes, starting in octave 4. Then use LilyPond to engrave a PDF with one labelled staff per row.

The small model can struggle with tool calls. If it only prints code, ask it to save and run the script. Check the actual files before relying on its answer.

Quit OpenCode, then run `ls -lh` in the container. Type `exit` to return to Linux. Your files should still be here:

```bash
ls -lh ~/AI-Workbench/private/row-study
```

## 4. Choose a layout for next time

From Linux, run **one** of these commands with the same model setting as above.

```bash
# OpenCode and a shell side by side, plus Music and Research windows
ai-workbench private ~/AI-Workbench/private/row-study --rw

# OpenCode alone
ai-workbench private ~/AI-Workbench/private/row-study --plain --rw
```

In the full layout, press **Ctrl+B**, release both keys, then press the shortcut.

| Key | Action |
| --- | --- |
| 1, 2, 3 | Switch to Agent, Music or Research |
| Arrow key | Move between panes |
| z | Zoom the current pane or restore the layout |
| d | Leave Workbench and stop its containers |

Save your work in `/workspace` before leaving. The launcher stops the session when you detach.

## A little extra for Till

In the Workbench fish shell, type `umbach` to sketch two bars in D minor. Try `umbach --midi` to generate a fresh phrase and save it as `umbach.mid` in the current folder. This requires write access. Rename the file before saving another take.
