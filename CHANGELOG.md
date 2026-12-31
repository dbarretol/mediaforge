# Changelog

What changes for the people who use mediaforge. Versions follow
[Semantic Versioning](https://semver.org); before 1.0, a new minor version can change how something
works.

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
