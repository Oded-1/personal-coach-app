# iPhone shortcuts for the coach

Two shortcuts, both made in Apple's **Shortcuts** app (iOS 18):
1. **Send to Coach**: Strong workout → the app, from Strong's share sheet. No copy-paste.
2. **Weigh in when Strong opens**: you open Strong at the gym → it asks your weight → saved.

Both talk to the app at `https://coach.oded.app`. No Tailscale needed.

**The pass:** a shortcut can't type an emailed login code, so it carries a *service token*
(an ID + a secret) in two headers. Make it once, in Cloudflare's Zero Trust dashboard:
1. **Access controls → Service credentials → Service tokens → Create**: name `iphone-shortcuts`,
   the longest duration it offers (note the end date, if there is one). Copy both values right away: the
   secret is shown **once**. Paste them only into the shortcuts, never in a chat or in git.
2. **Access controls → Applications → coach.oded.app → Edit → Policies**: add a second policy,
   action **Service Auth** (not Allow), include **Service Token** = `iphone-shortcuts`.
3. In both shortcuts, in **Get Contents of URL** → **Headers** → **Add new header**, twice:
   `CF-Access-Client-Id` = the ID, `CF-Access-Client-Secret` = the secret.

Lost the phone? Delete the token in Cloudflare and the shortcuts stop working at once.
Don't share the shortcuts with anyone: the secret is inside.

Why shortcuts? iPhones only put **installed apps** in the share sheet, and a home-screen web
app can't receive shares. A Shortcut can: it takes what Strong shares and sends it to the app.

---

## 1. Send to Coach

### Build it
1. Shortcuts → **+** (top right). Name it **Send to Coach**: tap the name at the top → **Rename**.
2. Turn on the share sheet: tap the name at the top again → **Details** (on some versions it's
   the **ⓘ** button at the bottom) → switch on **Show in Share Sheet** → **Done**.
3. A first block appears: "Receive **Images and 18 more** input from **Share Sheet**". Leave it
   on **Any** input (don't narrow it to Text: Strong may share the workout in a form iOS
   doesn't count as plain "Text", and then the shortcut is hidden from the share sheet).
   If no input arrives, set "If there's no input" to **Get Clipboard** (handy, see below).
4. Search actions for **Get Text from Input** and add it. (Turns whatever Strong shared into text.)
5. Add **Get Contents of URL**:
   - URL: `https://coach.oded.app/api/strong/workout`
   - tap the **›** arrow to show more: the two **Headers** from "The pass" above, Method **POST**, Request Body **JSON**
   - **Add new field → Text**: key `text`, value: tap the field, pick **Text** (the output of step 4)
6. Add **Get Dictionary Value**: Get **Value** for key `message` in **Contents of URL**.
7. Add **Show Notification**: tap its text, pick **Dictionary Value**.

### Use it
Strong → finished workout → **Share** → **Send to Coach** (scroll the list under the app row;
**Edit Actions…** at the bottom lets you add it to Favourites). You get
"Saved Pull A (Tue 1 Dec): 16 sets, 6 exercises". First time: allow the connection to
`coach.oded.app` ("Always Allow").

### If it doesn't show up in Strong's share sheet
Use the clipboard route instead, same shortcut: in Strong's share sheet tap **Copy**, then run
**Send to Coach** from the Shortcuts app, a home-screen icon (shortcut → Share → Add to Home
Screen), or **Back Tap** (Settings → Accessibility → Touch → Back Tap → Double Tap → Send to
Coach). With "If there's no input: Get Clipboard" from step 3 it reads the copied workout.

### If it says something else
- **"Could not connect"**: no internet on the phone.
- **An empty message, or a web page**: Cloudflare refused it. Check the two headers and the Service Auth policy.
- **"Not saved: …"**: the app couldn't read it (e.g. a routine, not a finished workout).
- Sending the same workout twice is safe: it replaces itself ("Updated …").

---

## 2. Weigh in when Strong opens

You weigh in at the gym before training, right when you open Strong. An **Automation** asks for
your weight at that moment.

1. Shortcuts → **Automation** tab → **+** (or **New Automation**) → **App**.
2. App: **Strong**, tick **Is Opened** (untick Is Closed) → choose **Run Immediately**
   (and switch off "Notify When Run") → **Next** → **New Blank Automation**.
3. Add **Ask for Input**: type **Number**, prompt `Weight (kg)?`.
4. Add **Get Contents of URL**:
   - URL: `https://coach.oded.app/api/bodyweight`
   - the two **Headers** from "The pass" above, Method **POST**, Request Body **JSON**
   - **Add new field → Number**: key `weight_kg`, value: pick **Provided Input**
5. Add **Get Dictionary Value**: key `message` in **Contents of URL**.
6. Add **Show Notification** with **Dictionary Value** → "Weighed in: 74.3 kg".

Opened Strong again later the same day? Tap **Cancel** on the question; nothing is saved.
Weighing in twice the same day just replaces that day's weight.
