<img src="docs/launcher.png" alt="Constituent Android launcher icon" width="104" height="104">

# Constituent

**Public alpha** · Android ARM64 · Linux desktop · MIT

Constituent tracks U.S. federal bills and prepares constituent letters. It opens offline with 16,732 House and Senate bills from the 119th Congress, a 539-office congressional directory, and recent Foreign Intelligence Surveillance Court filings. The bundled records were retrieved on November 16, 2026.

## Privacy controls

Open **Menu → Privacy** on Android or **Privacy** in the Linux sidebar. Encrypt the workspace with an app password or use Android device credentials or a device-bound PIN. Password users can add a four-digit quick PIN for the current remembered session. Rebooting or ending the app process requires the primary credential. Privacy also includes offline mode and local deletion controls. [Threat model, data flows and verification](SECURITY.md)

State and ZIP lookups run locally. Home shows possible jurisdictions with published contacts where the bundled roster covers them. The optional precise address lookup names the Census geocoder before sending. Letter previews work locally and Civic Diary recording is opt-in. [Map vintages, coverage and reconstruction](docs/offline-lookup.md)

## Android alpha

Install the signed ARM64 APK from the [GitHub release](https://github.com/CallMeBakugo/constituent/releases/tag/v3.0.1) on Android 9 or newer. In Obtainium, add the [Constituent repository](https://github.com/CallMeBakugo/constituent) as a GitHub source and enable prereleases. The app starts with the bundled snapshot. Tap **Menu** for hubs and civic tools. Tap **Refresh** at the top to check official sources and build the full bill-text index. The row beneath it shows the percentage of source checks completed during a refresh. Each source can take a different amount of time. When finished, it shows the result and local time. Tap it for the last full refresh, which sources responded, and which need another try. The first refresh is best done over Wi-Fi.

The APK uses package id `org.constituent.constituent`. **2.1.1, 2.2.0 and 3.0.0 update to 3.0.1 in place. Moving directly from 2.0.0 requires a one-time uninstall.** The signing key changed. Uninstalling clears the phone’s local profile, hubs, watchlist, diary and downloaded records. Save anything you want to keep before removing the old version. Future releases using the new key can update in place. The [Android build notes](packaging/android/README.md) describe the build and identify the bundled runtime sources.

<img src="docs/constituent-android.png" alt="Phone bill list showing the Menu, Refresh and last refreshed time" width="320">

## Install on Linux

Requires Linux, Python 3.12 or newer, and a desktop session. Download the desktop wheel from the [3.0.1 release](https://github.com/CallMeBakugo/constituent/releases/tag/v3.0.1) and install it with [pipx](https://pipx.pypa.io/). Choose the wheel matching your Python minor version (the example uses Python 3.14). Source builds are available for other Linux architectures. pipx installs PySide6 and its Qt runtime with the app.

```sh
pipx install ./constituent-3.0.1-cp314-cp314-linux_x86_64.whl
constituent
```

Dark mode is the default. Use **Switch to light mode** in the sidebar to change it. Constituent remembers your choice across launches.

With a system tray available, minimizing or closing the window keeps Constituent in the tray and its refresh schedule stays active. Click the tray icon or the desktop launcher to bring the window back. To exit, right-click the tray icon and choose **Quit Constituent**.

Start with `constituent --offline` to skip automatic refresh. The **Refresh** button still works in this mode. For source development, extract the source archive and run `pipx install .` from its root, or run `PYTHONPATH=src python -m constituent --offline` with PySide6 already installed.

![Constituent in dark mode showing the Chat Control hub](docs/constituent-dark.png)

## Track a bill and contact an office

1. Open **Chat Control**, **DMCA Bullshit**, or **FISA Court Rulings**, or create a hub from comma-separated search phrases. Use the status filter or search inside a hub. Edit a hub with **Edit hub**. Searches rank matches in titles, summaries, and subject tags above matches that only appear in the full bill text. Excerpts link to the published version and show whether it is current or earlier. Turn on **Latest published text only** to exclude older text matches.
2. Select **Watch** to add a bill to your watchlist. Open **What changed** to see new official actions on bills matched by a hub or saved to your watchlist. Watches, activity, and older Congress records are stored locally.
3. Choose your state in **My profile** and optionally enter a ZIP to find possible House districts offline. Name and street address are optional. The House.gov lookup opens separately if you need your district. Constituent matches the saved state and district against the cached office roster.
4. Select a bill, choose **Oppose** or **Support**, and select an office. Edit the preview if needed. Offices in the chamber currently handling the bill appear first. Choose the online roll-call lookup to show the selected member’s vote and links to the official record. The app can copy the letter and open the office’s published contact form or official website. Paste the letter and submit it there. A separate **Copy subject** button is available for forms with a subject field.
5. Turn on handoff recording in **Civic diary** if you want to review the handoff and mark it sent after you submit it. The app has no access to your mail client's outbox or the office's form submission status.

The default letter bodies are in `${XDG_CONFIG_HOME:-~/.config}/constituent/templates/`. They support `{{bill_id}}`, `{{bill_title}}`, `{{bill_stage}}`, `{{official_name}}`, `{{official_title}}`, `{{stance}}`, `{{user_name}}`, and `{{user_address}}`. Encrypted workspaces move these templates into the vault. Use **Privacy → Edit encrypted letter templates** to change them.

## Home and local offices

Choose **Federal**, **State** or **Local** for guidance on which office handles your issue. Each office card names the position and officeholder. Tap a published phone number, email address or contact form to open the corresponding app. When several districts share a ZIP, choose your jurisdiction or request a precise address match.

Under **State** or **Local**, choose **Match a street address → Send to Census** for a precise match. Saving the supplied address and result is optional. The public office roster is bundled. [Census Geocoder](https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html) · [Open States](https://github.com/openstates/people)

Home shows legislative districts, county and municipal governments, available names, and published contact details. Where individual ward boundaries are unavailable, district offices are listed separately for confirmation with the local government. Local data and maps are bundled snapshots. The December 2026 snapshot includes council boundaries for Seattle, King County, and Nashville/Davidson County. [CivicPatch](https://github.com/CivicPatch/open-data/tree/0d50184ce9f910614ca3a867d705ee4f503e7d99) · [CISA .gov registry](https://github.com/cisagov/dotgov-data) · [Tennessee county executives](https://www.ctas.tennessee.edu/county-executives-and-mayors)

## Sync your Civic Diary over Wi-Fi

1. Connect the phone and Linux computer to the same local network. In **Civic diary** on the computer, select **Sync over Wi-Fi**, choose the local network interface and select **Start pairing**. Use version 3 on both devices.
2. On the phone, open **Civic diary → Sync over Wi-Fi**. Enter the displayed address (including its port) and six-digit pairing code, then tap **Sync now**.
3. Both devices merge existing diary entries. Repeating a sync preserves each entry and its marked-sent status. A fresh code opens a new encrypted session. Pairing expires after three minutes and closes after a successful sync or when dismissed. The network must allow direct connections between the devices.

Pairing is optional. The exchange includes diary entries only. Your address, draft letters and profile stay on their respective devices during sync.

Open **Status guide** beside the bill filters, or **What does this status mean?** on a bill, for definitions of the stages and procedural votes.

## Official data and refresh

- **Legislation.** [GovInfo Bill Status](https://www.govinfo.gov/bulkdata/BILLSTATUS) archives supply H.R. and S. measures, CRS summaries when available, sponsors, committees, action timelines, and linked floor votes. The bill record links back to Congress.gov. Badges distinguish a chamber’s passage, calendar placement, referrals, and failed procedural motions. When the source identifies a substitute title, the bill view displays it alongside the originating measure. After a Congress changes, refresh pulls the newly seated Congress and keeps the existing local records.
- **Directory.** [Office of the Clerk](https://clerk.house.gov/xml/lists/MemberData.xml), [House.gov](https://www.house.gov/representatives), and the [Senate’s contact feed](https://www.senate.gov/general/contact_information/senators_cfm.xml) supply sitting members and delegates, published phone numbers, Capitol office addresses, and official websites or contact links. A vacancy or district without a current office record may reduce the available contacts.
- **Court filings.** The first page of the [FISA Court’s public-filing index](https://www.fisc.uscourts.gov/public-filings) supplies recent filing titles and dates. The app opens the official filing externally. **Declassified opinions** in the FISA hub links to dated [ODNI releases](https://www.intelligence.gov/transparency) and the published documents.
- **Public comments.** The DMCA hub shows the Copyright Office’s Section 1201 proceeding, filing deadlines, and the official submission link. [Read the rulemaking notice](https://www.govinfo.gov/content/pkg/FR-2026-10-28/pdf/2026-21939.pdf).

On Linux the app refreshes on startup and every four hours while open, matching GovInfo’s stated bulk-update cadence. The first online refresh builds the offline text index. For the bundled Congress, the status archives are about 45 MB and the text archives are about 132 MB. The resulting SQLite cache takes roughly 390 MB. The bundled titles and summaries are available while the initial text download runs. Subsequent refreshes use conditional requests where the source provides cache validators. New actions in matched bills get an in-app badge and a notification when the session supports desktop notifications. A source failure leaves the previous cache available. Open the sync status to see refresh errors.

SQLite lives under `${XDG_DATA_HOME:-~/.local/share}/constituent/`. Enable the optional encrypted workspace under **Privacy**. The default workspace relies on filesystem protection. Public-data refresh requests do not carry profile data. Opening a draft or copying a letter passes the text to the chosen application or the system clipboard.

## Verify or refresh the snapshot

```sh
PYTHONPATH=src QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v
PYTHONPATH=src python tools/make_snapshot.py --congress 119
```

The application architecture keeps PySide6 at the interface boundary. The official-source parsers, refresh service, local cache, and letter renderer are pure Python.
