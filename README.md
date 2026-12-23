# mediaforge

Local tools for audio and video, built on FFmpeg.

- The originals are never changed: every result is a new file.
- An unfinished result never gets the final name. If something fails or you stop it, nothing is left.
- Everything runs on your computer.

> **Status:** early development. `mux`, `split`, `sheet`, `snapshots` and `transcribe` work, and
> the first four also in the browser. Archiving is planned.

## Install

You need [uv](https://docs.astral.sh/uv/) and [FFmpeg](https://ffmpeg.org) in the PATH
(on Windows: `winget install Gyan.FFmpeg`). Then, in this folder:

```bash
uv sync
```

## In the browser

```bash
uv run python scripts/start.py            # or double-click mediaforge.cmd
uv run python scripts/start.py talk.mkv   # or drop a video on mediaforge.cmd
```

The first time, and after each change to `frontend/`, this builds the interface, which needs
[Node.js](https://nodejs.org) 26 or later. After that, `uv run mediaforge ui` starts it as well.

- **Mux:** play the video with the new audio, and adjust the offset while you listen.
- **Split:** go to the first picture of each part and press `M`. The cuts can be saved in the same
  YAML file that the command line reads.
- **Sheet and snapshots:** of one or several videos, or of the moments you mark.

Press `?` to see all the keys. The work goes on if you close the page; Ctrl+C in the window of the
server stops it. The server is at `http://127.0.0.1:8040` (`--port` changes it, and `--no-browser`
does not open the page). Only this computer can reach it, and videos are read where they are, never
uploaded. The paths of the last videos are kept in `%LOCALAPPDATA%\mediaforge\recent.json`, and
what you decided about each, in the browser; **Forget them** clears both.

Tested in Chrome, which plays most MP4, MKV and WebM files. When it cannot play the picture, the
page offers to make a small temporary copy. Sound such as AC3 or DTS is converted while it plays.

To use less memory, close the page while a long job runs, or use the command line.

## mux: put an audio track into a video

```bash
uv run mediaforge mux talk.mp4 voice.m4a                  # writes talk_mux.mp4
uv run mediaforge mux talk.mp4 voice.m4a --add            # keep the old audio as well
uv run mediaforge mux talk.mp4 voice.m4a -o result.mkv
```

The picture is always copied, without loss. So is the audio when the container can hold it;
otherwise nothing is written, and you choose between an `.mkv` result and `--encode-audio`.

| Option | What it does |
|---|---|
| `--offset TIME` | Delay the new audio: `600ms`, `0.6`, `1:30`. Negative to make it start earlier |
| `--test TIME` | Write only the start, as `talk_test.mp4`, to check the offset |
| `--add` | Add the audio as a second track instead of replacing the first |
| `--shortest` | End when the video or the new audio ends. Without it, nothing is cut |
| `--encode-audio` | Convert the new audio to AAC (Opus in `.webm`) |
| `--overwrite` | Replace the result if it exists |
| `--dry-run` | Show the plan and the FFmpeg command |

To find the right offset:

```bash
uv run mediaforge mux talk.mp4 voice.m4a --offset 600ms --test 2:00 --overwrite
```

If the sound comes **before** the picture, raise the offset; if it comes **after**, lower it.

Copied audio can only start at the edge of a packet, so a negative offset is exact to about
0.02 s with AAC. Results can be `.mp4`, `.m4v`, `.mov`, `.mkv` or `.webm`.

## split: cut a video into parts

```bash
uv run mediaforge split talk.mkv --at 00:10:00 --at 00:20:00   # talk_parte01.mkv, 02 and 03
uv run mediaforge split cuts.yaml
```

```yaml
# cuts.yaml. Relative paths count from the folder of this file.
input: C:\Videos\talk.mkv
breakpoints:
  - 00:10:00
  - 00:20:00
output_dir: parts   # optional: by default, the folder of the video
exact: false        # optional
```

| Mode | Picture | Where it cuts |
|---|---|---|
| By default | Copied, without loss, in seconds | At the keyframe nearest to each point |
| `--exact` | Re-encoded to H.264 (slow) | At the point |

No picture is lost or repeated between parts. The command says how far each cut moved, and
`--dry-run` shows it without writing. Around a cut, about 0.1 s of sound may go to the other part.
Chapters and cover images are not kept.

## sheet and snapshots

```bash
uv run mediaforge sheet talk.mkv                       # talk_sheet.jpg, 5x4 pictures
uv run mediaforge sheet C:\Videos --columns 6 --rows 5  # one sheet for each video in the folder
uv run mediaforge snapshots talk.mkv --count 10        # talk_snapshots/, at full size
uv run mediaforge snapshots talk.mkv --every 5:00
uv run mediaforge snapshots talk.mkv --at 12:30 --at 47:05
```

With several videos, one that fails does not stop the rest.

## transcribe: speech to Markdown

```bash
uv run mediaforge transcribe talk.mp4                       # writes talk_transcript.md
uv run mediaforge transcribe talk.mp4 --srt                 # and the subtitles, talk.srt
uv run mediaforge transcribe meeting.m4a --speakers 4       # says who speaks
uv run mediaforge transcribe meeting.m4a --speakers auto    # guesses how many people there are
```

It takes audio or video, in English or Spanish, and finds the language by itself. The audio never
leaves your computer: the network is only used to download the models, the first time.

- `==Marked words==` are the ones the model was least sure of. They help you review, but most
  mistakes are not marked: listen again to anything that matters.
- `--speakers auto` is good with clear recordings, such as online meetings, and often wrong with
  others. If it is, give the number.
- In talks in Spanish, now and then a sentence can come out in English. Most are detected and done
  again, not all.
- `--track` chooses the audio track when there are several.

| Model | Used for | Download | License |
|---|---|---|---|
| [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), by NVIDIA | Text | 660 MB | CC BY 4.0 |
| [Silero VAD](https://github.com/snakers4/silero-vad) | Finding speech | 2 MB | MIT |
| [pyannote segmentation 3.0](https://huggingface.co/pyannote/segmentation-3.0) | `--speakers` | 6 MB | MIT |
| [TitaNet small](https://catalog.ngc.nvidia.com/orgs/nvidia/teams/nemo/models/titanet_small), by NVIDIA | `--speakers` | 40 MB | Apache 2.0 |

They are kept in `%LOCALAPPDATA%\mediaforge\models`, or in the folder that `MEDIAFORGE_MODELS` names.

## Development

See [AGENTS.md](AGENTS.md) for the layout and the checks.

## License

[MIT](LICENSE).
