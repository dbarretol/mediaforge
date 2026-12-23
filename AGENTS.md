# Instructions for coding agents

## Environment

- Use **uv** for everything: `uv sync`, `uv add <pkg>`, `uv run <cmd>`.
  Never use `pip` or `conda`, and never install packages into a global Python.
- Python version: see `.python-version`. FFmpeg and ffprobe must be in the PATH.

## Language

- Everything in this repository is in **English**: identifiers, comments, docstrings, log
  messages, tests, CLI and UI text, README, commit messages and pull request descriptions.

## Git workflow

- Work on a local branch created from `main` (one per phase or per milestone).
- **Do not commit or push.** The maintainer commits and pushes.
- After the push, open a **draft** pull request to `main` with a description in English.
- Run other git operations only when asked.

## Documentation and data

- Internal notes (design decisions, logs, research) are kept outside this repository.
  Do not add them here; keep the repository suitable for publication.
- **Never add personal media.** Tests make small synthetic files with FFmpeg.

## Layout

- `src/mediaforge/media/` is what every tool shares: `probe.py` reads files, `ffmpeg.py` runs
  FFmpeg with progress and cancellation, `output.py` writes results safely, `frames.py` takes
  still pictures and `files.py` finds the videos in a folder.
- Each tool has its own folder. In `mux/` and `split/`, `plan.py` decides everything without
  writing, and `run.py` writes and checks the result. `split/cuts.py` reads the YAML file.
- `sheet/` makes contact sheets and snapshots; `moments.py` chooses what to show.
- `transcribe/` turns speech into text. `words.py` has the types and the interfaces that engines
  follow; `parakeet.py` and `speaker_models.py` are the only files that load the models' libraries;
  `text.py` writes the Markdown and the subtitles; `models.py` lists the models.
- `cli.py` holds the commands, with no logic of its own.
- Tools never import `cli.py`, nor another tool unless the design says so.

## Rules

- Never change an original. Write through `finished_file` or `finished_files`, so that a failed
  or cancelled run leaves nothing behind.
- Pass FFmpeg arguments as a list, never through a shell.
- Never lose quality, tracks or length without saying so in `notes`.
- Audio never leaves the computer unless the person asks for it in that run.
- Pin each model to an exact revision, with its size and SHA-256. Tests never download models:
  they use a pretend engine.
- Errors a person can act on are `MediaError`, with what to do next.

## Checks

Before handing work over, all of these must pass:

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
uv run pyright
```
