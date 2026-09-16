# Headless Browser Request Runner

A modern, desktop-based GUI tool built with **Python**, **CustomTkinter**, and **Playwright**. It automates sending headless browser requests to target URLs with configurable dwell times, iteration loops, and real-time execution logging.

---

## Features

- **Modern GUI with Theme Switching:** Clean CustomTkinter interface with native Light and Dark mode support.
- **Colored Execution Log:** Log lines are colored by outcome in the GUI — green for successful requests, red for failures, amber for warnings/stops — and each instance's status line is color-coded (blue=running, green=completed, red=failed, yellow=stopped).
- **Session Persistence & Crash Recovery:** Progress is checkpointed to `data/session.json` after every request. If the app is interrupted (power loss, crash, force-close), relaunching detects the interrupted run and offers **Resume** — only the remaining requests are executed, and prior results are kept in the final statistics. GUI settings and targets are also restored on every launch.
- **Configurable Dwell Times:** Keep target pages open headlessly for a specified duration in seconds or minutes.
- **Batch / Loop Requests ($N$ Requests):** Run consecutive automated visits with isolated browser contexts to prevent memory leaks and state carryover.
- **Safe Cancellation:** Dedicated **Stop** button with interruptible sleep cycles for instant aborts during long runs.
- **Live UI Logging:** Thread-safe, timestamped logs showing HTTP status codes, resolved redirect URLs, page titles, and Playwright execution errors.
- **Optional WARP Local Proxy:** Route only this app's browser traffic through a locally configured Cloudflare WARP proxy.
- **Smart Binary Discovery & Auto-Installer:** Automatically finds local Chromium builds (`chrome-headless-shell` or full `chrome.exe`) and provides a one-click in-app browser downloader.

---

## Prerequisites

- **Python 3.8+**
- Windows, macOS, or Linux

---

## Installation

### 1. Clone or Download the Repository

```bash
git clone https://github.com/your-username/headless-request-runner.git
cd headless-request-runner

```

### 2. Set Up a Virtual Environment (Recommended)

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1

```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate

```

### 3. Install Python Dependencies

```bash
pip install -r requirements.txt

```

> **Note:** Your `requirements.txt` should contain:
>
> ```text
> customtkinter>=5.2.0
> playwright>=1.40.0
>
> ```

### 4. Install Playwright Chromium Binaries

You can install the browser binaries via the command line or via the app GUI:

```bash
playwright install chromium

```

_(Alternatively, run the app directly and click **"Reinstall Browser"** in the UI to fetch binaries automatically)._

---

## Usage

Run the main application script:

```bash
python main.py

```

### Configuration Options

| Option                 | Description                                                    | Example                                      |
| ---------------------- | -------------------------------------------------------------- | -------------------------------------------- |
| **Target URL**         | Destination web address (must start with `http://` or `https://`). | `[https://example.com](https://example.com)` |
| **Requests**           | Number of consecutive requests/sessions to execute per target.  | `10`                                         |
| **Page wait min/max**  | Dwell time to keep the page open after loading, before closing it. | `3` / `8` (seconds)                        |
| **Request wait min/max** | Pause between one request finishing and the next starting.    | `2` / `5` (seconds)                          |
| **Random**             | Picks a random duration between min and max for each wait.      | Unchecked = always use the min value         |
| **Page timeout (sec)** | Maximum time allowed for a page to reach DOM-ready state.       | `30` seconds                                 |
| **Scroll during page wait** | Ticks scrolling on; keeps the page open for the whole wait either way. | Unchecked = no scrolling       |
| **Scroll amount (px)** | Distance scrolled per step.                                     | `500`                                        |
| **Scroll interval (sec)** | Pause between scroll steps.                                  | `1`                                          |
| **Show browser window** | Ticked (default): each request opens a visible window. Unticked: requests run headlessly in the background. | `Headless` |
| **Use WARP local proxy** | Routes all targets through WARP's local SOCKS5 or HTTPS proxy. | `127.0.0.1:<your WARP port>`                 |
| **Stop Button**        | Halts the active request loop immediately.                     | —                                            |

---

## Manual Binary Placement (Offline Mode)

If you are running in an offline environment or downloaded Chromium binaries manually (e.g., `chrome-win64.zip`):

1. Extract the folder into your project directory as `./chrome-win64/chrome.exe`, **OR**
2. Place it into Playwright's local AppData directory:

```text
%LOCALAPPDATA%\ms-playwright\chromium-<version>\chrome-win64\chrome.exe

```

The app will automatically locate and use the binary.

---

## Using Cloudflare WARP for This App

1. Install and configure the Cloudflare WARP desktop client.
2. In WARP, enable its **Local proxy** mode and note the proxy protocol and port you configured.
3. In this app, enable **Use WARP local proxy**, choose the same protocol, and enter that port.
4. Leave every target-level **Proxy** option disabled; WARP is applied to every target in the run.

The application does not install, start, stop, or configure WARP. It only connects Playwright to the local proxy you already configured.

---

## Known Limitations

- **WAF / Bot Protection:** Advanced anti-bot protections (Cloudflare Turnstile, Akamai, DataDome) may detect default headless flags and return `403 Forbidden` or challenge pages.
- **Resource Usage:** Headless browser automation consumes significantly more RAM (~100–300 MB per active process) than lightweight HTTP client libraries (`requests`, `httpx`).
- **Main Document Status:** The HTTP status code logged reflects the top-level document response. Subresource failures (e.g., 404 images or blocked third-party analytics) do not alter the main document status.
- **Per-request failures:** A failed request is recorded in the final statistics, but does not stop the remaining requests in the same run.

---

## Crash Recovery & Session Persistence

The app checkpoints its state to `data/session.json` (atomic writes — a power cut mid-write cannot corrupt it) after every completed request:

- **Interrupted run** (crash, power loss, force-close): on relaunch, the GUI shows a summary (`instance-1 | https://example.com | 7/10 requests`) and asks **Resume or Discard**. The CLI (`python main.py`) prompts the same way. Resuming executes only the remaining requests and merges prior results into the final statistics.
- **Clean restart:** your settings, targets, and WARP configuration are restored automatically on every launch.
- **Stopped runs** are persisted with terminal statuses — no resume prompt, just config restore.

---

## License

Distributed under the MIT License. See `LICENSE` for more information.
