# Analytix One

**Live dashboard:** [https://analytix-one-omega.vercel.app](https://analytix-one-omega.vercel.app)

The hosted dashboard supports browser-based data exploration. Full AI chat requires a reachable AI backend; the local Ollama gateway instructions below apply to local use.

Analytix One is a browser-based dashboard for exploring CSV, TSV, JSON and Excel data, building charts, saving visualizations and asking the built-in assistant about your data.

## Open the dashboard

Open `index.html` in a modern browser. The dashboard includes its application assets in the HTML. Built-in help and chart commands work without an AI model.

Open-ended AI answers require Ollama and an installed local chat model. Browser security rules can block direct access from a file or a hosted page to Ollama. Use the local gateway below for reliable AI access.

## Run with local AI and mobile access

Requirements are Python 3, PowerShell 7 on Windows for the certificate launcher, and Ollama for full AI chat.

1. Install Ollama and start it on the computer. Download a local model once, for example `ollama pull llama3.2:3b`.
2. From the project folder in PowerShell, create the environment and install the spreadsheet fallback dependency.

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. Run `pwsh -File .\Start-AnalytixMobile.ps1`. The launcher creates a local certificate and starts the HTTPS gateway.
4. For phone setup, follow [MOBILE_SETUP.md](MOBILE_SETUP.md) to trust the local certificate, then open the printed address on the same private Wi-Fi network and enter the temporary access code.

Keep the computer, Ollama and gateway running while using full AI on your phone. The access code changes on each gateway restart. Never expose the gateway to the public internet.

For a computer-only gateway, run `.\.venv\Scripts\python.exe mobile_server.py` and open the printed loopback address. It generates the mobile edition from `index.html` automatically. The default Ollama endpoint is `127.0.0.1:11434`.

## Project files

| File | Purpose |
| --- | --- |
| `index.html` | Latest self-contained dashboard |
| `mobile_server.py` | Authenticated local gateway and Ollama streaming proxy |
| `build_mobile.py` | Builds the mobile edition from the dashboard |
| `Start-AnalytixMobile.ps1` | Windows HTTPS launcher and local certificate setup |
| `requirements.txt` | Python dependency for Excel fallback |
| `tests/` | Gateway and embedded-script checks |

## Verify

With the environment activated, run the following from the project folder.

```powershell
python build_mobile.py
python -m unittest discover -s tests -p test_mobile_gateway.py -v
node tests/check_mobile_scripts.cjs
```

Node.js is only needed for the script syntax check. The HTTPS test runs when a local certificate has been generated.

## Privacy

The browser handles supported imports locally. If native ZIP decompression is unavailable, Excel workbooks are sent to the gateway on your computer for processing. AI prompts and relevant data summaries go to the local Ollama service. Local certificates, private keys, uploads and virtual environments are excluded from Git.
