# Working on Inkhall

Inkhall is a small Python server (`lectern/`) with a plain web page (`web/`, no
build step). The Mac app wraps both, plus the speech engine, in one window. The
code folder, data folder and environment variables keep the app's old name,
Lectern, so existing libraries still open.

## Run it from source

A clone does not contain the Parakeet speech engine (`fluidaudiocli`). The
shortest way is to use the one inside the installed Mac app. Install Inkhall
first, quit it, then:

```bash
./install.sh            # Homebrew tools and the Python environment
export LECTERN_FLUIDAUDIO=/Applications/Inkhall.app/Contents/Resources/bin/fluidaudiocli
./Inkhall.command
```

`packaging/macos/build_app.py` also builds the engine from source, into
`build/macos/fluidaudio-<commit>/fluidaudiocli`.

A source copy uses your real `~/Lectures`. To keep test data apart, set
`LECTERN_ROOT` and `LECTERN_SUPPORT` to empty folders before you start it, and
`LECTERN_PORT` if the app is open.
To reuse the speech model you already have, also run
`export LECTERN_MODEL_DIR="$HOME/Library/Application Support/Lectern/models"`.

`./install.sh --menubar` adds a menu bar helper with a global shortcut for the
source copy. Remove it with `.venv/bin/python -m lectern.menubar uninstall`.
`./Inkhall-on-Phone.command` opens Inkhall to your local network and prints a
link with an access key. Treat that link like a password.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests
```

## Build the Mac app

See [`packaging/macos/README.md`](../packaging/macos/README.md).

## Windows

The Windows beta is built from the `feat/inkhall-windows` branch. The speech
model in this branch runs on Apple Silicon only.

## Files

| Path | What it does |
|---|---|
| `lectern/config.py` | every path and setting |
| `lectern/server.py` | Flask API; HTTP Range for audio seeking |
| `lectern/recorder.py`, `capture.py`, `lectern_capture.swift` | recording |
| `lectern/pipeline.py` | runs transcription, archive and notes in order |
| `lectern/transcribe.py`, `models.py` | speech engine, model download, word timestamps |
| `lectern/notes.py`, `anchor.py` | picks key sentences and links them to the audio |
| `lectern/archive.py`, `recovery.py` | AAC archive, its checks, and recovery after a crash |
| `lectern/lectern_menubar.swift` | the Mac app window, menu bar icon and shortcut |

## Things that break quietly

These were measured, and the code depends on them.

- **Do not record with `ffmpeg -f avfoundation`.** Its audio input holds one
  pending buffer and overwrites it if ffmpeg has not read it in time. About 32%
  of samples survived when the server started it in the background. The Swift
  helper writes every buffer and cuts segments by sample count, so a 60 s segment
  is exactly 1,920,044 bytes.
- **Close the segment before the Mac sleeps.** `caffeinate -i` does not stop
  lid-close sleep. The helper hears the lid close, closes the segment, releases
  the mic and exits with code 75. `kill -USR1` on the helper tests this without
  closing the lid.
- **Never rename a lecture or class folder while something writes into it.**
  Moves go through `server._MOVE_LOCK` and `_busy()`. A busy lecture gets a
  `.move-to` file that is applied when it is idle.
- **A lecture's id is its folder name** and never changes when it is moved to a
  class.
- **Originals are not deleted on one check.** The AAC archive must pass a full
  decode, a duration match and a checksum. The WAV files then move to `.trash`
  and are removed on a later start, after the archive passes again.
- **Lecture files are deleted by an explicit list of names**, inside a checked
  folder, never with a recursive delete.
- **AAC, not Opus.** AVFoundation on macOS 26 reports Ogg Opus durations 7.3% too
  long, which breaks the seek bar.
- **Pass `-f ipod` to ffmpeg when encoding.** The output is first named
  `audio.m4a.part`, and ffmpeg cannot guess the format from `.part`.
- **Put `-fflags +bitexact` at the output position**, or the WAV header is 78
  bytes instead of 44.
- **Find microphones by name.** Their numbers shift when an iPhone microphone
  appears.
- **Serve audio with Range support.** Without `206 Partial Content`, seeking and
  click-to-jump stop working.
