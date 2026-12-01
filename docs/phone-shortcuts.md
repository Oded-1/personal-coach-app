# Send a Strong workout to the coach from the share sheet

After a workout: Strong → the workout → **Share** → **Send to Coach**. A notification says
"Saved Pull A (Tue 1 Dec): 16 sets, 6 exercises". No copy, no paste, no opening the app.

## Why a Shortcut (and not the app itself in the share sheet)
iPhones only put **installed apps** in the share sheet. The coach is a web app on your home
screen, and iOS doesn't let web apps receive shares (Android does, iPhone doesn't). A **Shortcut**
can: it shows up in the share sheet, takes the text Strong shares, and sends it to the app's
`POST /api/strong/workout`, the same route the "Paste a workout" sheet in Settings uses.

## Build it (once, ~3 minutes, in the Shortcuts app)
1. Shortcuts → **+** (new shortcut). Name it **Send to Coach** (tap the name at the top).
2. Tap the **ⓘ** (or the name ▸ **Details**) → turn on **Show in Share Sheet**. Back in the editor,
   the first block says "Receive **Any** input from **Share Sheet**": tap **Any** and keep only **Text**.
3. Add action **Get Contents of URL**:
   - URL: `https://coach-vm.tailXXXX.ts.net/api/strong/workout` (your address from Settings → On your phone)
   - Tap **Show More**: Method **POST**, Request Body **JSON**
   - **Add new field → Text**: key `text`, value: tap and pick **Shortcut Input**
4. Add action **Get Dictionary Value**: Get **Value** for key `message` in **Contents of URL**.
5. Add action **Show Notification**: tap the text and pick **Dictionary Value**.
6. Done.

## Use it
Strong → finished workout → **Share** (the share icon at the top) → scroll the row of apps or
the list below it → **Send to Coach**. The first time, iOS asks to allow the connection to
`coach-vm…`: **Allow** (choose "Always Allow" so it stops asking).

Tip: in the share sheet, **Edit Actions** lets you move Send to Coach to the top as a favourite.

## If it doesn't work
- **"Could not connect"**: Tailscale is off on the phone. Turn it on and share again.
- **"Not saved: …"**: the app couldn't read the text (e.g. you shared a routine, not a
  finished workout). The message says what's wrong.
- **Sharing the same workout twice is safe**: it replaces itself, never duplicates
  ("Updated …" instead of "Saved …").

The full CSV export (Settings → Upload) is still worth doing now and then: it's the complete
history, with seconds-accurate times. Settings shows which one came last ("Last updated …
(shared workout: Pull A)" or "(full export)"), and the coach counts either as fresh.
