# Benchmarks of the speech models

To decide whether another model deserves a place in mediaforge, or whether a change to an engine
makes it better or worse. The application does not need any of this.

```bash
uv run python benchmarks/samples.py            # download and join the samples, once
uv run python benchmarks/measure.py parakeet   # transcribe them with an engine
uv run python benchmarks/measure.py cohere
uv run python benchmarks/score.py              # compare
```

FFmpeg must be in the PATH. Everything goes to `benchmarks/data`, which is not in the repository:
about 230 MB, that can be deleted at any time. `measure.py` uses the models of the application, and
downloads them if they are missing: `uv run mediaforge models` lists and removes them.

## Samples

Public recordings, with a text written by people. `recipe.json` says which clips each sample has,
and its SHA-256, so that a result can be compared with an older one.

| Sample | Minutes | What it is |
|---|---|---|
| `radio` | 26 | Spontaneous Spanish on the radio, 20 voices |
| `meeting` | 17 | A meeting in English, 4 voices that overlap |
| `mixed_talk` | 8 | The radio and the meeting, alternating languages |
| `mixed_read` | 5 | Read sentences, alternating languages |
| `radio_short`, `read_es`, `read_en` | 2.5 each | For a quick look: too short to decide |

| Source | Licence |
|---|---|
| [FLEURS](https://huggingface.co/datasets/google/fleurs), read sentences | CC BY 4.0 |
| [CIEMPIESS Test](https://huggingface.co/datasets/ciempiess/ciempiess_test), radio | CC BY-SA 4.0 |
| [AMI](https://groups.inf.ed.ac.uk/ami/corpus/), meeting ES2004a | CC BY 4.0 |

**Do not add private recordings**, nor the automatic captions of a meeting as if they were right.

## Results of December 2026

Wrong words, out of 100. Fewer is better.

| Sample | Parakeet v3 | Cohere 2, whole | Cohere 2, in mediaforge | Cohere 2 nano |
|---|---|---|---|---|
| `radio` | 7.4 | 7.6 | 7.6 | 8.0 |
| `meeting` | 21.6 | 16.0 | 16.2 | 19.3 |
| `mixed_talk` | 16.8 | 37.9 | 15.6 | 16.8 |

*Whole* gives the model all the sound at once; mediaforge gives it in blocks, and listens again
where there is speech without words. That was adjusted with `mixed_talk`, so its figure is
optimistic. [Which model to choose](../docs/commands.md) follows from this table.

## Trying another model

Write a class like the engines of `src/mediaforge/transcribe/`, in `benchmarks/candidate.py`:

```python
class Candidate:
    name = "The new model"
    caution = ""

    def __init__(self, root):  # the folder of the models of mediaforge
        ...

    def words(self, sound):  # one channel, float32, 16 kHz
        yield Word(start, end, text, confidence)  # from mediaforge.transcribe.words
```

Then `uv run python benchmarks/measure.py candidate:Candidate`. If it needs another library, add
`--with`: `uv run --with some-library python benchmarks/measure.py candidate:Candidate`.

Before deciding:

- Look at the range that `score.py` gives. If it includes 0, the samples do not tell them apart.
- Look at the gaps. A model that leaves out whole sentences can still have few wrong words.
- Measure the speed with nothing else running, and one engine at a time.
