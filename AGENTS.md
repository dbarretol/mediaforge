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
  `waves.py` measures how loud a track is along its time, to draw it.
  `packets.py` reads what a file really holds, to compare a result with its original. `awake.py` keeps the computer awake:
  `cli.py` and `server/jobs.py` use it around every long job.
- `models.toml` is the only list of models: origin, license, revision, size and SHA-256. `inventory.py`
  reads it, and the `models.py` of each tool says which ones it uses. `downloads.py` fetches, checks and
  removes them, and `availability.py` asks whether they can still be downloaded, only when a person asks.
- Each tool has its own folder. In `mux/` and `split/`, `plan.py` decides everything without
  writing, and `run.py` writes and checks the result. `split/cuts.py` reads the YAML file.
- `sheet/` makes contact sheets and snapshots; `moments.py` chooses what to show.
- `transcribe/` turns speech into text. `words.py` has the types and the interfaces that engines
  follow; `parakeet.py`, `cohere.py`, `voice.py` and `speaker_models.py` are the only files that load the
  models' libraries; `text.py` writes the Markdown and the subtitles; `models.py` lists the models;
  `tools.py` downloads them and loads them once. Parakeet is the usual engine, and Cohere is chosen.
  `transcript.py` saves and corrects the result: its JSON file is the source, and the Markdown and the
  subtitles are made from it. What a person corrected is never replaced by transcribing again.
  An engine that cannot say something, such as its confidence, returns None and warns in `caution`.
- `stems/` separates the voice of a song from its music, and each instrument if asked: `NAMES` in `run.py` has both ways. The music is the sum of the instruments. `demucs.py` is the only file that loads the model's
  library, always on the processor: a graphics card gave results that were not numbers, without any error.
  It also turns off the telemetry of OpenVINO. `pieces.py` goes through the song in pieces that overlap, so that a
  long one does not fill the memory, and `check.py` listens to the results again.
  `mix.py` joins the parts again with the volumes of the command `remix`, and never counts the music and its instruments both.
- `cutout/` removes the background of pictures. `birefnet.py` and `rmbg.py` are the only files that load
  the models' libraries, and `picture.py` reads the picture and cleans its edge. `birefnet.py` compares
  the graphics card with the processor before trusting it, because a card can be wrong without any
  error; never take that out. It also turns off the telemetry of OpenVINO, before importing it.
  `outline.py` is for what a person draws around: it cuts the zone from the original, and never paints
  over the rest, which was much worse.
- `speak/` reads a text aloud. `text.py` and `numbers.py` prepare it, `piper.py` and `kokoro.py` are the
  only files that load the models' libraries, and `check.py` looks at the result. Its libraries are the
  extra `speak`, since espeak-ng is GPL: nothing outside those two files and `numbers.py` imports them,
  and never at the top of a file that the other commands load. The text never reaches the history.
  `dialogue.py` joins turns of both voices and keeps the last ones in memory, and `sound.py` makes them equally loud.
  Listening to the result again is for `cli.py` and `server/` to hand over, as `transcribe/` is another tool.
- `archive/` keeps the essence of a video. `fingerprint.py` turns it into votes and compares them,
  `catalog.py` reads, compares and checks the archives, `summary.py` makes the short video,
  `trash.py` is the only code that removes an original, and `run.py` puts it all together. It uses
  `sheet/`; `cli.py` and `server/` hand it the transcripts. The folders are the catalogue: there is no database.
- `cli.py` holds the commands, with no logic of its own.
- `server/` is the local API of the interface, also without logic of the tools: `app.py` has the
  routes, `jobs.py` the long work and `preview.py` what the browser cannot play or show.
- `frontend/` is the interface (Svelte, TypeScript, Vite). `state/sound.ts` keeps a separate sound
  in step with the picture, or several that start together, as in the mixer (`state/mixer.ts` and `MixerView.svelte`). `state/tools.ts` lists the tools, for the page that asks what to do and for
  the panel; `App.svelte` hands the player the sound to hear instead of that of the file, for `mux` and for
  the parts of a song, which `StemsView.svelte` draws; each panel gives the main button its text and its reason with `app.offer`.
  A picture has only one tool, `cutout`, which is therefore not on that page. A text has a page of its
  own, with `state/script.svelte.ts` and, for the turns of a conversation, `state/turns.ts`, as everything else starts from `app.video`. `state/transcript.ts` has
  the changes to a transcript, without the page, and `state/review.svelte.ts` saves them. The build goes
  to `server/dist`, which is not in the repository.
- `benchmarks/` compares speech models on public recordings, which are downloaded and never
  committed. The application does not use it. Its `README.md` says how to try another model.
- `README.md` is the overview for visitors, and `docs/commands.md` the reference of every option: a
  new or changed option goes there. Pictures in `docs/images` never show personal media or paths.
- Tools never import `cli.py` or `server/`, nor another tool unless the design says so.

## Rules

- Never change an original, and never delete one without asking in that run and checking its archive.
- Write through `finished_file`, `finished_files` or `finished_folder`, so that a failed
  or cancelled run leaves nothing behind.
- Pass FFmpeg arguments as a list, never through a shell.
- After writing, compare the result with the original, in `check.py` of the tool. That code never uses
  the plan, nor the times worked out for it: a mistake there would go unseen. It warns, and keeps the
  result. `history.py` writes down how each run ended, without folders.
- Never lose quality, tracks or length without saying so in `notes`.
- Audio never leaves the computer unless the person asks for it in that run.
- Pin each model in `models.toml` to an exact revision, with its size and SHA-256. Tests never download models:
  they use a pretend engine.
- The server only listens on 127.0.0.1 and refuses requests from other sites (`security.py`).
- Messages can name an option of the command line. If the interface shows it, add its label to
  `_ON_SCREEN` in `server/app.py`.
- Errors a person can act on are `MediaError`, with what to do next.

## Releases

- The version is in `pyproject.toml` (then `uv lock`). Each archive and each line of the history keep it.
- `CHANGELOG.md` says what a person notices, not each commit. A release needs its entry there, and its
  number in the install command of the README.
- From `main`, after the checks: `npm run build` in `frontend/`, and then `uv build --wheel`. The wheel
  takes the interface as it was last built, so never skip the first one.
- Publish only when the maintainer asks: a GitHub release with the tag `vX.Y.Z` and the wheel attached.
- `frontend/public/third-party-licenses.txt` has the licences of what the built interface includes.

## Checks

Before handing work over, all of these must pass:

```bash
uv run pytest
uv run ruff check
uv run ruff format --check
uv run pyright
```

And in `frontend/`:

```bash
npm run lint
npm run check
npm test
npm run build
```

`uv run python scripts/start.py --dev` runs the server and Vite together, to see each change to
the interface at once.
