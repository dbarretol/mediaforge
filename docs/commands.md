# Commands

Everything that `mediaforge` does from the command line, with all its options. The
[README](../README.md) has the overview and how to install it.

- [mux](#mux-put-an-audio-track-into-a-video): put an audio track into a video
- [split](#split-cut-a-video-into-parts): cut a video into parts
- [sheet and snapshots](#sheet-and-snapshots): contact sheets and single pictures
- [Many files at once](#many-files-at-once)
- [What is checked](#what-is-checked): how you know that a result is right
- [transcribe](#transcribe-speech-to-markdown): speech to Markdown and subtitles
- [stems](#stems-separate-the-voice-of-a-song-from-its-music): separate the voice of a song from its music
- [remix](#remix-join-the-parts-of-a-song-again): join its parts again, each as loud as you want
- [cutout](#cutout-remove-the-background-of-pictures): remove the background of pictures
- [speak](#speak-read-a-text-aloud): read a text aloud
- [dialogue](#dialogue-a-conversation-with-two-voices): a conversation with two voices
- [archive and lookup](#archive-and-lookup-keep-the-essence-of-a-heavy-video): keep the essence of
  a heavy video, and recognise it later
- [ui](#ui-open-the-interface): open the interface in the browser

`uv run mediaforge COMMAND --help` lists the options of each one. If you
[installed](../README.md#get-started) it, leave `uv run` out: `mediaforge COMMAND`.

*Since 0.4.0* means that 0.4.0 is the first version that has it. Commands that do not say it were already in
0.2.0, the first release. *Experimental* is for what often comes out wrong: try it, and look at the result before you
count on it. `mediaforge --version` says which one you have.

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
uv run mediaforge split talk.mkv --at 00:10:00 --at 00:20:00   # talk_part01.mkv, 02 and 03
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

If the picture starts after the sound, the first part keeps the sound that comes before it, and the
first point must be later than the start of the picture.

`--overwrite` replaces parts that exist, and `-o` (`--output-dir`) chooses their folder.

## sheet and snapshots

```bash
uv run mediaforge sheet talk.mkv                       # talk_sheet.jpg, 5x4 pictures
uv run mediaforge sheet C:\Videos --columns 6 --rows 5  # one sheet for each video in the folder
uv run mediaforge snapshots talk.mkv --count 10        # talk_snapshots/, at full size
uv run mediaforge snapshots talk.mkv --every 5:00
uv run mediaforge snapshots talk.mkv --at 12:30 --at 47:05
uv run mediaforge snapshots talk.mkv --every 5:00 --zip  # talk_snapshots.zip, one file
```

`--width` sets the width of each picture of a sheet, and `--quality` that of the JPEG files.

In a sheet, each picture is the keyframe just before its moment, which is much faster to read, and
its label says the time it really shows. Where the keyframes are too far apart, it is the exact one.
Snapshots are always exact. If the picture starts after the sound, `--count` and `--every` begin with
it.

With `--zip`, each video gives one ZIP file and no loose pictures. Inside, they are in a folder with
the name of the video. It is easier to move or share, but not smaller: JPEG files do not compress.

If some pictures of a sheet cannot be read, as in a video that was cut short, the sheet is kept with
those places empty, and a warning says how many are missing.

## Many files at once

`sheet`, `snapshots`, `transcribe`, `stems`, `remix`, `cutout`, `speak`, `dialogue`, `archive` and `lookup` take any
number of files and folders:

```bash
uv run mediaforge sheet C:\Videos -r                 # with the folders inside it
uv run mediaforge sheet C:\Videos -r -o C:\Sheets    # the same folders are made there
```

- One that fails does not stop the rest. The exit code is 0 only if every result is complete.
- Results go beside each file, or in the folder that `-o` (`--output-dir`) names. Archives have
  their own folder.
- `-r` (`--recursive`) skips hidden folders and the archives that `archive` makes.
- On Windows, the computer does not go to sleep while a job runs. The screen can turn off, and
  closing the lid still does what you have set.

## What is checked

`mux`, `split` and `archive` read the result again and compare it with the original, packet by
packet, without trusting what they had planned. `transcribe` looks for speech again, and for its
text, and `sheet` and `snapshots` compare a few pictures with the video:

```text
Written: 3 parts in C:\Videos
Checked: all 219771 pictures, identical; all 171696 packets of sound, identical; sound in step with the picture.
```

| Command | What it compares |
|---|---|
| `split` | That the parts, together, have every picture and all the sound, and in step |
| `mux` | The picture, the new audio, where it starts, and where the result ends |
| `archive` | That the summary, the sheet and the fingerprint cover the picture from start to end |
| `sheet`, `snapshots` | That the pictures cover the video from start to end, and that the first, the middle and the last one, read again, are of the moment that they say |
| `stems` | That the parts last as the song, which ones are silent, and that together they make the song. Not whether each sound is in its file |
| `remix` | That the mix lasts as its parts, and that it has each one with the volume that you asked |
| `cutout` | That it has the size of the picture, that the subject has its colours (or almost, in a WebP), and that something was found, but not everything |
| `speak`, `dialogue` | That it is not silent, that it lasts what so many words usually take, and that it has no long silences. With `--listen`, that every part of the text is heard |
| `transcribe` | That the sound was read to its end, that there is no speech without text, and that every word reached the files |

- If something does not match, a line starts with `Warning:`, the exit code is 1, and the result is
  kept for you to look at. Look at it before you delete an original.
- "Stored in another way" means that there are as many packets, but that their content was not
  compared: some containers write them differently.
- What is re-encoded (`--exact`, `--encode-audio`) is counted or measured, but not compared by eye.
- An hour of video takes about 15 seconds more, and `transcribe` about 30 on top of that. `sheet` and
  `snapshots` take a few seconds more for each video.
- `transcribe` warns of 3 seconds or more of speech without a word, and says when. It can also be
  music or noise. It does not notice wrong words, nor a voice so faint that it is not taken for one.
- Something unusual in the original, such as a picture that starts after the sound, is said too.

Each run of these commands is written down in `%LOCALAPPDATA%\mediaforge\history.jsonl`, on this
computer only: the date, the version, the names of the files without their folders, the options, what
was checked, and any warning or error. If you notice a problem later, it says what happened. It does
not grow without limit, and you can delete it at any time.

## transcribe: speech to Markdown

```bash
uv run mediaforge transcribe talk.mp4                       # writes talk_transcript.md and .json
uv run mediaforge transcribe talk.mp4 --srt                 # and the subtitles, talk.srt
uv run mediaforge transcribe meeting.m4a --speakers 4       # says who speaks
uv run mediaforge transcribe meeting.m4a --speakers auto    # guesses how many people there are
uv run mediaforge transcribe call.m4a --model cohere        # with the other model
```

It takes audio or video, in English or Spanish, and finds the language by itself. The audio never
leaves your computer: the network is only used to download the models, the first time.

```mermaid
flowchart LR
    file["Video or audio"] --> sound["Read the<br/>audio track"]
    sound --> speech["Find the speech<br/>Silero VAD"]
    speech --> words["Turn it into words<br/>Parakeet or Cohere 2"]
    words --> ask{"--speakers?"}
    ask -- no --> text["_transcript.md and .json<br/>.srt with --srt"]
    ask -- yes --> who["Tell the voices apart<br/>pyannote + TitaNet"]
    who --> text
```

- `==Marked words==` are the ones that Parakeet was least sure of. They help you review, but most
  mistakes are not marked: listen again to anything that matters.
- `--speakers auto` is *experimental*. It is good with clear recordings, such as online meetings, and often wrong with
  others. If it is, give the number.
- With Parakeet, in talks in Spanish, now and then a sentence can come out in English. Most are
  detected and done again, not all.
- `--track` chooses the audio track when there are several.

### Read and correct a transcript

`talk_transcript.json` has the time of each word. With it, the page shows the transcript beside the
recording: in **Transcribe**, press **Open the transcript**.

- The word that is heard is lit up. Click on a word to go there.
- **Correct** changes the text of a paragraph, and so does the `E` key with the one that is heard. A
  new line starts another paragraph. The times of the words that you do not touch stay.
- The list above each paragraph says who speaks. **Add a person…** asks for the name, and can give
  them everything that has no speaker yet: with one person, that is the whole transcript.
- **Paragraphs** makes them all shorter or longer, about 15 seconds at first. It divides everything
  again, also what you split by hand, but never mixes two people.
- Double-click a word, or select several, to split the paragraph there, to join it to the one above
  or to say whose those words are.
- Each change is saved by itself in the three files, and can be undone. What the model wrote is kept
  in the JSON file: **Go back to what the model wrote** brings it back.

Keep the JSON file beside the Markdown, and correct the text in the page. If you edit the Markdown
or the subtitles with another program, the page says so, and asks before it replaces them.

`--overwrite` never replaces a transcript that was corrected. Move or delete its JSON file first.

Transcripts from earlier versions have no JSON file. They can be opened and corrected too, but only
the paragraph is followed, and the corrections do not reach the subtitles.

### Which model to choose

| Your recording | `--model` |
|---|---|
| Mixes English and Spanish, or you are not sure | `parakeet`, the usual one |
| You want the doubtful words marked | `parakeet` |
| All in English | `cohere` |
| All in Spanish | `parakeet`: they are about even, and it takes less space |

Wrong words in recordings with a transcript written by people. Less is better:

| Recording | Parakeet | Cohere 2 |
|---|---|---|
| Radio in Spanish, 26 minutes | 7.4 % | 7.6 % |
| Meeting in English, 17 minutes, with people talking at once | 21.6 % | 16.2 % |
| Languages that alternate, 8 minutes | 16.8 % | 15.6 % |

- Where languages are mixed, Cohere 2 can leave whole sentences out without a sign. mediaforge
  looks for speech without words and listens to it again. That recovers most of it, not all.
- Cohere 2 does not say which words are doubtful, so none is marked. The transcript says so.
- Cohere 2 uses the graphics card through Vulkan. Without a suitable one it uses the processor, and
  takes about twice as long.
- `archive --transcript` always uses Parakeet.

| Model | Used for | Download | License |
|---|---|---|---|
| [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), by NVIDIA | Text | 660 MB | CC BY 4.0 |
| [Cohere Transcribe 2](https://huggingface.co/CohereLabs/cohere-transcribe-2.0), by Cohere | Text, with `--model cohere` | 1405 MB | Apache 2.0 |
| [Silero VAD](https://github.com/snakers4/silero-vad) | Finding speech | 2 MB | MIT |
| [pyannote segmentation 3.0](https://huggingface.co/pyannote/segmentation-3.0) | `--speakers` | 6 MB | MIT |
| [TitaNet small](https://catalog.ngc.nvidia.com/orgs/nvidia/teams/nemo/models/titanet_small), by NVIDIA | `--speakers` | 40 MB | Apache 2.0 |

They are kept in `%LOCALAPPDATA%\mediaforge\models`, or in the folder that `MEDIAFORGE_MODELS` names.

### models: download them when you need them, and free the space after

```bash
uv run mediaforge models                        # which ones are here, and the space they take
uv run mediaforge models check                  # can they all still be downloaded?
uv run mediaforge models download               # now, instead of at the first transcript
uv run mediaforge models download --speakers    # with the ones that tell speakers apart
uv run mediaforge models download --model cohere
uv run mediaforge models download --model birefnet   # or rmbg, for cutout
uv run mediaforge models download --model demucs     # for stems
uv run mediaforge models download --model kokoro     # or piper, for speak. Also --voice woman
uv run mediaforge models remove --model cohere  # deletes only that one, after asking
uv run mediaforge models remove                 # deletes them all, after asking
```

- `remove` does not use the Recycle Bin, so the space is free at once. `--yes` (`-y`) does not ask.
- It only deletes the files of the models, not others that may be in that folder.
- They can be deleted at any time, except while something is being transcribed, archived, separated, cut out,
  read aloud or downloaded.
- The next time, each tool downloads again what it needs. In Transcribe, Separate, Cutout and Speak, the interface shows
  which ones are here, with a button to download or delete each one.

#### Where they come from, and whether they are still there

[`models.toml`](../src/mediaforge/models.toml) lists every model: what it is for, who made it, its
license, where it is downloaded from, its exact version, and the size and SHA-256 of each file. The
application reads that same file.

They belong to other people, who could take them down one day. `models check` (*since 0.3.0*) asks Hugging Face about
all of them, in a few seconds and without downloading them:

| It says | What it means |
|---|---|
| `can be downloaded` | It is there, and is the same file |
| `CANNOT BE DOWNLOADED` | It was taken down, or is private now |
| `HAS CHANGED` | There is another file in its place. mediaforge would not accept it |
| `not known` | No answer, for example without a connection. Try again later |

- If you have a model that is gone, **do not delete it**, and keep a copy of its folder. To use it
  again, put the folder back in that of the models.
- The exit code is 0 only if all can be downloaded.
- `mediaforge models` says when the last check was, and when it is time to repeat it: after 30 days. It
  never asks by itself. `models remove` warns before deleting one that was gone in the last check.

## stems: separate the voice of a song from its music

*Since 0.4.0.*

```bash
uv run mediaforge stems song.m4a                  # writes song_vocals.wav and song_instrumental.wav
uv run mediaforge stems song.mp4 --format m4a     # from a video, and several times smaller
uv run mediaforge stems C:\Music -r -o C:\Parts   # every song, with the folders inside
uv run mediaforge stems song.m4a --keep-both      # again, as song_vocals_2.wav and song_instrumental_2.wav
```

It takes audio or video. `vocals` has who sings, and `instrumental` all the rest. Both are as long as
the original, so the music can go back in a video with `mux`. The song never leaves your computer: the
network is only used to download the model, the first time.

With `--parts instruments`, each instrument has its file too. It takes almost the same time, as the model always finds
them all:

```bash
uv run mediaforge stems song.m4a --parts instruments --format flac
```

| File | What it has |
|---|---|
| `song_vocals` | Who sings, with the choirs |
| `song_instrumental` | The music without the voice: it is the sum of the files below |
| `song_drums`, `song_bass`, `song_guitar` | That instrument |
| `song_piano` | The piano. *Experimental*, and **the least reliable**: it often has bits of others, or lacks notes |
| `song_other` | All the rest together: trumpets, violins, synthesizers… They cannot be told apart |

If nobody sings, use `--parts no-voice` (*since 0.5.0*). The model can take a violin or a flute for a voice, and even change its
mind in the middle of the song, so that half of the melody is in `vocals` and half in `other`:

```bash
uv run mediaforge stems song.m4a --parts no-voice
```

It writes five files: `song_rest`, with that melody and all that would be in `other`, and the same drums, bass,
guitar and piano. Without a singer there is no voice to take out, so the whole music is the song itself.

- **The separation is not perfect.** A little of one part can be heard in another, above all choirs and
  effects. Listen to the result.
- The voice comes out with the effects it has in the song, such as echo or a voice recorded twice. They are
  more noticeable alone than with the music.
- It is for songs. With someone who speaks over a song with lyrics, the singer and the speaker both go to
  `vocals`.
- `--format` is `wav`, `flac`, which loses nothing either and takes less, or `m4a`, which loses a little.
- The results are in stereo, at 44,100 Hz and, in WAV and FLAC, with 16 bits. A note says when the
  original had more.
- If a part would be distorted, all are made quieter by the same amount, and a note says it.
- `--track` chooses the audio track when there are several.
- If there are results in the same format, `--overwrite` replaces them, and `--keep-both` gives a number to the
  new ones. The interface asks which, and shows the earlier ones when you open the song. The ways of
  separating share some files, so doing one after the other asks for this too.
- In a folder, the parts of a song that is beside them are skipped, as they are results.
- A warning says when a part is almost silent, as the voice of a song without singer.
  With `--parts instruments` it is only mentioned, since few songs have them all.
- In WAV, 4 minutes take about 85 MB in two files, and 290 MB in seven. FLAC takes half or less.

A song of 2:47 took 68 seconds on an Intel i5-1135G7, without a graphics card, and about 1.4 GB of
memory; by instrument, 76 seconds. The model is [HTDemucs 6s](https://github.com/adefossez/demucs), by Meta, 110 MB, in the
[version](https://huggingface.co/Ryan5453/unblend) for ONNX of Ryan5453.

**Its license is not clear.** The code of HTDemucs is MIT, but its authors declare no license for the model
itself, which learnt from songs that are not public. mediaforge says it before downloading it. Bear it in
mind before using it for more than yourself.

## remix: join the parts of a song again

*Since 0.5.0.*

```bash
uv run mediaforge remix song.m4a --without guitar                      # to play it yourself: song_mix.wav
uv run mediaforge remix song.m4a --volume vocals=30 --volume bass=150  # the voice low, and more bass
uv run mediaforge remix song.m4a --without vocals -o C:\Parts          # with the parts in another folder
```

It uses the files that `stems` left, without the model, so it takes seconds. On the page, it is in Separate:
choose **All at once, as a mixer**, and hear each change while the song plays.

- The parts are `vocals` and `instrumental`. After `stems --parts instruments`, they are also `drums`, `bass`,
  `guitar`, `piano` and `other`. After `--parts no-voice`, they are `rest`, `drums`, `bass`, `guitar` and `piano`.
- `--without` leaves a part out, and `--volume` says how loud it is: 100 is as in the song, and 200, twice as much,
  is the most. Both can be repeated. The parts that you do not name stay as in the song.
- `instrumental` is the sum of the instruments, so give its volume, or that of some of them, but not both.
- If there are several results of a song, the last one is used. On the page, you choose which.
- The mix goes beside the parts. Later ones are `song_mix_2.wav` and so on: `--overwrite` replaces the first
  one instead. In a folder, the mixes are skipped, as the parts are.
- `--format` is `wav`, `flac` or `m4a`, as in `stems`.
- If the mix would be distorted, all of it is made quieter, and a note says how much.
- A part that is left out can still be heard a little, as the separation is not perfect.
- To put the mix in the video that it came from, use `mux`.

## cutout: remove the background of pictures

*Since 0.3.0.*

```bash
uv run mediaforge cutout photo.jpg                    # writes photo_cutout_rmbg.png, transparent
uv run mediaforge cutout C:\Pictures -o C:\Cutouts  # every picture in the folder
uv run mediaforge cutout photo.jpg --model birefnet   # if the first is not enough
uv run mediaforge cutout photo.jpg --format webp      # writes photo_cutout_rmbg.webp, much smaller
```

The result is a PNG of the same size, or a WebP with `--format webp`. The subject
keeps its colours, and its edge loses the colour of the old background, so that it can be put on
another one. The pictures never leave your computer: the network is only used to download the model,
the first time.

- **Glass, smoke, fire and other transparent things often come out wrong.** When much of the subject
  is half transparent, a warning says so. Not all of them are noticed: look at the result.
- A PNG loses nothing, so it takes more than the JPEG that it comes from: about twice, in 14 photos. A
  WebP took a third of that JPEG. It is of quality 90, so it loses a little of the colours, but nothing
  of the transparency. Some older programs do not open it, and it cannot pass 16,383 pixels on a side.
- **When things of the background stay**, open the picture on the page and draw around what you want to keep,
  with a little room around it. The model looks at the original again, but only there, and the rest goes. It
  is not for every picture: in simple ones, it made some better and some worse. It does not bring back
  what the model leaves out inside. The command line cannot do it.
- It reads JPEG, PNG, WebP, AVIF, BMP, GIF and TIFF. HEIC pictures have to be saved as JPEG first.
- What was transparent already stays so. Of a file with several pictures, only the first is used.
- The date, the camera and the place that a photo can have inside are not copied to the result.
- The name says the model. If there is a cutout with that name already, the new one gets a number, such
  as `photo_cutout_rmbg_2.png`. With `--overwrite`, it replaces the one without a number.
- In a folder, the cutouts are skipped, as they are results.
- `--processor` does not use the graphics card. Only BiRefNet uses it.

| | `--model rmbg`, the usual one | `--model birefnet` |
|---|---|---|
| Error at the edge, in 24 photos | 0.090 | 0.082 |
| The same, in 4 of glass and fire | 0.28 | 0.25 |
| Each picture, on an Intel i5-1135G7 | 1.5 s | 3 s with its graphics card, 9 s without |
| Memory | Up to 2 GB | Up to 7 GB |
| Model | [RMBG 1.4](https://huggingface.co/briaai/RMBG-1.4), by BRIA AI, 176 MB | [BiRefNet lite](https://huggingface.co/ZhengPeng7/BiRefNet_lite), 224 MB |
| License | **Non-commercial use only** | MIT |

The error goes from 0 to 1, and less is better. It compares the edge with one cut out by hand, in
photos of [AIM-500](https://github.com/JizhiziLi/AIM). With so few, the two models are about even.
Start with RMBG and, if hair or a fine edge comes out wrong, try BiRefNet. For commercial work, use
only BiRefNet.

BiRefNet runs on [OpenVINO](https://docs.openvino.ai), which uses the graphics card of Intel
computers. A card can give a wrong result without any error, so the first picture is done on the
processor too, and the card is only used if both agree. That first time takes about a minute, and
almost all the memory of a computer with 16 GB: close what you do not need. It is done again when
OpenVINO changes. What is prepared for the card takes 290 MB more, beside the model.

## speak: read a text aloud

*Since 0.3.0.*

In Spanish, with the voice of a man or of a woman and a Latin American pronunciation. It is
[installed apart](../README.md#to-read-texts-aloud).

```bash
uv run mediaforge speak notes.txt                       # writes notes_speech_piper.wav
uv run mediaforge speak notes.md --model kokoro         # slower, more natural
uv run mediaforge speak notes.txt --voice woman         # writes notes_speech_piper_woman.wav
uv run mediaforge speak C:\Texts -o C:\Audio             # every .txt and .md in the folder
uv run mediaforge speak --text "Hola a todos."          # writes speech_piper.wav
uv run mediaforge speak notes.txt --say "OTI=oficina de tecnología" --overwrite
```

| Option | What it does |
|---|---|
| `--text TEXT` | Read this instead of a file. The result goes to the current folder, or to that of `-o` |
| `--model piper\|kokoro` | Which model. See below |
| `--voice man\|woman` | Whose voice, with both models. By default, `man` |
| `--say WORD=SOUND` | How to say a word. It can be repeated |
| `--format wav\|m4a` | `m4a` takes several times less space. By default, `wav` |
| `--listen` | Transcribe the result, to find words that are missing. Slower, and it downloads the usual model of `transcribe` (660 MB) |
| `--yes` | Do not ask about long texts |
| `--overwrite` | Replace the result if it exists |

### Which voice to choose

Measured on a laptop without a graphics card for this (Intel i5-1135G7), with a text of a minute and
a half:

| | Piper, the usual one | Kokoro |
|---|---|---|
| Work for each minute of sound | 3 seconds | 30 seconds |
| Most memory | 380 MB | 920 MB |
| Download | 63 MB for the man, 77 MB for the woman | 327 MB, with both |
| How it sounds | Clear, with a light accent of Spain | Clear, more neutral and natural |
| Model | `es_ES-davefx-medium` and `es_ES-sharvard-medium`, of [Piper](https://huggingface.co/rhasspy/piper-voices) | [Kokoro 82M](https://huggingface.co/hexgrad/Kokoro-82M), voices `em_alex` and `if_sara` |
| License | MIT. The man is from recordings in CC0, and the woman from the [Sharvard Corpus](https://datashare.ed.ac.uk/handle/10283/574), in CC BY 3.0 | Apache 2.0 |

Start with Piper, and try Kokoro if it does not convince you. The results have different names, so
both stay.

### The text

- **For more than 2 minutes**, some 370 words, it asks first and says how long it may take. `--yes`
  (`-y`) does not ask. Nothing is ever cut. The voices were listened to with texts of up to a minute
  and a half: listen to the longer ones.
- An empty line separates two paragraphs, and is heard as a pause. So is each point of a list. The marks
  of Markdown are not read, and its tables are read row by row.
- **Figures are said in words:** dates, times, percentages, prices and numbers, with `1.250` and
  `1,250` as the same number. Also fractions, ordinals such as `3.er`, ranges such as `10-15`, versions,
  and telephones, figure by figure if they are written in groups, as in `55 1234 5678`. The figures of a
  name, such as F10, are left for the voice.
- **`$` alone is read as “dólares”**, and it says so. For pesos, write `MX$500`, `$500 MXN` or `$500 pesos`.
  For soles, `S/ 50`, `S/. 50` or `50 PEN`, with the `s` in capitals or not.
- **Decimals of a price are cents,** in every currency: `S/ 12.50` is “doce soles con cincuenta céntimos”, and
  `S/ 0.50` “cincuenta céntimos”.
- **Words that it says wrong** can be written as they sound, with `--say` or, for always, in
  `%LOCALAPPDATA%\mediaforge\pronunciations.txt`, one in each line:

  ```text
  # Word = how it is said
  OTI = oficina de tecnología
  Wi-Fi = uaifai
  ```

  Some usual ones, such as “software”, “marketing” and “Oaxaca”, are already there.
- **`--listen`** can say that a part was not heard when it was, if the text repeats whole paragraphs.

### On the page

Open a text, or press **Write or paste a text**. What you type is kept in your browser until you press
**Forget them**, and the file that you opened is never changed.

- The result goes beside the file or, if you typed the text, to `Music\mediaforge-speech` in your user
  folder. You can choose another.
- A new result does not replace an earlier one: it gets a number, such as `speech_piper_2.wav`.
- **Words that it says wrong** changes the same list, `pronunciations.txt`, and **What the voice reads**
  shows the text after the figures and that list.
- **Look for missing words** is the same as `--listen`.
- **Save also as M4A**, beside a result in WAV, makes a smaller copy without making the speech again.

The voice was made by a computer: say so when someone could take it for a person.

## dialogue: a conversation with two voices

*Since 0.3.0.*

A man and a woman, in Spanish, in a single file. It uses the models of
[speak](#speak-read-a-text-aloud), and it is installed in the same way.

```text
=== Luis ===
Hola. ¿Cómo va el viaje?

=== Ana ===
¡Muy bien! Ya tengo los boletos.
Me falta comprar lo siguiente: pan, huevos y café.
```

```bash
uv run mediaforge dialogue script.txt                   # writes script_dialogue_piper.wav
uv run mediaforge dialogue script.txt --model kokoro    # slower, more natural
uv run mediaforge dialogue script.txt --woman Ana       # Ana has the voice of the woman
uv run mediaforge dialogue script.txt --pause 0.8       # a slower conversation
```

| Option | What it does |
|---|---|
| `--model piper\|kokoro` | Which model, for both voices. By default, `piper` |
| `--woman NAME` | Who has the voice of the woman. By default, `2` or, with names, the second one to speak |
| `--pause SECONDS` | Between one turn and the next, from 0 to 2. By default, 0.5 |
| `--say`, `--format`, `--listen`, `--yes`, `--overwrite` | As in `speak` |

- **Above each turn goes who speaks**, between three or more `=`: a name, or `=== 1 ===` for the man and
  `=== 2 ===` for the woman.
- **There is a shorter way:** `Ana: Hola.`, `1: Hola.` or `2: Hola.`, at the start of a line, with names of up to three
  words. A line that begins with something like `Lo siguiente: …` is then taken for a speaker. With a
  single `=== Ana ===` in the script, only those count.
- With names, it says which voice each one got, as it does not guess it from the name.
- There are two voices. With more speakers, it stops and names them.
- **Both voices are made equally loud.** Without that, in Kokoro the woman is much louder.
- Each turn is made apart, so it sounds as a dialogue that is read: nobody interrupts or laughs.
- Figures, the words that it says wrong and long texts work as in `speak`.

### A conversation on the page

Open a text, or press **Write or paste a text**, and choose **Conversation**.

![Five turns of a conversation, each one with its voice, and four results to listen to](images/dialogue.png)

- **The button with the voice** of each turn changes it. The arrows move the turn, and **Listen** plays
  only that one, without writing anything.
- `Enter` adds the next turn, with the other voice, and `Shift+Enter` starts a new line.
- **Write or paste as text** shows the whole conversation as a script, the same that the command takes, to
  write it or paste one. **Show the turns** goes back. Both are the same conversation: what you change in one is in the
  other. The text of a file that is a script becomes turns by itself.
- If the voices are the wrong way round, press **Swap the voices**.
- **Save also as M4A**, beside a result in WAV, makes a smaller copy of the whole conversation.
- The last turns made are kept in memory until you close mediaforge, so changing one makes only that one again.
- The turns are kept in your browser, apart from the text for one voice, until you press **Forget them**.

## archive and lookup: keep the essence of a heavy video

```bash
uv run mediaforge archive talk.mkv                 # its own folder, in Videos\mediaforge-archive
uv run mediaforge archive talk.mkv --transcript    # with what is said (slow)
uv run mediaforge archive C:\Videos --delete       # then asks whether to delete the originals
uv run mediaforge lookup downloaded.mp4            # was this one archived already?
```

Each video gets a folder, usually of 1 to 5 MB, with:

| File | What it is |
|---|---|
| `summary.mp4` | One minute: 24 clips spread evenly over the video, with sound, up to 640 pixels |
| `thumbnail.jpg`, `sheet.jpg` | One picture, and a contact sheet |
| `ffprobe.json` | All the technical facts |
| `fingerprint.npz` | How it looks and sounds, to recognise it later |
| `archive.json` | Name, size, dates, and the SHA-256 of the original and of each file here |
| `transcript.md` | Only with `--transcript` |

If the picture starts after the sound, the summary and the pictures start with the picture.

**These do not replace the video:** it cannot be rebuilt from them.

```mermaid
flowchart TD
    video["Heavy video"] --> same{"The same file is<br/>archived already?"}
    same -- yes --> kept["Keep that archive"]
    same -- no --> make["Fingerprint, summary, pictures and facts"]
    make --> check["Check every file of the archive"]
    check --> done["Archive ready.<br/>Says if it looks like another one"]
    done --> ask{"--delete, and you say yes?"}
    kept --> ask
    ask -- no --> stay["The original stays"]
    ask -- yes --> again["Check the archive again"]
    again --> bin["Original to the Recycle Bin"]
```

- `lookup` answers "the same file", "the same video, in another file" (picture and sound agree), or
  "possibly the same video" (only one of them does). `archive` also says it when a video looks like
  another one already there.
- It recognises copies with another size, quality or format, or without the start. It may not
  recognise videos that are mirrored, cropped or played at another speed.
- `--delete` checks each archive again, shows the list and asks. The originals go to the Recycle Bin,
  so the space is only free once you empty it. If one does not fit there, Windows asks before
  deleting it for good.
- An hour of video at 1080p and 60 fps takes a few minutes.
- `--archive-dir`, or the variable `MEDIAFORGE_ARCHIVE`, chooses another folder.

## ui: open the interface

```bash
uv run mediaforge ui                 # opens the browser
uv run mediaforge ui talk.mkv        # with a video, a recording, a picture or a text open
```

`--port` changes the port of the local server, which is 8060, and `--no-browser` does not open the
page. In a clone of the repository, the interface has to be built once before, with
`uv run python scripts/start.py`. The installed version has it already.
