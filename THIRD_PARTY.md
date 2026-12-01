# Third-party software

Read Aloud's own code is MIT licensed ([LICENSE](LICENSE)). It bundles no third-party code. `read-aloud-setup` downloads the items below onto your machine, into `~/.local/share/read-aloud`, at the exact versions and hashes in [`requirements.lock`](requirements.lock). They run as separate libraries under their own licences.

## Voice model

| Item | Licence | Source |
|---|---|---|
| Kokoro-82M v1.0 (ONNX export `kokoro-v1.0.onnx`, `voices-v1.0.bin`) | Apache-2.0 | [hexgrad/Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M), files from [kokoro-onnx releases](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1), SHA-256 checked |

## Python packages

| Package | Version | Licence |
|---|---|---|
| kokoro-onnx | 0.6.1 | MIT |
| onnxruntime | 1.32.0 | MIT |
| phonemizer | 3.6.0 | GPL-3.0-or-later |
| espeakng-loader | 0.2.4 | none declared by the package; it ships espeak-ng (GPL-3.0-or-later) |
| numpy | 2.5.4 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| soundfile | 0.14.0 | BSD-3-Clause |
| trafilatura | 2.3.1 | Apache-2.0 |
| courlan | 1.4.0 | Apache-2.0 |
| htmldate | 1.11.0 | Apache-2.0 |
| justext | 3.0.2 | BSD-2-Clause |
| lxml | 6.1.3 | BSD-3-Clause |
| lxml-html-clean | 0.4.6 | BSD-3-Clause |
| beautifulsoup4 | 4.15.0 | MIT |
| soupsieve | 4.1 | MIT |
| python-docx | 1.2.0 | MIT |
| attrs | 26.1.0 | MIT |
| babel | 2.18.0 | BSD-3-Clause |
| certifi | 2026.10.23 | MPL-2.0 |
| cffi | 2.1.1 | MIT-0 |
| charset-normalizer | 3.5.2 | MIT |
| cloudpickle | 3.1.2 | BSD-3-Clause |
| dateparser | 1.5.0 | BSD-3-Clause |
| dlinfo | 2.0.0 | MIT |
| flatbuffers | 25.12.19 | Apache-2.0 |
| joblib | 1.6.0 | BSD-3-Clause |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause |
| protobuf | 7.36.2 | BSD-3-Clause |
| pycparser | 3.12 | BSD-3-Clause |
| python-dateutil | 4.0.0 | BSD-3-Clause |
| pytz | 2026.6 | MIT |
| regex | 2026.11.9 | Apache-2.0 AND CNRI-Python |
| tld | 0.13.2 | MPL-1.1 OR GPL-2.0-only OR LGPL-2.1-or-later |
| typing-extensions | 4.16.0 | PSF-2.0 |
| tzdata | 2026.6 | Apache-2.0 |
| tzlocal | 5.4.5 | MIT |
| urllib3 | 2.8.0 | MIT |

## System packages (installed by you with pacman)

mpv (GPL-2.0-or-later), wl-clipboard (GPL-3.0), poppler (GPL-2.0), libnotify (LGPL-2.1), uv (MIT/Apache-2.0), curl (curl), python-gobject (LGPL-2.1), gtk4 (LGPL-2.1).
