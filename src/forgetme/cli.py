"""ForgetMe's command interface. Sensitive values are entered in prompts, not flags."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from . import __version__
from .actions import add_listing, guided_search, visit_listing
from .browser import BrowserSession, BrowserUnavailable, scan_sites
from .models import OBSERVATIONS, Profile, clean_text
from .registry import load_sites, validate_site
from .store import Store, private_write


def prompt(label: str, default: str = "") -> str:
    value = input(f"{label}" + (" [Enter keeps saved value]" if default else "") + ": ").strip()
    return default if not value else ("" if value == "-" else value)


def split_values(value: str) -> list[str]:
    return [v.strip() for v in value.split(";") if v.strip()]


def edit_profile(store: Store) -> None:
    previous = store.profile()
    data = previous.to_dict() if previous else {}
    print("Profile stays on this Mac. Searches send your name and available location to selected sites.")
    print("Enter keeps an existing value; type - to clear an optional value. Lists use semicolons.")
    result = {}
    for key, label in (("full_name", "Full name"), ("city", "City (optional)"), ("state", "State abbreviation (optional)"),
                       ("aliases", "Other names (optional)"), ("previous_addresses", "Previous addresses (optional)"),
                       ("phones", "Phone numbers for local matching (optional)"), ("contact_email", "Email for removal forms (optional)")):
        default = data.get(key, "")
        result[key] = prompt(label, "; ".join(default) if isinstance(default, list) else default)
        if key in {"aliases", "previous_addresses", "phones"}:
            result[key] = split_values(result[key])
    store.save_profile(Profile(**result))
    print("Local profile saved.")


def print_listings(store: Store, sites: dict, *, due=False, rejected=False) -> None:
    rows = store.listings(due_only=due, include_rejected=rejected)
    print("ID  Site                 Match       Request               Last check        Due (UTC)")
    for row in rows:
        observation = (row["observation"] or "not checked")
        if row["observation"]:
            observation += " (" + row["observation_source"] + ")"
        print(f"{row['id']:<3} {clean_text(sites.get(row['site_id']).name if row['site_id'] in sites else row['site_id'], 20):<20} "
              f"{row['match_status']:<11} {row['request_status']:<21} {observation:<18} {(row['due_at'] or '—')[:10]}")
    if not rows:
        print("No listings yet." if not due else "No follow-ups due.")


def show_listing(store: Store, sites: dict, listing_id: int) -> dict:
    row = store.listing(listing_id)
    site = sites[row["site_id"]]
    print(f"Listing {row['id']} · {clean_text(site.name)}")
    print(clean_text(row["url"], 2000))
    print(clean_text(row["evidence"]))
    print(f"Match: {row['match_status']} | Request: {row['request_status']}")
    if row["observation"]:
        print(f"Last check: {row['observation']} ({row['observation_source']}, {row['observed_at']})")
    return row


async def wait_browser(message: str):
    print(clean_text(message, 2000))
    await asyncio.to_thread(input, "Use the browser, then press Enter here to finish this browser session: ")


def selected_sites(args, sites):
    ids = args.site or list(sites)
    if any(key not in sites for key in ids):
        raise ValueError("Unknown site ID. Run `forgetme sites` to list IDs.")
    return [sites[key] for key in dict.fromkeys(ids)]


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="forgetme", description="Local people-search discovery and removal assistant. No network activity on startup.")
    p.add_argument("--version", action="version", version=f"forgetme {__version__}")
    p.add_argument("--data-dir", type=Path, default=Path(os.environ.get("FORGETME_DATA_DIR", os.environ.get("UNEXIST_DATA_DIR", "private-data"))), help="private local directory (default: ./private-data)")
    commands = p.add_subparsers(dest="command")
    profile = commands.add_parser("profile", help="Create/edit the local profile")
    profile.add_argument("--show", action="store_true", help="Explicitly display saved personal details")
    sites = commands.add_parser("sites", help="List site capabilities, inspect instructions, or add a guided site")
    sites.add_argument("action", nargs="?", default="list", choices=["list", "show", "add", "probe"])
    sites.add_argument("id", nargs="?")
    sites.add_argument("--headless", action="store_true", help="For reachability probes only")
    scan = commands.add_parser("scan", help="Search supported sites; record guided fallback for other sites")
    scan.add_argument("--site", action="append", help="Site ID; repeat to select multiple sites")
    scan.add_argument("--guided", action="store_true", help="Open each search for manual interaction before parsing")
    scan.add_argument("--headless", action="store_true", help="Run automatic discovery without visible windows")
    add = commands.add_parser("add", help="Add a listing URL through a local prompt")
    add.add_argument("site", help="Site ID")
    review = commands.add_parser("review", help="Review or classify a candidate")
    review.add_argument("id", type=int, nargs="?")
    review.add_argument("--decision", choices=["confirmed", "rejected", "candidate"])
    remove = commands.add_parser("remove", help="Open removal instructions and assist in the browser")
    remove.add_argument("id", type=int)
    remove.add_argument("--record", choices=["submitted", "verification_needed", "broker_completed"], help="Record a completed manual step without opening a browser")
    check = commands.add_parser("check", help="Check a confirmed listing or record a manual observation")
    check.add_argument("id", type=int)
    check.add_argument("--observe", choices=OBSERVATIONS, help="Record what you observed manually")
    check.add_argument("--guided", action="store_true", help="Review in the browser and enter an observation")
    check.add_argument("--headless", action="store_true")
    status = commands.add_parser("status", help="Show saved listings, coverage and due work")
    status.add_argument("--due", action="store_true")
    status.add_argument("--rejected", action="store_true")
    history = commands.add_parser("history", help="Show the evidence trail for a listing")
    history.add_argument("id", type=int)
    reminders = commands.add_parser("reminders", help="Display or configure follow-up intervals")
    reminders.add_argument("--days", type=int, nargs=3, metavar=("FIRST", "SECOND", "RECURRING"))
    commands.add_parser("doctor", help="Check local setup without contacting websites")
    commands.add_parser("browser-install", help="Download Chromium into this Python environment")
    commands.add_parser("google", help="Print the official Google removal tool URL")
    return p


def run(args) -> int:
    if args.command == "browser-install":
        return subprocess.call([sys.executable, "-m", "playwright", "install", "chromium"])
    if args.command == "google":
        print("https://support.google.com/websearch/answer/9673730")
        print("Search-result removal is separate from removing the source page.")
        return 0
    store = Store(args.data_dir)
    sites = load_sites(store.data_dir)
    if args.command is None:
        from .tui import ForgetMeApp
        ForgetMeApp(store, sites).run()
    elif args.command == "profile":
        if args.show:
            print(json.dumps(store.profile().to_dict() if store.profile() else {}, indent=2, ensure_ascii=False))
        else:
            edit_profile(store)
    elif args.command == "sites":
        if args.action == "list":
            probes = store.probes()
            for site in sites.values():
                entries = "/".join(probes.get((site.id, kind), {}).get("outcome", "not checked") for kind in ("search", "removal"))
                print(f"{site.id:<18} {'experimental automatic + guided' if site.auto_discovery else 'guided':<32} flow: {site.last_validated or 'not validated'} · entries: {entries}")
            print("Reachability does not establish that discovery or removal works.")
        elif args.action == "show":
            if args.id not in sites:
                raise ValueError("Specify a valid site ID.")
            details = sites[args.id].to_dict()
            details["entry_probes"] = [entry for (site_id, _), entry in store.probes().items() if site_id == args.id]
            print(json.dumps(details, indent=2, ensure_ascii=False))
        elif args.action == "add":
            fields = {key: prompt(label) for key, label in (("id", "Site ID (lowercase/hyphens)"), ("name", "Display name"),
                ("domain", "Domain, without www"), ("search_url", "HTTPS search URL (optional {name}, {city}, {state} placeholders)"),
                ("removal_url", "Official HTTPS removal URL"), ("instructions", "Removal instructions"))}
            validate_site(fields)
            if fields["id"] in sites:
                raise ValueError("That site ID is already registered.")
            path = store.data_dir / "sites.json"
            extras = json.loads(path.read_text()) if path.exists() else []
            extras.append(fields)
            private_write(path, json.dumps(extras, indent=2) + "\n")
            print("Guided site added. It is available on the next dashboard refresh or CLI command.")
        else:
            chosen = [sites[args.id]] if args.id in sites else list(sites.values())
            if args.id and args.id not in sites:
                raise ValueError("Unknown site ID.")

            async def probe():
                async with BrowserSession(store.data_dir, headless=args.headless) as browser:
                    for site in chosen:
                        for kind in ("search", "removal"):
                            outcome = await browser.probe(site, kind)
                            store.record_probe(site.id, kind, outcome)
                            print(f"{site.id}: {kind} entry {outcome}", flush=True)
            asyncio.run(probe())
            print("Public entry points only; no profile was sent. Reachability is not workflow validation.")
    elif args.command == "scan":
        chosen = selected_sites(args, sites)
        print("Searching selected sites sends your saved name(s) and applicable city/state. Matches need your review.")
        if args.guided:
            async def guided():
                for site in chosen:
                    outcome, count = await guided_search(store, site, wait_browser)
                    print(f"{site.id}: {outcome} ({count} candidates)")
            asyncio.run(guided())
        else:
            asyncio.run(scan_sites(store, chosen, lambda site, outcome, count: print(f"{site}: {outcome} ({count} candidates)", flush=True), headless=args.headless))
    elif args.command == "add":
        if args.site not in sites:
            raise ValueError("Unknown site ID.")
        print(f"Saved candidate #{add_listing(store, sites[args.site], prompt('Listing URL'))}. Review it before removal.")
    elif args.command == "review":
        if args.id is None:
            print_listings(store, sites)
        else:
            show_listing(store, sites, args.id)
            decision = args.decision or prompt("Decision: confirmed, rejected, or candidate (leave unchanged with Enter)")
            if decision:
                store.review(args.id, decision)
                print("Match decision saved.")
    elif args.command == "remove":
        row = store.listing(args.id)
        if args.record:
            store.record_request(args.id, args.record)
        else:
            show_listing(store, sites, args.id)
            print("Keep the listing URL above available to paste into the official form.")
            profile = store.profile()
            if profile and profile.contact_email:
                print("Removal email (for copying): " + profile.contact_email)
            asyncio.run(visit_listing(store, sites[row["site_id"]], row, wait_browser, removal=True))
            status = prompt("Record submitted, verification_needed, broker_completed, or Enter for no change")
            if status:
                store.record_request(args.id, status)
        print("Saved history retained. Submission is not proof of removal.")
    elif args.command == "check":
        row = store.listing(args.id)
        if row["match_status"] != "confirmed":
            raise ValueError("Confirm that the listing is yours first.")
        site = sites[row["site_id"]]
        if args.observe:
            store.record_observation(args.id, args.observe, "user")
        elif args.guided:
            asyncio.run(visit_listing(store, site, row, wait_browser, removal=False))
            store.record_observation(args.id, prompt("Observation: present, absent, or unresolved"), "user")
        else:
            profile = store.profile()
            if not profile:
                raise ValueError("Create a profile before automatic checking.")
            if not site.accepts_listing(row["url"]):
                raise ValueError("Saved listing URL does not belong to this site.")

            async def check():
                async with BrowserSession(store.data_dir, headless=args.headless) as browser:
                    return await browser.check(site, profile, row["url"])
            store.record_observation(args.id, asyncio.run(check()), "automatic")
        row = store.listing(args.id)
        print(f"Last check: {row['observation']} ({row['observation_source']}). Next due: {row['due_at'][:10]} UTC.")
    elif args.command == "status":
        print_listings(store, sites, due=args.due, rejected=args.rejected)
        for site_id, scan in store.latest_scans().items():
            print(f"{site_id}: {scan['outcome']} · {scan['detail'] or 'Unfinished scan; retry when ready.'}")
    elif args.command == "history":
        store.listing(args.id)
        for event in store.history(args.id):
            print(f"{event['at']}  {event['source']:<10} {event['kind']}")
    elif args.command == "reminders":
        if args.days:
            store.set_reminders(*args.days)
        print("Follow-up intervals (days):", *store.reminders())
        print("Changes apply when scheduling the next observation or request; existing due dates are retained.")
    elif args.command == "doctor":
        from playwright.sync_api import sync_playwright
        print("Python virtual environment:", "yes" if sys.prefix != sys.base_prefix else "no (recommended)")
        print("Data directory mode:", oct(store.data_dir.stat().st_mode & 0o777))
        print("Database mode:", oct(store.path.stat().st_mode & 0o777))
        print("Profile:", "saved" if store.profile() else "not configured")
        print("Sites:", len(sites))
        with sync_playwright() as pw:
            print("Chromium:", "installed" if Path(pw.chromium.executable_path).exists() else "missing; run forgetme browser-install")
        print("No websites contacted.")
    return 0


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        return run(args)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Previously saved work is retained.", file=sys.stderr)
        return 130
    except (ValueError, BrowserUnavailable) as error:
        # These exceptions contain only intentionally safe application messages.
        message = str(error) if not isinstance(error, json.JSONDecodeError) else "Invalid JSON configuration. Check private-data/sites.json."
        print("forgetme: " + clean_text(message, 400), file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error):
        print("forgetme: Local data could not be accessed. Check permissions and available disk space.", file=sys.stderr)
        return 1
    except Exception:
        # Do not dump website responses, profile values or browser session paths.
        print("forgetme: Operation could not finish. Saved work is retained. Check setup with `forgetme doctor`.", file=sys.stderr)
        return 1
