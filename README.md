# mediaforge

Local tools for audio and video, built on FFmpeg.

- The originals are never changed: every result is a new file.
- An unfinished result never gets the final name. If something fails or you stop it, nothing is left.
- Everything runs on your computer.

> **Status:** early development. `mux`, `split`, `sheet` and `snapshots` work. Transcripts,
> archiving and an interface in the browser are planned.

## Install

You need [uv](https://docs.astral.sh/uv/) and [FFmpeg](https://ffmpeg.org) in the PATH
(on Windows: `winget install Gyan.FFmpeg`). Then, in this folder:

```bash
uv sync
```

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

## Development

See [AGENTS.md](AGENTS.md) for the layout and the checks.

## License

[MIT](LICENSE).
