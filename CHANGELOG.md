# Changelog

What changes for the people who use mediaforge. Versions follow
[Semantic Versioning](https://semver.org); before 1.0, a new minor version can change how something
works.

## 0.5.0 - 2027-01-01

- **A mixer for the songs that are separated.** On the page, **All at once, as a mixer** plays the voice and the
  instruments together: change the volume of each one, mute it or hear it alone while it sounds, and save the
  result as `song_mix.wav`, in FLAC or in M4A. From the command line, it is
  [`remix`](docs/commands.md#remix-join-the-parts-of-a-song-again): `mediaforge remix song.m4a --without guitar`.
- **Music where nobody sings:** `stems --parts no-voice`, or **Nobody sings** on the page, gives only the instruments.
  Sometimes the model takes a melody for a voice, and even for half of the song: this way it stays whole with the rest.

## 0.4.0 - 2027-01-01

- **`stems` separates the voice of a song from its music**, in the browser, where it is called Separate, and from
  the command line. It takes songs and videos, and writes two files as long as the original, in WAV, FLAC or
  M4A. Its model takes 110 MB, and [declares no license](docs/commands.md#stems-separate-the-voice-of-a-song-from-its-music):
  that is said before downloading it. `mediaforge models` lists it, downloads it and removes it too.
  With `--parts instruments`, or **Voice, music and each instrument** on the page, it writes seven files: those two,
  drums, bass, guitar, piano, which is the least reliable, and other, with the rest.
  The page draws the waves of the song and of its parts, to listen to any of them at the same moment.
  A song that is already separated shows its results when it is opened, and doing it again asks whether to replace
  them or to keep both.
- In Mux, changing or moving the sound while it was still being read could leave the player without sound and
  its position still. It no longer happens.
- A recording without picture now opens the page that asks what to do with it, as it can be transcribed
  or separated.

## 0.3.1 - 2026-12-31

`speak` and `dialogue` read these better:

- **Pesos:** `MX$500`, `$500 MXN` and `$500 pesos`. The last two were read as dollars. A `$` alone still is.
- **Soles:** `S/ 50`, `s/50`, `S/. 50`, `50 PEN` and `PEN 50`.
- **Cents,** in every currency: `S/ 12.50` is “doce soles con cincuenta céntimos”, `S/ 0.50`
  “cincuenta céntimos”, and `S/ 1.00` “un sol”.
- **Telephones**, figure by figure, and versions and addresses such as `1.2.3` and `192.168.1.10`.
- **Fractions and ordinals:** `1/2 taza`, `3.er lugar`, `2da`.
- **Ranges,** such as `10-15 minutos`, and `200 mil personas`, which is “doscientas mil”.
- **Numbered lists,** with a pause after each point, and the tables of Markdown, row by row.

New installations no longer take versions of Piper that were not tried with mediaforge.

## 0.3.0 - 2026-12-31

Texts and conversations read aloud, and pictures without their background.

- **`speak` reads a text aloud**, in Spanish and with the voice of a man or of a woman,
  in the browser and from the command line. It has
  [two models](docs/commands.md#speak-read-a-text-aloud): Piper, the
  usual one, which takes about 3 seconds for each minute of sound, and Kokoro, slower and more
  natural. Figures, dates and prices are said in words, and you can teach it how to say a name. The page
  says how long a text takes while you write it, lets you compare the voices, and makes a
  smaller M4A of a WAV. For more than 2 minutes, it asks first. It is installed apart: see [Get started](README.md#to-read-texts-aloud).
- **`dialogue` reads a conversation** with both voices, a man and a woman, in the browser and from the
  command line. On the page you say who has each turn, move them, hear one by itself, or write
  it all as a text. Changing a turn makes only that one again. The script says [who speaks](docs/commands.md#dialogue-a-conversation-with-two-voices) above each turn, such as
  `=== Ana ===`.
- **`cutout` removes the background of pictures**, in the browser and from the command line, and
  writes a transparent PNG or, much smaller, a WebP. The page compares it with the original, and
  downloads and deletes its models.
  It has [two models](docs/commands.md#cutout-remove-the-background-of-pictures): RMBG 1.4, the
  usual one, light but for non-commercial use only, and BiRefNet lite, a little more
  precise. Glass and smoke often come out wrong.
- On the page, **you can draw around what to keep** in a picture. The model looks at it again only
  there, and the rest goes. It is for backgrounds full of things, which the model can take for the subject.
- `mediaforge models` also lists, downloads and removes the models of `cutout` and `speak`. `models
  remove` without `--model` deletes them too.
- **`mediaforge models check`** says whether each model can still be downloaded, without downloading it.
  Do it from time to time, above all before you delete one. All of them are now in
  [one list](src/mediaforge/models.toml), with their origin, license and SHA-256.
- After opening a video, a page asks **what to do with it**, and says what each tool is for. It also
  says what you left half done, and whether there is already a transcript to read. The tabs, which
  no longer fitted, are now a list at the top of the panel.
- The main button **says what it does**, such as “Split into 4 parts”, instead of “Generate”. If it
  cannot be pressed, the reason is beside it. `Ctrl+G` still works.
- **Results** have their own button, on every page: it shows the progress, and what is ready.
- The Back button of the browser goes to the page before, and reloading keeps the video open.
- The files you add and the options of each tool stay while you look at another one.
- Options that are seldom needed are folded, and the panel is a little wider.

## 0.2.0 - 2026-12-31

The first release. Everything made before it says version 0.1.0.

### What it has

- **Mux, split, sheet, snapshots, transcribe and archive**, in the browser and from the command line.
- **Transcripts that you can correct** beside the recording, with the names of who speaks.
- **Two speech models**, Parakeet and Cohere 2, that are downloaded and deleted when you want.
- **Every result is checked** against the original, and a [history](docs/commands.md#what-is-checked)
  of each run is kept on your computer.

### If you used it before, from the source

- The interface is now at port **8060**, and no longer at 8040. The browser keeps some choices for each
  address, so it forgets the folder chosen for the archives and the unfinished work on each video.
  They are still there with `--port 8040`. Your files are not affected.
- Snapshots spread evenly begin with the picture, when it starts after the sound. Before, some were
  repeated, with times that were not true.
- Some pictures of a sheet could show a moment later than their label. Make the sheet again if the
  exact time matters.
- `split`, `mux --shortest`, `sheet` and `archive` work with videos whose picture starts late.
