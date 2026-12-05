# Security and privacy

Use **Privacy → Encrypt workspace** to protect the local database. Encryption is optional. Existing installs continue to open until their owner enables it. For the strongest separation from the phone credential, choose a long, unique app password and turn off **Remember until restart**.

## What the vault covers

The vault encrypts the SQLite workspace, including profile, saved address, diary, custom hubs, activity, watches, indexes and cached lookups. SQLCipher also encrypts journal pages. SQLite temporary storage is in memory. When enabling the vault, the app checkpoints the old database, exports to an encrypted staging file, checks table counts and database integrity, and replaces the original atomically. If interrupted before replacement, the old database may still be plaintext. Reopen with the original credential to finish. Plan for free space roughly equal to the database size. Existing app letter templates move into the vault and remain editable in Privacy.

A locked workspace refuses new connections, interrupts active statements, and drops the app’s working database key. Android screen-off and the explicit lock action trigger this transition. Linux listens for freedesktop and GNOME screensaver signals and logind session lock requests. Desktop locker integrations vary. Use **Lock now and end remembered session** before leaving a system with an untested locker.

- **Strong password.** A random 256-bit database key is wrapped with AES-256-GCM under a salted scrypt key. The password minimum is 12 characters. Scrypt uses N=65536, r=8, p=1. A copied vault permits offline guesses against a weak password.
- **Android device credential.** Android confirms the screen credential and gates use of an Android Keystore AES key. Changing or removing device credentials can invalidate keys.
- **Android primary PIN.** A four-digit PIN protects an envelope which is also wrapped with a non-exportable Android Keystore key restricted to the unlocked phone. The PIN has 10,000 possibilities. Its theft resistance depends heavily on the device and OS. Hardware backing varies by device.
- **Remember until restart.** The current process retains an encrypted session envelope. Android Keystore gates the random session secret on device unlock. Linux stores its session secret in the kernel process keyring. A password user can add a four-digit quick PIN to that session. Five failed quick PINs discard the session. App exit, force-stop, OS process reclamation, logout or reboot can end the session. A new session requires the primary credential. Explicit Lock now ends it immediately. If the OS session protection is unavailable, the app requires the primary credential again.

There is no server recovery key. Encryption cannot protect an already-open workspace from a compromised OS, guarantee erasure of RAM, or remove old backups, filesystem snapshots, flash remnants or copies in other apps. Android backup and extraction rules exclude app data. The Android window requests screenshot and recents protection. Only the user should decide whether to rely on an individual device. The application and its pairing protocol integration have not received an independent security audit.

## Information that leaves the device

| Action | Destination and data |
| --- | --- |
| Browse, search, preview a letter, state and ZIP lookup | Runs from the local database and bundled public maps and rosters. |
| Refresh public records | Government publication servers receive normal HTTPS request metadata and source identifiers. |
| Look up a contact or votes in a draft | Only after pressing the corresponding button. The selected office site or the chamber vote server receives a request. |
| Choose address for Census lookup | The confirmation names geocoding.geo.census.gov. Pressing Send transmits the supplied address. Saving the address and result is a separate checkbox. |
| Hand off a letter | The selected email app receives the draft or the browser opens a contact site. Clipboard copies are marked sensitive on Android. Constituent tries to clear its own copy after 60 seconds. Foreground restrictions, process death, third-party keyboards and clipboard history can retain it. |
| Manual diary sync | One desktop listens on the selected LAN interface for up to three minutes. The phone connects to the entered local address. Both exchange diary records and random deletion IDs over an authenticated encrypted channel. No account or discovery service. |

**Offline mode** blocks new in-app public internet requests and redirects. Active reads check the setting between chunks. External browser and email handoffs use those applications’ own networking. The separate, explicitly initiated LAN exchange remains available. Web handoffs require HTTPS and local office buttons display their destination hostname. The chosen browser controls subsequent navigation.

Diary recording is opt-in. Existing entries are preserved after upgrade. Delete entries individually, forget the profile or erase personal records in Privacy. A deletion marker is a random entry ID without bill, office, date or position. It prevents a previously paired device restoring that entry. A remote copy stays there until its next successful manual sync. Uninstalling or removing the entire application data directory also removes local markers. Pair only with a device you intend to trust with the diary.

## Pairing design

Each invitation uses a fresh uniformly random six-digit code. BoringSSL SPAKE2 authenticates the low-entropy secret using role-specific identities. Both sides confirm the key over a versioned transcript before sending diary records. HMAC-SHA256 with distinct purpose and role labels derives the confirmation and traffic keys. Authenticated records use AES-256-GCM with separate keys in each direction and unique message numbers. The listener closes on success, cancellation, expiry or three failed connections. The phone and desktop must both use version 3. A LAN observer can still see device addresses, timing and approximate transfer sizes.

## Verify a release

From the corresponding source tag, run `python tools/verify_release.py /path/to/downloads --apksigner /path/to/apksigner` to check all released hashes, the component inventory, the signer and the APK application source. Download every release asset for that check.

1. Download the APK, Linux wheels, source archive, CycloneDX inventory and SHA256SUMS from the same tag. Run `sha256sum -c SHA256SUMS` in that directory. This detects different bytes. Compare the signing fingerprint with a previously trusted copy.
2. Run `apksigner verify --verbose --print-certs constituent-3.0.0-arm64-v8a.apk`. The expected SHA-256 signer since 2.1.1 is `8d32d8e2a2f9d8d0b4c2b9a63eaf0d3e93de3ef4aa92317f60167b2b1e46fd08`. Version 2.0 used a different signer. Check the package ID `org.constituent.constituent` and version code 30000 with `aapt dump badging`.
3. Inspect the APK with unzip. `assets/private.tar` contains the shipped application source. `lib/arm64-v8a/libpybundle.so` is a compressed Python bundle. Compare native payload hashes with the inventory. The Android build guide identifies the pinned bootstrap, source archives, build flags and unsigned assembly steps.
4. With a synthetic profile, diary and custom hub, enable encryption, lock the phone and reopen it. Try the quick PIN after a reboot or force-stop. Confirm it requires the primary credential. On a disposable test instance, ordinary SQLite should fail to read the database. With the primary credential, the diary and bill-text search should still work. Try cancelling pairing, entering a wrong code and deleting an entry before a two-way sync.
5. Build and install the Linux wheel, then run `QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v` from the source checkout. The integration tests use a loopback listener and the Linux process keyring. For a local source checkout used directly via PYTHONPATH, build the native wrapper first as described in the Android build guide.

For vulnerability reports, use GitHub private vulnerability reporting when available. Otherwise open an issue asking for a private reporting channel. Omit addresses, political activity, vault files, credentials and signing keys from public issues.
