# Nodecode Cyber v1 for LibreOffice

Zero-dependency LibreOffice Writer and Calc extension connecting directly to the [Nodecode Cyber v1](https://nodecode.ai/cyber) OpenAI-compatible API.

- Built by Foresight Labs (based in the EU, KvK 97182214) for Zero Data Retention document workflows.
- Pure Python standard library + LibreOffice UNO: no external Python packages or background daemon required.
- Supports any OpenAI-compatible endpoint (`https://api.nodecode.ai/v1` by default, model `nodecode-cyber-v1`).

## Features

Adds a top-level **Nodecode** menu in LibreOffice Writer and Calc:

- **Continue Writing** - continues the selected passage or active paragraph in the same language and tone.
- **Edit with Prompt...** - rewrites, formats, or transforms selected text from a custom instruction.
- **Summarize Selection** - inserts a concise summary of the selected passage.
- **Translate Selection...** - translates selected text into any target language while keeping technical terms intact.
- **Settings & Test Connection...** - configures Base URL, API key (`0600` local file or `NODECODE_API_KEY` env var), model, max tokens, temperature, and timeout, with a live `/v1/models` connection check.

Every document edit runs inside LibreOffice's native Undo context (`Ctrl+Z` reverts in one step).

## Install

1. Download `nodecode-cyber-v1-0.1.0.oxt` from [Releases](https://github.com/nodecode-ai/nodecode-libreoffice/releases) (or build locally with `python3 scripts/build_oxt.py`).
2. In LibreOffice, open **Tools -> Extension Manager -> Add...** and select the `.oxt` file.
3. Restart LibreOffice.
4. Open **Nodecode -> Settings & Test Connection...**, enter your API key from [nodecode.ai/cyber](https://nodecode.ai/cyber) (or export `NODECODE_API_KEY`), and click **Test Connection**.

## Build & Test

```bash
python3 scripts/build_oxt.py
python3 -m unittest discover -s tests -v
```

To include the live `GET https://api.nodecode.ai/v1/models` check:

```bash
RUN_LIVE_API_TEST=1 python3 -m unittest discover -s tests -v
```

## License

MIT - see [LICENSE](LICENSE).
