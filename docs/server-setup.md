# Running the app on a free Google Cloud VM

The app runs on a small free Google Cloud machine (a "VM"), 24/7, and only your devices can
reach it, through **Tailscale**. Your Mac can be off. Backups go to a Cloud Storage bucket
every day.

Do the steps in order. Commands marked **Mac** run in Terminal on your Mac; **VM** ones run on
the server (after `ssh coach-vm`, or in the browser SSH window where it says so).

---

## Why the setup looks like this (read once)

- **No IPv4 address.** Google charges about **$3.65/month** for a VM's public IPv4 address
  (`$0.005/hour`, checked on Google's network pricing page, Dec 2026). The free trial credit
  hides it for 90 days, then it's a real bill. **IPv6 addresses are free**, and everything the
  app talks to has IPv6: Garmin, Claude, intervals.icu, Google Storage, Tailscale, PyPI, Ubuntu.
  So the VM gets IPv6 only.
- **The one thing without IPv6 is GitHub.** So the server doesn't `git pull`. Your Mac pushes the
  code to the server over Tailscale (`git push vm main`). And uv gets installed from PyPI, using
  Ubuntu's own Python instead of downloading one from GitHub.
- **Nothing is open to the internet.** Google's firewall blocks every incoming connection except
  Google's own browser-SSH service. The app is only reachable through Tailscale.
- **Free tier rules** (Google's free-features page): one **e2-micro** in **us-west1, us-central1
  or us-east1**, **30 GB standard persistent disk**, 1 GB outbound traffic a month, and
  **5 GB of Cloud Storage** in those same US regions.

---

## Part A: Google Cloud (fixing what you already created)

You already have the account, the budget, a VM and a bucket. The VM most likely got an IPv4
address, so it gets replaced (nothing is on it yet, so nothing is lost).

### A1. Check the budget
Billing → **Budgets & alerts**: a budget of **$1** with alert emails at **1%, 50% and 100%**.
An alert only emails you; it doesn't stop anything. Steps A2–A5 are what keep the bill at $0.

### A2. A network with IPv6 (VPC network → VPC networks → **Create VPC network**)
- Name: `coach-net`
- **Subnet creation mode: Custom**, then add one subnet:
  - Name `coach-east`, Region **us-east1**
  - **IP stack type: IPv4 and IPv6 (dual-stack)**
  - IPv4 range `10.10.0.0/24`
  - **IPv6 access type: External**
- Firewall rules on that page: **tick none of the suggested rules** (they open SSH to the
  whole internet).
- Create.

Then VPC network → **Firewall → Create firewall rule**:
- Name `allow-google-ssh`, Network `coach-net`, Direction **Ingress**, Action **Allow**
- Targets: All instances in the network
- Source IPv4 ranges: `35.235.240.0/20` (Google's own browser-SSH service, "IAP")
- Protocols and ports: TCP `22`

That's the only way in from outside. Tailscale needs no open ports.

### A3. Remove the old VM
Compute Engine → VM instances → your VM → **Delete**. Then check that nothing is left that costs money:
- Compute Engine → **Disks**: delete any leftover disk.
- VPC network → **IP addresses**: if there's a reserved **static** address, **Release** it. An
  unused reserved IP is billed at a *higher* rate than a used one.

### A4. Create the VM (Compute Engine → VM instances → **Create instance**)
- Name **`coach-vm`**
- Region **us-east1**, zone `us-east1-b`
- Machine: **E2 → e2-micro**
- **OS and storage → Change:** Ubuntu, **Ubuntu 24.04 LTS (x86/64)**, Boot disk type
  **Standard persistent disk**, size **30 GB**. (The default disk type, "Balanced", is **not**
  free. This is the #1 surprise charge.)
- **Data protection / Backups:** choose **No backups / no snapshot schedule**. Snapshots cost
  money; the app does its own backups.
- **Observability:** untick **Install Ops Agent**. It's installed through VM Manager (a few
  cents a month), can't upload anyway (the VM's default permissions don't allow it), and then
  retries nonstop: ~4 GB/day of traffic, 10k error lines an hour, 84 MB of RAM. Already have
  it? Set the VM's metadata `enable-osconfig` to `FALSE`, then
  `sudo apt-get remove -y google-cloud-ops-agent` on the VM.
- **Networking → Network interfaces → edit the default one:**
  - Network `coach-net`, Subnetwork `coach-east`
  - IP stack type **IPv4 and IPv6 (dual-stack)**
  - **External IPv4 address: None**
  - External IPv6 address: **Auto-allocate**
- **Security → Access scopes:** "Set access for each API" → **Storage: Read Write**
  (everything else default). This lets the VM upload backups without any key file.
- Create.

### A5. The backup bucket (Cloud Storage → Buckets → your bucket)
- **Configuration** tab: Location **us-east1** (single region), storage class **Standard**,
  public access **Not public** ("Prevent public access" on). If the location is wrong, delete
  the bucket and create it again; a bucket's location can't change.
- **Lifecycle** tab → Add a rule → **Delete object**, condition **Age: 30 days**. Old backups
  delete themselves, so it never grows past the free 5 GB. (A daily backup is about 100 KB.)
- **Permissions** tab → **Grant access**:
  - Principal: the VM's service account. Find it on the VM's page → Details → "Service
    account", like `123456789-compute@developer.gserviceaccount.com`.
  - Role: **Storage Object Admin**.

### A6. Before the free trial ends (about 90 days): important
When the trial ends, Google **stops** everything on a trial account and later **deletes** it,
including the VM, the bucket and your backups. Before that date, go to Billing and
**upgrade to a paid account** (the console shows the days left). Free-tier usage stays free
afterwards; the budget alert is your safety net from then on. Also download a backup to your
Mac now and then (Settings → Download), so a copy exists outside Google either way.

---

## Part B: Tailscale on the VM

1. Compute Engine → VM instances → **SSH** button next to `coach-vm`. A terminal opens in your
   browser (through Google's IAP; that's what the firewall rule in A2 allows).
2. **VM (browser window):**
   ```bash
   curl -fsSL https://tailscale.com/install.sh | sh
   sudo tailscale up --ssh
   ```
   Open the link it prints, log in with **the same Tailscale account as your phone and Mac**.
   `--ssh` lets you SSH in from your Mac through Tailscale, without SSH keys.
3. **VM:** `whoami` shows your user name on the VM (e.g. `oded`). Write it down.
4. In the Tailscale admin page (login.tailscale.com → Machines), check `coach-vm` is there.
   Optional but nice: **⋯ → Disable key expiry** on `coach-vm`, so it doesn't drop off the
   network every 180 days.

---

## Part C: Moving the app over (from your Mac)

### C1. One SSH name for the server
**Mac:** add this to `~/.ssh/config` (create the file if it doesn't exist), with your user name from B3:
```
Host coach-vm
  User YOUR-VM-USER
```
Test it:
```bash
ssh coach-vm hostname
```
The first time, Tailscale may open a browser to confirm it's you. It should print `coach-vm`.

### C2. Send the code
**Mac**, in the project folder:
```bash
ssh coach-vm 'git init -q coach-app && git -C coach-app config receive.denyCurrentBranch updateInstead'
```
```bash
git remote add vm coach-vm:coach-app
```
```bash
git push vm main
```
`updateInstead` makes a push update the server's files directly.

### C3. Copy your data and settings
Stop the app on your Mac first (`Ctrl+C` in its Terminal tab), so the database isn't mid-write.
**Mac:**
```bash
ssh coach-vm 'mkdir -p coach-app/data'
```
```bash
scp data/coach.db coach-vm:coach-app/data/coach.db
```
```bash
scp .env coach-vm:coach-app/.env
```
Both go through Tailscale, encrypted, never over the open internet.

### C4. Claude login for the server (a 1-year token)
**Mac:**
```bash
claude setup-token
```
It opens your browser, you log in with your Pro account, and it prints a long token **once**.
Don't paste it anywhere else (not in chats, not in git).

**Mac:** open the server's `.env` in an editor over SSH:
```bash
ssh -t coach-vm 'nano coach-app/.env'
```
Add these lines (your values), save with `Ctrl+O`, `Enter`, `Ctrl+X`:
```
CLAUDE_CODE_OAUTH_TOKEN=the-token-from-setup-token
CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
BACKUP_BUCKET=your-bucket-name
```
- `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` turns off Claude Code's telemetry and
  auto-updates. Some of those services have no IPv6, so they'd only time out.
- No `ALLOW_LAN=true`: the app only listens on the server itself, and Tailscale brings your
  phone's traffic to it over https (step C6). If the `.env` has an `ALLOW_LAN` line, delete it.
- Make sure there's **no** `ANTHROPIC_API_KEY` line. It would win over the token and bill the API.

The app warns you (Coach tab and Settings) in the last week of the token's year. Then repeat C4.

### C5. Set up the server
**Mac:**
```bash
ssh coach-vm 'bash coach-app/deploy/setup.sh'
```
It takes a few minutes. It ends with "App is running" and the address to open. If it stops
at "MISSING …", add that line to `.env` (C4) and run it again. It's safe to re-run.

### C6. Turn on https (one time)
1. Tailscale admin page (login.tailscale.com) → **DNS** → make sure **MagicDNS** is on, then
   **HTTPS Certificates → Enable**.
2. **Mac:**
   ```bash
   ssh coach-vm 'sudo tailscale serve --bg 8000'
   ```
   Tailscale now answers `https://coach-vm.tailXXXX.ts.net` (no `:8000`) and passes each request to
   the app on the server itself. `--bg` keeps it on after reboots. It prints the address.

Why: a real https address, no port to remember, and Safari treats the app as a proper secure site.
One thing to know: https certificates are listed in public logs, so the *name*
`coach-vm.tailXXXX.ts.net` becomes public. Nobody can reach it (only your Tailscale devices can),
it's just a name.

### C7. Open it on your phone
- Phone: Tailscale app **on**. Turn **Wi-Fi off** for this test, to prove it works from anywhere.
- Safari → `https://coach-vm.tailXXXX.ts.net` (Settings → On your phone shows it too).
- Share → **Add to Home Screen**. (Had the old `http://…:8000` icon? Delete it and add the new one.)

### C8. First backup + restore drill (do it, don't skip)
1. App → Settings → **Back up now**. It should say "Backed up to the bucket".
2. Google Cloud → your bucket → folder `coach-backups/`: two files (`.db.gz`, `.json`).
3. Prove it restores. **Mac:**
   ```bash
   ssh coach-vm 'cd coach-app && export PATH=$HOME/.local/bin:$PATH UV_PYTHON_DOWNLOADS=never && uv run --no-dev python -m app.backup list'
   ```
   Pick the `.db.gz` name, then:
   ```bash
   ssh coach-vm 'cd coach-app && export PATH=$HOME/.local/bin:$PATH UV_PYTHON_DOWNLOADS=never && rm -f data/backups/NAME && uv run --no-dev python -m app.backup fetch NAME && uv run --no-dev python -m app.backup check data/backups/NAME'
   ```
   It downloads it **from the bucket** (not the local copy) and prints OK plus row counts
   (bodyweight, coach_runs, plans…). That's a working backup. A real restore is
   `bash deploy/restore.sh NAME` on the VM.

### C9. Your Mac copy is now old
From now on the server has the real data. Don't keep using the app on your Mac, or you'll log
weigh-ins in two places that never merge. For coding on the Mac, that's fine: it's a copy.

---

## Part E: The app's own address (https://coach.oded.app)

**Why:** with Tailscale, the phone needs the Tailscale app on and connected. With this, any browser
works, after a login.

**How a tap travels:** phone → Cloudflare (asks for the login) → tunnel → the app on the server.
- **Tunnel:** a small program on the server (`cloudflared`) dials *out* to Cloudflare and keeps the
  line open. So the server still has no open ports and no public address.
- **Access:** Cloudflare's login page. It emails a code to addresses on the list, nobody else.
- **Locked twice:** `cloudflared` also checks the login's signature itself (`access: required` in
  `deploy/cloudflared.yml`). If the login page is ever deleted by mistake, the app refuses everyone
  instead of being open to everyone.
- **Cost:** the domain, $14.20/year. Tunnel and Access are on Cloudflare's free plan.

### E1. Install (VM)
`bash deploy/setup-cloudflare.sh install`. Connects nothing yet.

### E2. The login (Cloudflare dashboard, one.dash.cloudflare.com)
1. First visit: pick a **team name** and the **Free** plan.
2. **Integrations → Identity providers → Add → One-time PIN**.
3. **Access controls → Applications → Create new application → Self-hosted and private → Add public
   hostname**: subdomain `coach`, domain `oded.app`, path empty. Policy: **Allow**, include
   **Emails** = yours. Session duration: **1 month**.
4. Copy the app's **AUD tag** (a long code; not a secret).

### E3. Connect (VM)
1. `cloudflared tunnel login`, open the link it prints, pick `oded.app`.
2. `bash deploy/setup-cloudflare.sh connect coach.oded.app TEAM AUD`
3. Delete the key from step 1, which could change the domain's settings and isn't needed any more:
   `rm ~/.cloudflared/cert.pem`
4. In the server's `.env`: `PUBLIC_URL=https://coach.oded.app`, then `sudo systemctl restart coach`.

### Looking after it
- Logs: `journalctl -u coach-tunnel -f`. Restart: `sudo systemctl restart coach-tunnel`.
- Update now and then: `sudo apt update && sudo apt install cloudflared`, then restart it.
- Off switch: `sudo systemctl disable --now coach-tunnel`. Nothing can reach the app from outside.

---

## Part D: Check the bill (day 2 and day 7)

Billing → **Reports**, group by **SKU**, last 7 days. Every line (E2 instance, storage,
network) should have a **cost of $0** or be fully cancelled by "Free Tier". During the trial,
watch the cost **before credits**: credits would hide a real charge. Anything not zero:
stop and fix it (or ask Claude) while it's cents.

---

## Everyday use

| What | How |
|---|---|
| Ship new code | **Mac:** `bash deploy/update.sh` (commit first; it tests, backs up, pushes, restarts, checks, and copies the backup to `~/CoachBackups`) |
| Upload a Strong export | On the phone: Strong → Export → save to Files → app Settings → Upload |
| Is it running? Logs | **VM:** `systemctl status coach`, `journalctl -u coach -f` |
| Backups | Settings shows the last one. **VM:** `journalctl -u coach-backup`, `systemctl list-timers coach-backup` |
| Restore | **VM:** `bash deploy/restore.sh` (lists), then `bash deploy/restore.sh NAME` |
| Restart | **VM:** `sudo systemctl restart coach` |
| https on/off | **VM:** `tailscale serve status`; `sudo tailscale serve --bg 8000` to turn on, `sudo tailscale serve reset` to turn off |
| Security updates | Ubuntu installs them by itself (unattended-upgrades). Reboot now and then: `sudo reboot` |

---

## Part F: The beta for friends and family (https://coachbeta.oded.app)

Everything runs from the Mac, in the `personal-coach-app-beta` folder.

1. `bash deploy/beta.sh update` installs it (first time) or ships the latest commit.
2. **The login** (one.dash.cloudflare.com): Access controls → Applications → Create new application → Self-hosted → public hostname: subdomain `coachbeta`, domain `oded.app`, path empty. Policy: Allow, include **Emails** = the testers. A new application, not the one of the real app. Copy its **AUD tag**.
3. `bash deploy/beta.sh connect AUD YOUR_EMAIL YourName` puts the lock on, restarts the tunnel (the real app is unreachable for a few seconds) and prints the DNS record to add. Add it last.
4. `bash deploy/beta.sh key GEMINI_API_KEY` asks for the key, hidden. When billing is on for that key: `bash deploy/beta.sh key GEMINI_PAID` and type `true`; the app then stops warning people that Google may read what's sent.
5. A new person: Settings → People → Add, **and** their email in the policy from step 2.

**Fitbit** needs a Google Cloud OAuth client (redirect address `https://coachbeta.oded.app/connect/fitbit/callback`, the Google Health API on, published "In production"): store `GOOGLE_HEALTH_CLIENT_ID` and `GOOGLE_HEALTH_CLIENT_SECRET` with `beta.sh key`.
**Apple Watch** needs a Cloudflare service token (Access controls → Service credentials) and a second policy on the beta's application with action **Service Auth** that includes it: store `UPLOAD_CLIENT_ID` and `UPLOAD_CLIENT_SECRET`. The app only accepts it for sending health data, together with each person's own key.

Undo everything: `sudo systemctl disable --now coach-beta coach-beta-backup.timer coach-beta-notify.timer`, and put `/etc/cloudflared/config.yml.before-beta` back.
