# Inkhall

Inkhall is a free lecture recorder for Mac. It records your class, types it out
on your computer, and lets you click any word to hear that moment.

**[Download Inkhall for Mac](https://github.com/lqoro/Inkhall/releases/latest)**
· [Website](https://inkhall.lqoro.com)

![A lecture in Inkhall: key lines on the left, the full transcript on the right with the current word highlighted](docs/images/inkhall-lecture.png)

## What you need

- A Mac with Apple Silicon (M1 or newer)
- macOS 14 or newer
- 3 GB of free disk space. The speech model is about 555 MB, downloaded once

## Install

1. Open the [latest release](https://github.com/lqoro/Inkhall/releases/latest)
   and download the `.dmg` file.
2. Open it and drag Inkhall to Applications.
3. Open Inkhall and download the speech model when it asks.

The app is signed and notarized by Apple.

## What it does

- **Records your lecture.** Press **Record a lecture**, or ⌘L from any app while
  Inkhall is open. You can change the shortcut or turn it off in Settings.
- **Types it out on your Mac.** After the speech model has downloaded, this works
  without internet.
- **Click a word to hear it.** The audio jumps to that moment.
- **Picks out key lines.** The notes are sentences copied word for word from the
  transcript. Click one to jump to it.
- **Imports recordings.** Add a video or audio file you already have and get the
  same clickable transcript.
- **Sorts lectures by class.** Each class is a normal folder in `~/Lectures`.
- **Pauses when you close the lid.** The mic turns off, and you can continue the
  same lecture later.

![All lectures, sorted into class folders](docs/images/inkhall-classes.png)

Speech recognition makes mistakes, mostly with names and technical words. Check
the audio when a detail matters.

**Before you record:** ask your instructor. Recording laws and school rules
differ by place. See [`TERMS.md`](TERMS.md).

## Privacy

No account, no ads, no analytics. Recordings, transcripts and notes stay on your
computer. Inkhall goes online to download the speech model, to check for updates
once a day (you can turn that off), and when you click a link. Details are in
[`PRIVACY.md`](PRIVACY.md).

## Build it from source

You need an Apple Silicon Mac, Xcode or its command line tools, and
[Homebrew](https://brew.sh).

```bash
git clone https://github.com/lqoro/Inkhall.git
cd Inkhall
brew install cmake python@3.12
python3.12 packaging/macos/build_app.py
```

The first build takes about 15 minutes. It puts `Inkhall.app` and a `.dmg` in
`dist/`. To work on the code without a full build, see
[`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).

## Windows

There is an early [Windows beta](https://github.com/lqoro/Inkhall/releases/tag/v0.1.2-windows-beta).
It is not signed, and it is developed on its own branch, `feat/inkhall-windows`.

## Help

[Report a bug](https://github.com/lqoro/Inkhall/issues/new?template=bug.yml) or
[suggest an idea](https://github.com/lqoro/Inkhall/issues/new?template=feature.yml).
**Settings ▸ Copy diagnostics** gives you system details to paste in, with no
lecture content.

## License

[MIT](LICENSE). The tools and speech model Inkhall uses have their own licenses,
listed in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
