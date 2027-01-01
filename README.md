# mediaforge

**Everyday work with audio, video and pictures, on your own computer:** replace the sound of a video,
cut it into parts, see it at a glance, turn speech into text and text into speech, remove the
background of a picture, separate the voice of a song from its music, and keep the essence of the videos that take too much space. In the browser
or from the command line, built on [FFmpeg](https://ffmpeg.org).

![The Split tool: a video, three marks on its timeline, and the list of the parts that they make](docs/images/split.png)

> **Status:** early development. Every tool works, in the browser and from the command line.
> It is made and tested on Windows 11; other systems are untested.

[What it does](#what-it-does) · [Get started](#get-started) · [In the browser](#in-the-browser) ·
[From the command line](#from-the-command-line) · [How it works](#how-it-works) ·
[Development](#development)

## What it does

| Tool | What it is for | What you get |
|---|---|---|
| **Mux** | Put a better recording of the sound into a video, and adjust when it starts | `talk_mux.mp4` |
| **Split** | Cut a long video into parts, without losing quality | `talk_part01.mp4`, `talk_part02.mp4`… |
| **Sheet** | See a whole video in one picture | `talk_sheet.jpg` |
| **Snapshots** | Save single pictures at full size, loose or in a ZIP file | `talk_snapshots/` |
| **Transcribe** | Turn speech in English or Spanish into text, say who speaks, and correct it beside the video | `talk_transcript.md` and `.json`, `talk.srt` |
| **Separate** | Get the voice of a song and its music, each in a file. On the command line, it is `stems` | `song_vocals.wav` and `song_instrumental.wav`, and one for each instrument if you want. And `song_mix.wav`, with each part as loud as you choose |
| **Cutout** | Remove the background of pictures | `photo_cutout_rmbg.png`, or `.webp` |
| **Speak** | Read a text in Spanish aloud | `notes_speech_piper.wav`, or `.m4a` |
| **Dialogue** | Read a conversation in Spanish with two voices, a man and a woman. On the page, it is part of Speak | `script_dialogue_piper.wav`, or `.m4a` |
| **Archive** | Keep a summary, pictures and a fingerprint of a heavy video, and recognise it later | A folder, usually of 1 to 5 MB |

What you can count on:

- **Your originals are never changed.** Every result is a new file. Only `archive` can remove an
  original, if you ask for it, and it always asks for confirmation.
- **No half-made files.** An unfinished result never gets the final name. If something fails or you
  stop it, nothing is left.
- **Checked.** `mux`, `split` and `archive` compare each result with the original, and `transcribe`
  looks for speech left without text. `stems` checks that the parts make the song
  together, and `remix` that each one has its volume. `cutout` checks the size and the colours, and `speak` the length
  and the silences. `sheet` and `snapshots` check that they show the right moments. All of them say
  what they [found](docs/commands.md#what-is-checked).
- **Private.** Everything runs on your computer, and your files are never uploaded. The network is
  only used to download the models, the first time that you transcribe, separate a song, cut out a picture
  or read a text aloud, and to see whether they are still there, if you ask.

## Get started

You need:

- [uv](https://docs.astral.sh/uv/), which also installs Python and the libraries.
- [FFmpeg](https://ffmpeg.org) in the PATH. On Windows: `winget install Gyan.FFmpeg`.

### Install it

```bash
uv tool install --python 3.13 https://github.com/dbarretol/mediaforge/releases/download/v0.5.0/mediaforge-0.5.0-py3-none-any.whl
mediaforge ui                  # in the browser
mediaforge sheet talk.mkv      # or from the command line
```

If the terminal does not find `mediaforge`, run `uv tool update-shell` and open a new one.

The [releases](https://github.com/dbarretol/mediaforge/releases) have the newest version, and the
[changelog](CHANGELOG.md) what is new in it. To update, run the command that the new release gives.
`uv tool uninstall mediaforge` removes it, but not the models: before that,
`mediaforge models remove` deletes them.

The examples on the rest of this page are for a clone of the repository. If you installed it, leave
`uv run` out.

### Or run it from the source

This also needs [Node.js](https://nodejs.org) 26 or later, to build the interface. The command line
does not need it.

```bash
git clone https://github.com/dbarretol/mediaforge.git
cd mediaforge
uv sync
```

Then open it in the browser:

```bash
uv run python scripts/start.py            # or double-click mediaforge.cmd
uv run python scripts/start.py talk.mkv   # or drop a video on mediaforge.cmd
```

Or use the command line:

```bash
uv run mediaforge sheet talk.mkv
```

`start.py` builds the interface the first time, and after each change to `frontend/`. After that,
`uv run mediaforge ui` starts it as well.

### To read texts aloud

`speak` needs a part that is installed only if you ask for it. It uses
[espeak-ng](https://github.com/espeak-ng/espeak-ng) and [Piper](https://github.com/OHF-Voice/piper1-gpl),
whose licence is the GPL, not the MIT of mediaforge:

```bash
uv sync --extra speak          # in a clone of the repository
```

If you installed mediaforge, close it and run this instead of the command of [Install it](#install-it):

```bash
uv tool install --python 3.13 "mediaforge[speak] @ https://github.com/dbarretol/mediaforge/releases/download/v0.5.0/mediaforge-0.5.0-py3-none-any.whl"
```

## In the browser

Open a video or a recording and say what to do with it. A picture goes straight to
Cutout, and a text to Speak. The list at the top of the panel changes to another tool, and **All
tools** goes back to this page:

![The page to choose a tool: Mux, Split, Sheet, Snapshots, Transcribe, Separate and Archive, each with a drawing of what it does](docs/images/choose.png)

The button at the top right says what it is about to do, such as **Split into 4 parts**, and what is
missing if it cannot yet. **Results**, beside it, shows how the work goes from any page.

**Mux:** play the video with the new audio, and adjust the offset while you listen.

![The Mux tool, with a new audio file and its offset in milliseconds](docs/images/mux.png)

**Split:** go to the first picture of each part and press `M`. The cuts can be saved in the same YAML
file that the command line reads.

**Sheet and snapshots:** of one or several videos, of a folder and those inside it, or, for
snapshots, of the moments you mark. This is a sheet of 4 by 3 pictures:

![A contact sheet: twelve pictures of a video, each with its time](docs/images/sheet.jpg)

**Transcribe:** videos or audio files, with or without speakers. Then read the result beside the
recording: each word lights up as it is heard, and a click on it goes there. Correct the text, name
who speaks, make the paragraphs shorter or longer, and the files are updated by themselves. There
are two models to choose from, and the page says
[when each one is better](docs/commands.md#which-model-to-choose).

![A transcript beside its video: the word that is heard is lit up, and a doubtful one is marked](docs/images/transcribe.png)

**Separate:** songs or videos with music. You get the voice and the music in two files and, if you
want, also the drums, bass, guitar, piano and the rest, each in its own. If nobody sings, say so, and no melody is taken for a voice. The page draws the waves of the song and of each part, one under the other: change from one to another without losing the
moment, or click on a wave to listen from there. Or play all the parts at once, as in
a mixer: change the volume of each one, mute it or hear it alone, and save the result, such as the song without its guitar. It also says what to know about [its model](docs/commands.md#stems-separate-the-voice-of-a-song-from-its-music)
before downloading it.

**Cutout:** open a picture, or several, and slide a line over each one to compare it with its cutout, on
white, on dark or on any colour. If the background is full of things, and some of them stay, draw
around what you want to keep: the model looks again only there, and the rest goes. The page says which
of the [two models](docs/commands.md#cutout-remove-the-background-of-pictures) are on your computer,
with a button to download or delete each one.

**Speak:** open a text, or press **Write or paste a text**. The page says how long it will take while
you write, and then you listen to it there. It can be the voice of a man or of a woman. If it does not convince
you, try the other model and compare them. The words that it says wrong can be corrected, for that text and for the next ones.

![The Speak tool: a text, how long it takes, and the same text read by two voices](docs/images/speak.png)

**Archive:** keep the essence of a video, watch its summary, find out whether you had it already, and
then, if you want, send the original to the Recycle Bin.

![The Archive tool, with a finished archive and the button to delete the original](docs/images/archive.png)

### Good to know

Press `?` to see all the keys. The work goes on if you close the page; Ctrl+C in the window of the
server stops it. The server is at `http://127.0.0.1:8060` (`--port` changes it, and `--no-browser`
does not open the page). Only this computer can reach it, and videos are read where they are, never
uploaded. The paths of the last videos are kept in `%LOCALAPPDATA%\mediaforge\recent.json`, and
what you decided about each, in the browser; **Forget them** clears both. There is also a
[history](docs/commands.md#what-is-checked) of what was done, with names but no folders.

Tested in Chrome, which plays most MP4, MKV and WebM files. When it cannot play the picture, the
page offers to make a small temporary copy. Sound such as AC3 or DTS is converted while it plays.

To use less memory, close the page while a long job runs, or use the command line.

## From the command line

```bash
uv run mediaforge mux talk.mp4 voice.m4a --offset 600ms        # new sound, 0.6 s later
uv run mediaforge split talk.mkv --at 00:10:00 --at 00:20:00   # three parts
uv run mediaforge sheet C:\Videos -r                           # a sheet of every video in there
uv run mediaforge snapshots talk.mkv --every 5:00 --zip        # a picture every 5 minutes
uv run mediaforge transcribe meeting.m4a --speakers 4 --srt    # text and subtitles
uv run mediaforge stems song.m4a                               # its voice and its music, apart
uv run mediaforge stems song.m4a --parts instruments           # and also each instrument
uv run mediaforge remix song.m4a --without guitar              # the song again, without one of them
uv run mediaforge speak notes.txt                              # read it aloud
uv run mediaforge dialogue script.txt                          # a conversation, with two voices
uv run mediaforge archive talk.mkv                             # keep its essence
uv run mediaforge lookup downloaded.mp4                        # was it archived already?
```

**[All the commands and their options](docs/commands.md)**, with what each one can and cannot do.

## How it works

The browser and the command line are two doors to the same tools, so what is in both gives the same
results.

```mermaid
flowchart TD
    browser["Browser<br/>Svelte"] --> server["Local server<br/>FastAPI, 127.0.0.1 only"]
    terminal["Command line<br/>Typer"] --> tools
    server --> tools["Tools<br/>mux · split · sheet · snapshots<br/>transcribe · stems · remix · cutout · speak · archive"]
    tools --> ffmpeg["FFmpeg"]
    tools --> models["Models<br/>to transcribe, separate,<br/>cut out and speak"]
    originals[("Your files")] -. "only read" .-> tools
    tools --> results[("New files")]
```

A result takes its final name only when it is complete, and then it is checked:

```mermaid
flowchart LR
    ask["You ask for<br/>a result"] --> plan{"Can it<br/>be done?"}
    plan -- no --> why["Says why, and<br/>what to do next"]
    plan -- yes --> work["Write under a<br/>temporary name"]
    work --> ok{"Finished?"}
    ok -- yes --> final["Give it the<br/>final name"]
    final --> check["Check it against<br/>the original, and<br/>say what was found"]
    ok -- "failed or stopped" --> clean["Remove what<br/>was written"]
```

## Development

Python 3.13 and Svelte 5. [AGENTS.md](AGENTS.md) has the layout of the code, the rules and the checks
to pass. To see each change to the interface at once:

```bash
uv run python scripts/start.py --dev
```

The pictures on this page come from a video made for them, with a synthetic voice.

## License

[MIT](LICENSE). The models are downloaded apart and have their own licenses, which are in
[the list of all of them](src/mediaforge/models.toml). More about those
[to transcribe](docs/commands.md#which-model-to-choose),
[to separate songs](docs/commands.md#stems-separate-the-voice-of-a-song-from-its-music), which declares none,
[to cut out](docs/commands.md#cutout-remove-the-background-of-pictures), one of them for non-commercial
use only, and [to speak](docs/commands.md#which-voice-to-choose). `speak` also uses GPL libraries,
[installed only if you ask for them](#to-read-texts-aloud).
