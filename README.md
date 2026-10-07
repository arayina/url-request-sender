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
- **VPS Proxy Pool (SSH SOCKS5):** Add any number of VPS servers, each one reachable over an SSH dynamic tunnel bound to `127.0.0.1`, and assign a different one to each target — so requests leave from multiple public addresses without ever exposing a proxy port on a server.
- **Smart Binary Discovery & Auto-Installer:** Automatically finds local Chromium builds (`chrome-headless-shell` or full `chrome.exe`) and provides a one-click in-app browser downloader.

---

## Prerequisites

- **Python 3.10+**
- Windows, macOS, or Linux

---

## Installation

### 1. Clone or Download the Repository

```bash
git clone https://github.com/your-username/headless-request-runner.git
cd headless-request-runner

```

### 2. Set Up a Virtual Environment (Recommended)

**Windows (automated setup):**

Double-click `setup_windows.bat` from the project folder. It creates `.venv`, installs the Python packages and Playwright Chromium, then opens a command prompt with the virtual environment activated. Python 3.10 or newer must already be installed and available on `PATH`.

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

The Windows setup script and the app's automatic browser installer allow up to two minutes per download connection. If the download still times out, verify that the server can reach `cdn.playwright.dev` (and that any required firewall or outbound proxy permits it), then retry:

```powershell
$env:PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT = "120000"
python -m playwright install chromium
```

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
| **Proxy source** (per target) | `Manual` uses the host/port typed next to it; `VPS Proxy` uses the selected SSH tunnel. | `VPS Proxy` → `VPS 1`                        |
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

## VPS Proxy Pool / SSH SOCKS5

Run each target through its own VPS, so that traffic leaves from a different public address per server. Each VPS is reached over an **SSH dynamic port forward** (`ssh -D`), which turns the VPS into a SOCKS5 proxy. The SOCKS endpoint exists **only on `127.0.0.1` of your own machine** — the VPS never listens on a proxy port, and nothing is exposed to the internet.

### 1. Requirements

- **On this machine:** an SSH client on `PATH` (`ssh.exe` on Windows 10/11, `openssh-client` on Linux/macOS). Nothing else is needed — the SOCKS5 client used for the health check is part of the standard library.
- **On each VPS:** an SSH server and an outbound Internet route. No extra software, no firewall change, no open port. The connection is outbound SSH from your machine.
- **Access:** either an SSH **private key** (recommended) or a password. A password additionally requires `sshpass` on Linux/macOS; on Windows, use a key.

### 2. Preparing an Ubuntu VPS

```bash
# On the VPS, as root
apt update && apt install -y openssh-server

# Make sure the SSH service is up
systemctl enable --now ssh

# Verify outbound connectivity from the VPS itself
curl -s https://api.ipify.org; echo
```

That last command prints the address your traffic will appear as. Note it — it is what the GUI's **Public IP** field should show later.

Key-based access, if you do not already have it:

```bash
# On YOUR machine
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519     # skip if you have a key

# Copy the public key to the VPS
ssh-copy-id -i ~/.ssh/id_ed25519.pub root@203.0.113.10

# Confirm you can log in without a password prompt
ssh -i ~/.ssh/id_ed25519 root@203.0.113.10 true
```

Repeat on each VPS. Prefer a non-root account with a restricted shell? Any account works, as long as it can reach the Internet.

### 3. SSH configuration

Nothing needs to be added to `sshd_config` for the default setup. Two optional hardening steps are worth considering:

- **Restrict the forwarding account.** If the VPS is used only as a gateway, the tunnel only needs `AllowTcpForwarding yes` (the default) and does *not* need a shell.
- **Keep the tunnel alive through idle periods.** The app already passes `ServerAliveInterval=30` and `ServerAliveCountMax=3`, so an idle tunnel is not dropped silently.

### 4. How tunnels are created

The app runs, per VPS, exactly this kind of command:

```bash
ssh -o ExitOnForwardFailure=yes \
    -o ServerAliveInterval=30 \
    -o ServerAliveCountMax=3 \
    -o ConnectTimeout=10 \
    -o StrictHostKeyChecking=accept-new \
    -N \
    -D 127.0.0.1:10001 \
    -p 22 \
    -i ~/.ssh/id_ed25519 \
    -o BatchMode=yes \
    root@203.0.113.10
```

- `-N` — no remote command; the connection exists only to forward.
- `-D 127.0.0.1:10001` — the SOCKS server binds to **localhost only**. Binding `0.0.0.0` would create exactly the open public proxy this design avoids.
- `ExitOnForwardFailure=yes` — if the local port cannot be bound, ssh fails immediately instead of running uselessly. That failure is what the GUI reports as an occupied port.
- `BatchMode=yes` (key authentication only) — never hang waiting for a password prompt.
- `StrictHostKeyChecking=accept-new` — accept an unknown host key on first use, then pin it. This is what lets a fresh VPS connect without an interactive prompt; if you would rather verify keys out of band first, add the entries to `~/.ssh/known_hosts` before connecting.

Passwords are passed to `sshpass` through the `SSHPASS` environment variable, never on the command line, because command lines are visible to other processes.

### 5. Adding a VPS in the GUI

1. Open the **Proxy Servers (SSH SOCKS5)** section.
2. Press **+ Add Server**. A row appears with a free local SOCKS port already filled in (10001, then 10002, …).
3. Fill in:

   | Field | Meaning | Example |
   | --- | --- | --- |
   | **Name** | Label for this server, used by the target dropdown. | `VPS 1` |
   | **Host / IP** | The VPS address you SSH to. | `203.0.113.10` |
   | **SSH Port** | SSH port on the VPS. | `22` |
   | **Username** | SSH account. | `root` |
   | **Private Key (optional)** | Path to the key file. Use the **...** button to browse. Leave blank to use your SSH agent or `~/.ssh/config`. | `C:\Users\me\.ssh\id_ed25519` |
   | **Local SOCKS Port** | Port the tunnel opens **on this machine**. Must be unique per row. | `10001` |

4. Press **Connect**. The status changes to *Connecting*, then *Connected*. Connect every VPS you want in the pool.

The four buttons per row:

- **Connect** — saves the row into the pool and starts the tunnel. Waits for the local port to accept connections before reporting success.
- **Disconnect** — stops the tunnel. The row stays configured but is not reconnected on the next launch.
- **Test** — runs a request through the tunnel and shows `Local proxy: 127.0.0.1:10001 / Public IP: 91.x.x.x`.
- **Remove** — stops the tunnel and deletes the row.

All four run on a background thread, so the window never freezes while ssh connects.

### 6. Assigning a VPS to a target

In a **Target** row:

1. Tick **Proxy**.
2. Set **Proxy source** to **VPS Proxy**.
3. Choose the server in the dropdown.

The manual proxy fields are hidden while the VPS source is selected, and reappear — with their values intact — if you switch back to **Manual**. A target whose VPS is not currently connected is refused at **START ALL** with a clear message, rather than silently running without a proxy.

Each target carries its own proxy. Two targets can use two different VPS servers, or one VPS and one manual proxy; there is no global proxy setting for the pool.

### 7. Testing the public IP

Use **Test** on a server row. You should see:

```text
Local proxy: 127.0.0.1:10001 / Public IP: 91.42.7.7
```

The address must differ from your own. If it matches the VPS's address from step 2, the tunnel is working. To double-check independently, with the tunnel up:

```bash
curl -s --socks5-hostname 127.0.0.1:10001 https://api.ipify.org; echo
```

### 8. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `ssh: command not found` | No SSH client on `PATH`. | Install OpenSSH Client (Windows: *Settings → Apps → Optional features*). |
| `Permission denied (publickey)` | Wrong key, wrong user, or the key is not in the VPS's `authorized_keys`. | Re-run `ssh -i <key> <user>@<host> true` by hand until it works, then use the same values in the GUI. |
| `Host key verification failed` | The host key changed, or `known_hosts` conflicts. | Compare the fingerprint with the VPS, then remove the stale entry: `ssh-keygen -R <host>`. |
| `bind: Address already in use` | The local SOCKS port is taken — by another row, or by another program. | Give the row a different **Local SOCKS Port**. Two rows can never share one. |
| Status *Error*: *Connection timed out* | The VPS is unreachable, or SSH is firewalled off. | Check `ssh <user>@<host>` by hand and confirm the SSH port. |
| Connects, but *Test* fails | The VPS itself has no outbound Internet route, or DNS is broken on it. | Run the `curl` from step 2 on the VPS. |
| Tunnel drops after a while | Network hiccup or idle timeout on the path. | The app reconnects automatically (bounded backoff, up to 5 attempts with growing delay). If it does not recover, press **Connect** again. |
| `sshpass` not found | A password was configured on Linux/macOS. | Install `sshpass`, or switch to key authentication (recommended). |

The app never leaves a tunnel running after it exits: closing the window stops the tunnels before terminating.

### 9. Security notes

- **The SOCKS endpoint is local-only.** Every tunnel binds `127.0.0.1`. No open proxy is created on any VPS.
- **Private keys are referenced by path, never copied.** Key *contents* are never read, stored, or logged.
- **Passwords are never written to disk.** The session file at `data/session.json` stores name, host, SSH port, username, local SOCKS port, key path, and the enabled flag — no password, and no key material. A password typed into the model is used for the current session only. Prefer keys.
- **Secrets are masked in logs.** Command lines written to the execution log show `-i <private-key>` in place of the key path.
- **Treat `data/session.json` as sensitive.** It records your SSH usernames, VPS addresses, and key paths.
- **`StrictHostKeyChecking=accept-new` is a deliberate trade-off** — it makes first connection non-interactive, at the cost of trusting the first key seen. Verify host keys out of band if that matters to you.

---

## Known Limitations

- **WAF / Bot Protection:** Advanced anti-bot protections (Cloudflare Turnstile, Akamai, DataDome) may detect default headless flags and return `403 Forbidden` or challenge pages.
- **Resource Usage:** Headless browser automation consumes significantly more RAM (~100–300 MB per active process) than lightweight HTTP client libraries (`requests`, `httpx`).
- **Main Document Status:** The HTTP status code logged reflects the top-level document response. Subresource failures (e.g., 404 images or blocked third-party analytics) do not alter the main document status.
- **Per-request failures:** A failed request is recorded in the final statistics, but does not stop the remaining requests in the same run.
- **SSH tunnels need `ssh` on `PATH`:** the VPS proxy pool drives the system SSH client, so a machine without OpenSSH installed cannot use it. Manual proxies, WARP, and no-proxy runs are unaffected.
- **A VPS that is down stays down:** reconnection is bounded (five attempts with growing delay, capped at 60 seconds). The app does not retry forever, and reports the failure in the row's status instead.

---

## Crash Recovery & Session Persistence

The app checkpoints its state to `data/session.json` (atomic writes — a power cut mid-write cannot corrupt it) after every completed request:

- **Interrupted run** (crash, power loss, force-close): on relaunch, the GUI shows a summary (`instance-1 | https://example.com | 7/10 requests`) and asks **Resume or Discard**. The CLI (`python main.py`) prompts the same way. Resuming executes only the remaining requests and merges prior results into the final statistics.
- **Clean restart:** your settings, targets, WARP configuration, and VPS proxy pool are restored automatically on every launch. VPS servers that were connected when the app last closed are reconnected in the background.
- **Stopped runs** are persisted with terminal statuses — no resume prompt, just config restore.

---

## License

Distributed under the MIT License. See `LICENSE` for more information.
