# ForgetMe

A local terminal assistant for finding and removing your public people-search listings. Your profile and history stay on your Mac. Search and removal actions necessarily send information to the websites you use.

ForgetMe helps with discovery, candidate review, official removal flows, and follow-ups. **It does not guarantee deletion or erase government public records.** Submitting a request, receiving broker confirmation, and checking that a listing is absent are recorded separately.

## Start here

This checkout already has a `.venv` with the application, test dependencies, and Chromium installed. From this directory:

```sh
source .venv/bin/activate
forgetme
```

Press **p** to enter your profile locally. Name is required; city/state help distinguish matches. Optional phones and previous addresses are used for local comparison with candidate previews, not added to discovery URLs. Optional removal email is shown only when you explicitly start a removal. Other names are included in automated searches.

The dashboard has **Sites**, **Listings**, and **Due** tabs. Choose a site and press **s** to attempt discovery, or **g** to interact with its search page in Chromium. In Listings, review the candidate evidence and press **c** to confirm a match or **x** to reject it. **r** opens the official removal workflow; **u** records a step you completed; **k** attempts a listing check; **h** shows history. **n** adds a URL manually. Press **q** to quit.

Website pages are untrusted: check the domain before entering personal information. ForgetMe does not submit opt-outs for you. Complete CAPTCHAs, verification, and final submission yourself. In an assisted session, return to the terminal and choose **Finished browser step** before recording the result. Closing that dialog closes the assisted browser session.

## CLI examples

Commands keep personal details out of shell arguments; profile and URL entry use prompts.

```sh
forgetme profile
forgetme sites
forgetme sites show whitepages
forgetme scan --site whitepages
forgetme scan --site whitepages --guided
forgetme scan                       # tries four adapters; records guided fallback for six
forgetme add whitepages             # prompts for a listing URL
forgetme review
forgetme review 1 --decision confirmed
forgetme remove 1                   # opens browser, then asks which step you completed
forgetme remove 1 --record verification_needed
forgetme remove 1 --record broker_completed
forgetme check 1
forgetme check 1 --guided
forgetme check 1 --observe absent    # only after you checked the listing yourself
forgetme status --due
forgetme history 1
forgetme reminders --days 7 30 90
forgetme doctor                    # offline setup check
forgetme google                    # prints the separate Google removal tool URL
```

IDs in these examples refer to your saved listings. `remove --record` only saves a step; it does not contact a broker. `profile --show` explicitly displays saved identifying details, so avoid it in shared terminals or captured sessions.

Automatic checks are conservative. A CAPTCHA, redirect, missing parser, or HTTP 404 produces **unresolved**, not absent. The initial adapters do not have validated website absence markers; manually observed absence is supported for every site. Only a recognizable listing card with your name supports an automatic present observation. Confirmed absence of one saved URL does not prove there are no other listings.

## Coverage and current limits

| Site | Discovery | Removal |
| --- | --- | --- |
| Whitepages | Experimental automatic + guided | Guided |
| Spokeo | Experimental automatic + guided | Guided |
| TruePeopleSearch | Experimental automatic + guided | Guided |
| FastPeopleSearch | Experimental automatic + guided | Guided |
| BeenVerified | Guided | Guided |
| PeopleFinders | Guided | Guided |
| Intelius | Guided | Guided |
| US Search | Guided | Guided |
| Radaris | Guided | Guided |
| ThatsThem | Guided | Guided |

The four parsers have synthetic fixtures and real-Chromium tests against intercepted fixture pages. **Their production discovery flows have not been validated against a real person's profile.** Sites may block automation or change layouts. Unrecognized pages remain unresolved, with guided searching and manual URL entry available. Automatic discovery reads visible first-page results only; it does not purchase reports or search the entire web. Guided searches use your primary name; search other names manually if needed.

`forgetme sites probe --headless` checks public home/removal entry pages without sending your profile. It stores reachability results locally; a reachable page does not mean its search, identity verification, or removal flow works. `sites show` exposes flow-validation status, which remains unset until a flow is actually validated. Do not count shared ownership of multiple sites as proof that one request covers all of them.

## Add sites without changing code

Run `forgetme sites add` for prompts, or create `private-data/sites.json` containing a JSON list:

```json
[
  {
    "id": "example-directory",
    "name": "Example Directory",
    "domain": "example.com",
    "search_url": "https://example.com/search?name={name}&city={city}&state={state}",
    "removal_url": "https://example.com/privacy",
    "instructions": "Find your own listing, save its URL, and follow the official opt-out process."
  }
]
```

The example is illustrative, not a real directory. IDs must be unique. Search URLs must belong to the configured domain; listing URLs are checked against it too. Removal portals can be hosted on another domain, so verify those links using the broker's official website. Templates support `{name}`, `{first}`, `{last}`, `{city}`, `{state}`, `{state_lower}`, `{location}`, `{name_slug}`, `{city_slug}`, and `{location_slug}`. Values are URL encoded. Custom sites get guided workflows immediately; automatic discovery requires a Python adapter. Press Refresh after editing configuration while the TUI is running.

## Local data and privacy

Renamed from Unexist: existing local history and installed Chromium are reused in place. `FORGETME_DATA_DIR` is the current environment variable; the previous `UNEXIST_DATA_DIR` remains a fallback. No private files need to be moved.

- The default data directory is `./private-data`, relative to your working directory. Run from this checkout, or use `forgetme --data-dir /absolute/path ...` / `FORGETME_DATA_DIR` consistently.
- The directory has mode `0700`; the database and custom configuration written by ForgetMe have mode `0600`. The browser session is isolated under that directory. It is protected by your Mac account, **not application encryption**. Other processes running as your account may read it.
- `.venv/`, private data, SQLite files, environment files, and preview artifacts are excluded from Git. If you choose a different data directory inside a repository, add that location to its ignore rules before using it. Do not force-add personal files.
- No telemetry, cloud database, external AI, mailbox integration, background daemon, or automatic removal submission is included. Websites can make their own third-party requests inside the browser. Chromium may cache pages inside the private browser session; ForgetMe does not deliberately save screenshots or raw page captures.
- Routine status/error output avoids your profile. Candidate evidence and explicitly opened profile/removal screens contain personal details by design. There is no automatic clipboard copying.
- Rejected URLs remain as suppression records, with their preview text cleared, so repeat scans do not keep suggesting them. Restarting preserves candidates, decisions, request steps, and observations. Interrupted scans remain incomplete.
- Reminders are displayed when you open the app. Defaults are 7 and 30 days after submission and 90 days after a checked absence. Unresolved checks remain due. These are reminders, not legal deadlines. Changing intervals applies to future scheduling; existing dates are retained.

Keep local backups according to your own privacy preferences. To reset everything, quit ForgetMe and remove the private data directory yourself. No personal information needs to be entered into an AI chat to use this app.

## Recreate the environment

Python 3.11+ is required. The first release was tested on macOS with Python 3.13.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install -e . --no-deps
.venv/bin/forgetme browser-install
source .venv/bin/activate
forgetme doctor
forgetme
```

Python packages and Chromium binaries live inside `.venv` (unless you explicitly override Playwright's browser path). Installs download dependencies; ordinary app startup is offline. `requirements.lock` pins the tested runtime and development dependencies. Builds use setuptools in pip's isolated build environment.

## Development and checks

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q -m 'not browser'  # without a Chromium installation
```

The tests use synthetic identities. Browser tests intercept website requests and do not submit forms or contact real brokers. The suite covers candidate matching, duplicate/rejected persistence, explicit evidence, partial scans, reminders, URL validation, file permissions, CLI diagnostics, TUI interactions, and Chromium extraction/session locking. Browser launch can require additional permissions in restricted execution environments.

The implementation is split into models/registry, private storage, browser/workflows, and CLI/TUI interfaces. Both interfaces share the same persistence and workflow functions.

Background reading: [FTC on people-search opt-outs](https://consumer.ftc.gov/articles/what-know-about-people-search-sites-sell-your-information), [Google's separate search-removal policy](https://support.google.com/websearch/answer/9673730).
