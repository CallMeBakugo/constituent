"""Refresh the public cache with conditional requests to official sources."""

from datetime import date

from .bill_text import archive_url as text_archive_url
from .sources import (
    FISC_OPINIONS, GPO, HOUSE_SITES, HOUSE_XML, SENATE_XML, bills_from_archive, court_filings,
    fetch, house_members, senate_members,
)
from .store import now


def current_congress(today=None):
    today = today or date.today()
    year = today.year - int(today.year % 2 == 1 and (today.month, today.day) < (1, 3))
    return (year - 1789) // 2 + 1


def archive_url(congress, kind):
    return f"{GPO}/{congress}/{kind}/BILLSTATUS-{congress}-{kind}.zip"


def sessions_for(congress):
    first_year = 1789 + (congress - 1) * 2
    return (1, 2) if date.today().year > first_year else (1,)


def refresh_bill_text(store, congress, progress, checked):
    errors = []
    for session in sessions_for(congress):
        for kind, chamber in (("hr", "House"), ("s", "Senate")):
            url = text_archive_url(congress, session, kind)
            progress(f"Checking {chamber.lower()} bill text · session {session}…")
            source = f"{chamber} bill text · {congress}th Congress, session {session}"
            try:
                key = "text-dates-v2:" + url
                archive, validators = fetch(url, store.get_setting(key))
                if archive is not None:
                    with store.connect() as db:
                        db.execute("BEGIN IMMEDIATE")
                        store.write_bill_text(db, archive)
                        store.set_setting(key, validators, db)
                checked.append(source)
            except Exception as error:
                errors.append(f"{source} — {error}")
    return errors


def refresh(store, progress=lambda message: None, completion=lambda done, total: None):
    store.set_setting("refresh_report", {"state": "started", "time": now()})
    checked = []
    congress = current_congress()
    errors = []
    congresses = sorted(store.cached_congresses() | {congress}, reverse=True)
    total = 5 + sum(2 * len(sessions_for(c)) for c in congresses)
    started = 0

    def step(message):
        nonlocal started
        completion(started, total)
        progress(message)
        started += 1

    for cached_congress in congresses:
        errors.extend(refresh_bill_text(store, cached_congress, step, checked))
    count = 0
    for kind, chamber in (("hr", "House"), ("s", "Senate")):
        url = archive_url(congress, kind)
        step(f"Checking {chamber.lower()} bills…")
        try:
            key = "legislative-stages-v2:" + url
            archive, validators = fetch(url, store.get_setting(key))
            if archive is not None:
                bills = bills_from_archive(archive)
                with store.connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    new_actions = store.write_bills(db, bills, notify=True)
                    store.set_setting(key, validators, db)
                count += new_actions
            checked.append(f"{chamber} bills")
        except Exception as error:
            errors.append(f"{chamber} bills — {error}")
    step("Checking House directory…")
    try:
        roster, _ = fetch(HOUSE_XML)
        page, _ = fetch(HOUSE_SITES)
        members = house_members(roster, page)
        with store.connect() as db:
            store.write_members(db, members)
        checked.append("House directory")
    except Exception as error:
        errors.append(f"House directory — {error}")
    step("Checking Senate directory…")
    try:
        roster, validators = fetch(SENATE_XML, store.get_setting(SENATE_XML))
        if roster is not None:
            members = senate_members(roster)
            with store.connect() as db:
                store.write_members(db, members)
                store.set_setting(SENATE_XML, validators, db)
        checked.append("Senate directory")
    except Exception as error:
        errors.append(f"Senate directory — {error}")
    step("Checking FISA Court filings…")
    try:
        page, validators = fetch(FISC_OPINIONS, store.get_setting(FISC_OPINIONS))
        if page is not None:
            filings = court_filings(page)
            with store.connect() as db:
                store.set_setting("court_filings", filings, db)
                store.set_setting(FISC_OPINIONS, validators, db)
        checked.append("FISA Court filings")
    except Exception as error:
        errors.append(f"FISA Court filings — {error}")
    finished = now()
    with store.connect() as db:
        store.set_setting("refresh_report", {"state": "finished", "time": finished,
                          "ok": checked, "failed": errors, "new_actions": count}, db)
        if not errors:
            store.set_setting("last_sync", finished, db)
    completion(total, total)
    return count, errors
