# mediaforge

Local tools for audio and video, built on FFmpeg.

- The originals are never changed: every result is a new file.
- An unfinished result never gets the final name. If something fails or you stop it, nothing is left.
- Everything runs on your computer.

> **Status:** early development. Only `mux` works so far. Splitting, contact sheets, transcripts,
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

## Development

See [AGENTS.md](AGENTS.md) for the layout and the checks.

## License

[AGPL-3.0-or-later](LICENSE).
