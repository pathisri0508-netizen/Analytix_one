# Analytix One on your phone

The mobile dashboard runs in your phone’s browser. Your computer hosts the dashboard and local Ollama model. Keep both running and connect both devices to the same private Wi-Fi network.

## One-time setup

1. Install Python 3 and Ollama on the computer. In PowerShell, from this folder, run `py -m venv .venv` if the environment does not already exist, then `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`.
2. Start Ollama and install a local chat model, for example `ollama pull llama3.2:3b`.
3. Run `pwsh -File .\Start-AnalytixMobile.ps1`. PowerShell 7 creates a private certificate authority and a server certificate for the computer’s current IP addresses. The server prints the phone address and a temporary access code.
4. Transfer only `.mobile-certs/analytix-phone-ca.cer` to your phone over a trusted channel. Install it as a trusted CA. On iPhone, install the downloaded profile in Settings, then enable full trust in Settings → General → About → Certificate Trust Settings. On Android, install it under Security → Encryption & credentials → Install a certificate → CA certificate. Menu names vary by device.
5. Open the printed HTTPS phone address in Safari or Chrome and enter the access code. If Windows asks about firewall access, allow it only on your private network.

## Daily use

Start Ollama, run `pwsh -File .\Start-AnalytixMobile.ps1`, then open the printed address. The code changes when the server restarts. Press Ctrl+C to stop access.

If the computer’s IP changes, run `pwsh -File .\Start-AnalytixMobile.ps1 -RegenerateCertificate` and replace the trusted phone CA certificate. Remove the old CA from the phone. Keep `.mobile-certs/server-key.pem` private. Never share it or expose the server to the public internet.

For a short test on a trusted private network, ` .\.venv\Scripts\python.exe mobile_server.py --lan --allow-insecure-lan` also works without certificate installation. This sends the access code and data without encryption, so use HTTPS for normal use.

CSV, TSV and JSON are processed in the browser. XLSX is processed in the browser when its ZIP decompression is supported. Otherwise the workbook is sent to your computer for processing. AI questions and relevant data summaries are sent to the computer’s local Ollama service. The mobile device needs a modern browser with JavaScript enabled.
