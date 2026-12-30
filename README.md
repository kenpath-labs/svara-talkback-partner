# Svara TalkBack

A screen reader for Windows that speaks with Svara, an Indian text to speech model. It reads what is on the screen,
speaks typed letters, and works in Word, Excel, PowerPoint, Notepad, File Explorer and Chrome.

It is built on [NVDA](https://www.nvaccess.org/). The voice runs on this computer's processor: no graphics card is needed,
and what is on the screen is not sent anywhere to be spoken.

- **Languages:** English, Hindi, Kannada, Tamil, Telugu, Malayalam, Bengali, Marathi, Gujarati and Punjabi.
- **Voice:** Meera (calm). You can add others from a recording: see [The voice model](#the-voice-model).
- **Svara TalkBack Control:** a window to start and stop Svara TalkBack, hear each voice and choose one.
- **Says less by default:** it leaves out clutter such as long web addresses. Caps Lock+Alt+Q changes how much it says.

## Controls

Hold **Caps Lock** (or Insert) and press the other key. Two presses of Caps Lock still turn capitals on.
Caps Lock+Alt+H opens this list while Svara TalkBack is running.

### Start here

| What it does | Keys | Laptop layout, where different |
| --- | --- | --- |
| Stop talking | Control |  |
| Pause and continue | Shift |  |
| How much it says: less, only when asked, everything | Caps Lock+Alt+Q |  |
| This list | Caps Lock+Alt+H |  |
| Menu and settings | Caps Lock+J or Caps Lock+N |  |
| Practice: press any key to hear what it does. Same keys to leave | Caps Lock+1 |  |
| Speech off, beeps, on demand, talk | Caps Lock+S |  |
| Quit | Caps Lock+Q, then Enter |  |

### Reading

| What it does | Keys | Laptop layout, where different |
| --- | --- | --- |
| Read everything from here | Caps Lock+Down arrow | Caps Lock+A |
| Current line. Twice spells it | Caps Lock+Up arrow | Caps Lock+L |
| Selected text | Caps Lock+Shift+Up arrow | Caps Lock+Shift+S |
| Move and read by letter, word, line | Arrow keys, Control+Left or Right, Up or Down |  |
| Repeat the last thing said | Caps Lock+X |  |
| Clipboard | Caps Lock+C |  |
| Play or pause music or video, from any app | Caps Lock+Alt+P |  |

### Where am I

| What it does | Keys | Laptop layout, where different |
| --- | --- | --- |
| Window title | Caps Lock+T |  |
| Item in focus | Caps Lock+Tab |  |
| Whole window | Caps Lock+B |  |
| Status bar | Caps Lock+End | Caps Lock+Shift+End |
| Time. Twice for the date | Caps Lock+F12 |  |
| Battery | Caps Lock+Shift+B |  |

### Web pages (add Shift to go backwards)

| What it does | Keys | Laptop layout, where different |
| --- | --- | --- |
| Heading, or level 1 to 6 | H, or 1 to 6 |  |
| Link, button, edit box | K, B, E |  |
| Form field, check box, combo box | F, X, C |  |
| List, list item, table, graphic, landmark | L, I, T, G, D |  |
| List of all links and headings | Caps Lock+F7 |  |
| Find, find next | Caps Lock+Control+F, Caps Lock+F3 |  |
| Switch between reading the page and typing in it | Caps Lock+Z or Caps Lock+Space |  |
| Move in a table | Control+Alt+Arrow keys |  |

### Voice

| What it does | Keys | Laptop layout, where different |
| --- | --- | --- |
| Next Svara voice | Caps Lock+Alt+V |  |
| Choose what to change: voice, rate, pitch, volume | Caps Lock+Control+Left or Right | Caps Lock+Shift+Control+Left or Right |
| Turn it up or down | Caps Lock+Control+Up or Down | Caps Lock+Shift+Control+Up or Down |
| Speak typed letters, typed words | Caps Lock+2, Caps Lock+3 |  |
| Read what the mouse points at | Caps Lock+M |  |

### Everyday keys

These belong to Windows and the apps. Svara TalkBack reads where they take you.

| To do this | Press |
| --- | --- |
| Next or previous link, button or box | Tab, Shift+Tab |
| Press the item you are on | Enter or Space |
| Menu bar in Word, Excel and PowerPoint | Alt, then the arrow keys |
| Back to the web page when lost in Chrome | Ctrl+F6 |
| Start of a PDF in Chrome, below the toolbar | Ctrl+Home |
| Send one key straight to the app or web page | Caps Lock+F2, then the key |

## Use only the voice, in another screen reader or app

`svara_fast` and `svara_reader` do not depend on NVDA. After [Set up](#set-up), this makes a sound file:

```powershell
uv run -m svara_fast.engine --text "Hello, how are you?" --ref svara_reader/voices/Meera.wav --out hello.wav
```

| To do this | Look at |
| --- | --- |
| Make speech, whole or streamed in small pieces | `Engine` in `svara_fast/engine.py` |
| Start fast, stop at once and remember short phrases, as a screen reader needs | `Speaker.say` in `svara_reader/speech.py` |
| Run the voice as a separate process with messages in and audio out | `svara_reader/server.py`; `nvda_addon/synthDrivers/_svara_process.py` is a client for it, under the GPL |

There is no Windows SAPI 5 voice here yet. One could start `svara_reader.server` and pass its audio on.

## Practise and show it

The [usecase](usecase/README.md) folder has step by step scripts for Word, Excel, PDF, YouTube, a bank form and languages, with the files they need.

## Set up

You need Windows 10 or 11 (64-bit), [uv](https://docs.astral.sh/uv/getting-started/installation/), about 8 GB of free
space, and the Hugging Face token from Kenpath Labs. Close any other screen reader before you start the app.

1. Get the code: download the ZIP from the latest release on GitHub, and extract it. Or use `git clone`.
2. Double-click `Set up.cmd`.
3. Notepad opens the file `.env`. Paste your token after `HF_TOKEN=`, save, and close Notepad.

Setup then downloads the voice model (about 1.7 GB) and NVDA, and builds the app. If it stops, run it again to continue.

The same by hand, in PowerShell in the project folder, after copying `.env.example` to `.env` and adding the token:

```powershell
uv sync
uv run -m svara_fast.download
uv run -m svara_fast.convert quick
# nvda_2026.3.3.exe is at https://github.com/nvaccess/nvda/releases/tag/release-2026.3.3
uv run -m svara_reader.build path\to\nvda_2026.3.3.exe
```

Then open `SvaraTalkBack\Svara TalkBack Control.exe`, or `SvaraTalkBack\Svara TalkBack.lnk` to start it directly. After changing the code, close Svara TalkBack, run `uv run -m svara_reader.build`
and open it again; your settings are kept.

This `SvaraTalkBack` folder points at the project and its `.venv`, so it does not work if it is copied to another computer.

### On a pendrive, for any computer

This makes a complete copy that needs no installing. It takes about 1.5 GB and a few minutes:

```powershell
uv run -m svara_reader.portable D:/SvaraTalkBack
```

Only voices listed in `SHAREABLE` in `svara_reader/build.py` go along. To take every voice you have added, use `--all-voices`.

The copy contains the private voice model, so ask Kenpath Labs before you give it to anyone else.

On the other computer, open the folder and read `READ ME FIRST.txt`. Run the command again after a change: it copies only what is new.

## The voice model

GitHub refuses files over 100 MB, so `svara_fast/download.py` gets the model from
[kenpath/svara-turbo-quants-onnx-int4](https://huggingface.co/kenpath/svara-turbo-quants-onnx-int4), which is private. It always
gets the same version: to use a newer one, change `REVISION` there.

`convert quick` keeps the released weights. The slower steps in `svara_fast/convert.py` make a smaller language model, all in
4-bit. If you are given such a `models/svara-fast` folder, use it in place of `convert quick`.

To add a voice, put a clean recording of 5 to 30 seconds in `svara_reader/voices/Name.wav`, add the name to `VOICES` in
`svara_reader/build.py`, record its typed letters, make its sample for Svara TalkBack Control, then build again. Only use recordings made with the speaker's documented consent.

```powershell
uv run --with "onnx-asr[cpu,hub]" -m svara_reader.phrases Name
uv run -m svara_reader.samples Name
```

## What is where

| Folder | What it holds |
| --- | --- |
| `nvda_addon` | The part that runs inside NVDA: voice driver, commands, how much is said |
| `svara_reader` | The speech process, text clean-up, voices, and the script that builds the app |
| `svara_fast` | The fast voice engine and the conversion of the model |
| `models/svara-reader` | Recorded sounds for typed letters, so typing never waits |
| `app` | Svara TalkBack Control: `TalkBackControl.cs` is what it does, `Window.xaml` is how it looks |
| `usecase` | Scripts for showing Svara TalkBack, and the practice files |
| `tests` | Tests that need neither the model nor NVDA: `uv run -m pytest` |

## Known limits

- Marathi and other languages written like Hindi are read as Hindi, unless the document says which language it is in.
- Pitch can still move a little from line to line.
- Very short words can be unclear on their own.
- Outlook has not been tested.
- Svara TalkBack Control shows the voice saved when Svara TalkBack last closed. After Caps Lock+Alt+V it can name the wrong one until Svara TalkBack is restarted.
- Four cores with eight threads use all eight. That was measured on one laptop in the Best performance power mode; in Balanced, fewer was faster.

## Credits and licences

- NVDA by NV Access and contributors, GNU General Public License version 2 or later.
- Svara Turbo, the voice model, by Kenpath Labs. It is not in this repository and has its own licence.
- Meera's recording: IndicTTS (IIT Madras), from
  [SYSPIN/LIMMITS24](https://huggingface.co/datasets/SYSPIN/LIMMITS24_target_speaker_fewshot_samples), CC BY 4.0.
- This repository: Apache License 2.0, except the NVDA add-on (GPL version 2 or later) and Meera's voice (CC BY 4.0). See [the licence](LICENSE.md).
