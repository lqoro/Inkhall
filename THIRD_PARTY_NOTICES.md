# Third-party software and models

Inkhall itself is released under the MIT License (see `LICENSE`). The Mac app
and the Windows beta bundle the components listed in the first two sections.
When you run Inkhall from source instead, nothing is bundled: you install the
tools yourself (with `install.sh`, Homebrew or pip), and each one stays
under its own licence.

## Included in the Mac app (Inkhall.app)

The Mac app (built with `packaging/macos/build_app.py`) bundles these, unmodified
and built from their official sources. The full licence texts are inside the app
under `Contents/Resources/licenses` (all of them together in
`THIRD_PARTY_LICENSES.txt`), and in the app under **Settings ▸ Legal ▸ Full
licence texts**.

| Component | Version | Licence |
|---|---|---|
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (incl. ggml) | v1.9.1 | MIT |
| [FFmpeg](https://ffmpeg.org) (`ffmpeg`, `ffprobe`) | n8.1.3, built without GPL or non-free parts, as separate programs (not linked into Inkhall) | LGPL-2.1-or-later |
| [Python](https://www.python.org) | 3.12 | PSF License |
| Python packages (table below), frozen with [PyInstaller](https://pyinstaller.org) | | as listed; PyInstaller's bootloader is GPL-2.0 with an exception that allows bundling |
| [PortAudio](https://www.portaudio.com) (inside sounddevice) | | MIT-style |

## Included in the Windows beta (zip)

The Windows beta (built with `packaging/build_windows.py`) bundles these. Licence
texts are in the `licenses` folder and `THIRD_PARTY_LICENSES.txt` next to
`Inkhall.bat`, and in the app under **Settings ▸ Legal**.

| Component | Version | Licence |
|---|---|---|
| [Python](https://www.python.org) embeddable package | 3.12.10 | PSF License |
| Python packages (table below) | | as listed |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (`sherpa-onnx`, `sherpa-onnx-core` wheels; runs the speech model) | 2.0.4 | Apache-2.0 |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) (`onnxruntime.dll`, inside sherpa-onnx-core) | 1.28.2 | MIT |
| [FFmpeg](https://ffmpeg.org) LGPL shared build by [BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds) | n8.1.4-18-g22b33bc196 | LGPL-2.1-or-later |

### FFmpeg source code

FFmpeg is LGPL software, and its complete source is available for exactly the
versions Inkhall ships:

- **Mac app:** tag `n8.1.3`, <https://github.com/FFmpeg/FFmpeg/tree/n8.1.3>,
  configured as in `packaging/macos/build_app.py`.
- **Windows beta:** BtbN's `lgpl-shared` build of commit `22b33bc196`
  (n8.1.4-18-g22b33bc196),
  <https://github.com/FFmpeg/FFmpeg/tree/22b33bc19642b4bb46470fb06dd78706c07d8eb9>.
  The scripts that built it, which pin the libraries it includes, are
  <https://github.com/BtbN/FFmpeg-Builds/tree/572b5a81cf03f3b5cee8763e21d8bac1201edf0b>
  (release `autobuild-2026-12-13-12-49`).

A copy of the FFmpeg source is attached to every Inkhall release that bundles
it. Inkhall runs FFmpeg as separate programs, so you can replace them with your
own build.

The speech model is never bundled. It is downloaded only when you ask.

### Parakeet speech model (downloaded on demand)

Inkhall uses one speech model:
[NVIDIA Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3),
licensed **CC-BY-4.0** (Copyright NVIDIA Corporation). Outside the Mac app,
Inkhall downloads the int8 ONNX conversion made by the
[sherpa-onnx project](https://github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models)
(`sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8`, the same weights quantised to
8 bits, under the same CC-BY-4.0 licence) when you press Download. It is not
part of the zip.

## Installed separately (not distributed with Inkhall)

| Component | Used for | Licence |
|---|---|---|
| [FFmpeg](https://ffmpeg.org) (Homebrew build) | reading imported files, audio encode/decode | GPL-3.0-or-later as built by Homebrew (FFmpeg itself is LGPL-2.1-or-later with optional GPL parts) |

## Python packages (installed with pip from `requirements.txt`)

| Package | Licence |
|---|---|
| Flask, Werkzeug, Jinja2, itsdangerous, click, MarkupSafe | BSD-3-Clause |
| blinker | MIT |
| Waitress | Zope Public License 2.1 |
| sounddevice (bundles PortAudio on macOS and Windows) | MIT (PortAudio: MIT-style) |
| NumPy | BSD-3-Clause (bundled libraries have their own permissive licences) |
| psutil | BSD-3-Clause |
| cffi, pycparser (used by sounddevice) | MIT, BSD-3-Clause |
| sherpa-onnx, sherpa-onnx-core (speech engine; includes ONNX Runtime) | Apache-2.0 (ONNX Runtime: MIT) |

## Apple frameworks

The macOS microphone helper and menu bar helper are compiled on your Mac from
source in this repository and use Apple's system frameworks (AVFoundation,
AppKit, Carbon, IOKit) under Apple's terms for macOS.

## Trademarks

Apple, Mac and macOS are trademarks of Apple Inc. Windows is a trademark of
Microsoft Corporation. NVIDIA and Parakeet are trademarks of NVIDIA Corporation,
and "FFmpeg" is associated with the FFmpeg project. Inkhall is
an independent project and is not affiliated with or endorsed by any of them, or
by any school or university.

Licence details were checked on 2026-12-13. If you spot an error, please
[open an issue](https://github.com/lqoro/Inkhall/issues/new?template=bug.yml).
