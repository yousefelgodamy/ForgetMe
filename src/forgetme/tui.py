"""Keyboard-first dashboard. Browser work runs only in explicitly started workers."""

from __future__ import annotations

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Footer, Header, Input, Label, Select, Static, TabbedContent, TabPane

from .actions import add_listing, guided_search, visit_listing
from .browser import BrowserSession, BrowserUnavailable, scan_sites
from .models import Profile, clean_text
from .registry import load_sites
from .store import Store


class FormScreen(ModalScreen):
    BINDINGS = [("escape", "cancel", "Cancel")]

    def action_cancel(self):
        self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed):
        if event.button.id == "cancel":
            self.dismiss(None)
        elif event.button.id == "save":
            try:
                self.submit()
            except ValueError as error:
                self.query_one("#error", Static).update(clean_text(str(error)))


class ProfileScreen(FormScreen):
    FIELDS = [("full_name", "Full name"), ("city", "City"), ("state", "State (two letters)"),
              ("aliases", "Other names · separate with semicolons"),
              ("previous_addresses", "Previous addresses · separate with semicolons"),
              ("phones", "Phones for local matching · separate with semicolons"),
              ("contact_email", "Email for removal forms")]

    def __init__(self, profile):
        super().__init__()
        self.values = profile.to_dict() if profile else {}

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label("Your local profile", classes="dialog-title")
            yield Static("Saved on this Mac. Scans send name(s) and applicable city/state to selected sites.", classes="muted", markup=False)
            with VerticalScroll(id="form-fields"):
                for key, label in self.FIELDS:
                    value = self.values.get(key, "")
                    yield Label(label)
                    yield Input("; ".join(value) if isinstance(value, list) else value, id="field-" + key)
            yield Static("", id="error", markup=False)
            with Horizontal(classes="dialog-buttons"):
                yield Button("Save locally", id="save", variant="primary")
                yield Button("Cancel", id="cancel")

    def submit(self):
        values = {key: self.query_one("#field-" + key, Input).value for key, _ in self.FIELDS}
        for key in ("aliases", "previous_addresses", "phones"):
            values[key] = [v.strip() for v in values[key].split(";") if v.strip()]
        self.dismiss(Profile(**values))


class AddListingScreen(FormScreen):
    def __init__(self, sites, selected):
        super().__init__()
        self.sites, self.selected = sites, selected

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label("Add a listing", classes="dialog-title")
            yield Label("Website")
            yield Select([(Text(site.name), site.id) for site in self.sites.values()], value=self.selected, allow_blank=False, id="site-select")
            yield Label("Public listing URL · HTTPS")
            yield Input(placeholder="Paste the URL of your listing", id="listing-url")
            yield Static("New listings need your identity confirmation before removal.", classes="muted", markup=False)
            yield Static("", id="error", markup=False)
            with Horizontal(classes="dialog-buttons"):
                yield Button("Add candidate", id="save", variant="primary")
                yield Button("Cancel", id="cancel")

    def submit(self):
        site_id = self.query_one("#site-select", Select).value
        url = self.query_one("#listing-url", Input).value.strip()
        if not self.sites[site_id].accepts_listing(url):
            raise ValueError("Use an HTTPS listing URL on the selected website's domain.")
        self.dismiss((site_id, url))


class UpdateScreen(FormScreen):
    OPTIONS = [
        ("Choose a step you completed", "none"),
        ("Request submitted", "request:submitted"),
        ("Waiting for email / phone verification", "request:verification_needed"),
        ("Broker reported completion", "request:broker_completed"),
        ("I checked: listing is present", "observation:present"),
        ("I checked: listing is absent", "observation:absent"),
        ("I checked: result is unresolved", "observation:unresolved"),
    ]

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label("Record what happened", classes="dialog-title")
            yield Static("Broker completion and a checked absence are separate evidence. These updates are recorded as your observations.", markup=False)
            yield Select(self.OPTIONS, value="none", allow_blank=False, id="step")
            yield Static("", id="error", markup=False)
            with Horizontal(classes="dialog-buttons"):
                yield Button("Save step", id="save", variant="primary")
                yield Button("No change", id="cancel")

    def submit(self):
        value = self.query_one("#step", Select).value
        if value == "none":
            raise ValueError("Choose the step you completed, or select No change.")
        self.dismiss(value)


class BrowserScreen(FormScreen):
    def __init__(self, message: str, listing_url="", email=""):
        super().__init__()
        self.message, self.listing_url, self.email = message, listing_url, email

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label("Continue in the browser", classes="dialog-title")
            with VerticalScroll(classes="browser-details"):
                yield Static(self.message, markup=False)
                if self.listing_url:
                    yield Label("Listing URL · select text to copy")
                    yield Input(self.listing_url, id="copy-url", select_on_focus=True)
                if self.email:
                    yield Label("Removal email · select text to copy")
                    yield Input(self.email, id="copy-email", select_on_focus=True)
                yield Static("Complete the website's verification and submission yourself. When finished, return here. Finishing this window closes the assisted browser session.", classes="muted", markup=False)
            with Horizontal(classes="dialog-buttons"):
                yield Button("Finished browser step", id="save", variant="primary")

    def submit(self):
        self.dismiss(True)


class HistoryScreen(FormScreen):
    def __init__(self, events):
        super().__init__()
        self.events = events

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label("Evidence history", classes="dialog-title")
            with VerticalScroll(classes="browser-details"):
                yield Static("\n".join(f"{row['at']}  {row['source']}\n  {row['kind']}" for row in self.events) or "No events yet.", markup=False)
            yield Button("Close", id="cancel")


class ForgetMeApp(App):
    TITLE = "ForgetMe"
    SUB_TITLE = "local privacy assistant"
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    Screen { background: #0e1620; color: #d8e3ec; }
    Header { background: #152535; }
    #hero { padding: 1 2 0 2; color: #64dac5; height: 3; text-style: bold; }
    #summary { padding: 0 2 1 2; height: 3; color: #9db5c8; }
    #toolbar { height: 3; padding: 0 2; }
    Button { min-width: 12; margin-right: 1; }
    TabbedContent { height: 1fr; padding: 0 1; }
    TabPane { padding: 0 1; }
    DataTable { height: 1fr; min-height: 5; background: #101d29; }
    DataTable > .datatable--header { background: #20384b; color: #bde8df; }
    DataTable > .datatable--cursor { background: #25515a; color: #ffffff; }
    .actions { height: 3; margin: 1 0 0 0; }
    #detail { height: 7; padding: 1 2; background: #162838; margin: 0 2; }
    #activity { height: 2; padding: 0 2; color: #84cdbf; }
    Footer { background: #152535; }
    FormScreen { align: center middle; background: #06101bc9; }
    #dialog { width: 84; max-width: 96%; height: auto; max-height: 92%; background: #162838; border: round #64dac5; padding: 1 2; }
    .dialog-title { color: #64dac5; text-style: bold; margin-bottom: 1; }
    #form-fields { height: auto; max-height: 24; }
    #dialog Input, #dialog Select { margin-bottom: 1; }
    #dialog Static { height: auto; margin-bottom: 1; }
    #error { color: #ffb09f; }
    .muted { color: #9db5c8; }
    .dialog-buttons { height: 3; margin-top: 1; }
    .browser-details { height: auto; max-height: 20; }
    """
    BINDINGS = [
        Binding("p", "profile", "Profile"), Binding("s", "scan", "Scan site"),
        Binding("g", "guided", "Guided search"), Binding("n", "add", "Add listing"),
        Binding("c", "confirm", "Confirm"), Binding("x", "reject", "Reject"),
        Binding("r", "remove", "Remove"), Binding("k", "check", "Check"),
        Binding("u", "update", "Record step"), Binding("h", "history", "History"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, store: Store, sites: dict):
        super().__init__()
        self.store, self.sites = store, sites
        self.site_keys = list(sites)
        self.listing_rows = {}
        self.busy = False

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("FORGETME  /  YOUR INFORMATION, UNDER YOUR CONTROL", id="hero", markup=False)
        yield Static("", id="summary", markup=False)
        with Horizontal(id="toolbar"):
            yield Button("Profile", id="profile")
            yield Button("Scan all", id="scan-all", variant="primary")
            yield Button("Add listing", id="add")
            yield Button("Refresh", id="refresh")
        with TabbedContent(initial="sites-tab", id="tabs"):
            with TabPane("Sites", id="sites-tab"):
                yield DataTable(id="sites-table", cursor_type="row", zebra_stripes=True)
                with Horizontal(classes="actions"):
                    yield Button("Scan selected", id="scan")
                    yield Button("Guided search", id="guided")
            with TabPane("Listings", id="listings-tab"):
                yield DataTable(id="listings-table", cursor_type="row", zebra_stripes=True)
                with Horizontal(classes="actions"):
                    yield Button("Confirm yours", id="confirm")
                    yield Button("Reject", id="reject")
                    yield Button("Remove", id="remove", variant="primary")
                    yield Button("Check", id="check")
                    yield Button("Record step", id="update")
            with TabPane("Due", id="due-tab"):
                yield DataTable(id="due-table", cursor_type="row", zebra_stripes=True)
                with Horizontal(classes="actions"):
                    yield Button("Check listing", id="due-check")
                    yield Button("Record step", id="due-update")
                    yield Button("History", id="due-history")
        yield Static("", id="detail", markup=False)
        yield Static("Ready. No websites contacted until you start a browser action.", id="activity", markup=False)
        yield Footer()

    def on_mount(self):
        self.query_one("#sites-table", DataTable).add_columns("Site", "Discovery", "Last search", "Candidates", "Entry checks", "Flow validated")
        for table_id in ("listings-table", "due-table"):
            self.query_one("#" + table_id, DataTable).add_columns("ID", "Site", "Match", "Request", "Last check", "Due UTC")
        self.refresh_data()

    def message(self, text):
        self.query_one("#activity", Static).update(clean_text(text, 300))

    def refresh_data(self):
        try:
            self.sites = load_sites(self.store.data_dir)
        except (ValueError, TypeError, OSError):
            self.message("Custom site configuration could not be read; previous registry retained.")
        self.site_keys = list(self.sites)
        scans = self.store.latest_scans()
        probes = self.store.probes()
        table = self.query_one("#sites-table", DataTable)
        cursor = table.cursor_row
        table.clear()
        for site in self.sites.values():
            scan = scans.get(site.id, {})
            entries = "/".join(probes.get((site.id, kind), {}).get("outcome", "—") for kind in ("search", "removal"))
            table.add_row(Text(site.name), "auto · experimental" if site.auto_discovery else "guided", scan.get("outcome", "not searched"),
                          str(scan.get("candidate_count", "—")), entries, site.last_validated or "not validated", key=site.id)
        table.move_cursor(row=min(cursor, max(0, len(self.sites) - 1)))
        for table_id, due in (("listings-table", False), ("due-table", True)):
            table = self.query_one("#" + table_id, DataTable)
            cursor = table.cursor_row
            table.clear()
            rows = self.store.listings(due_only=due)
            self.listing_rows[table_id] = rows
            for row in rows:
                site = self.sites.get(row["site_id"])
                observation = row["observation"] or "not checked"
                if row["observation"]:
                    observation += " · " + row["observation_source"]
                table.add_row(str(row["id"]), Text(site.name if site else row["site_id"]), row["match_status"],
                              row["request_status"], observation, (row["due_at"] or "—")[:10], key=str(row["id"]))
            table.move_cursor(row=min(cursor, max(0, len(rows) - 1)))
        rows = self.store.listings()
        pending = sum(row["match_status"] == "candidate" for row in rows)
        self.query_one("#summary", Static).update(
            f"{len(self.sites)} sites  ·  {pending} candidates to review  ·  {len(self.store.listings(due_only=True))} follow-ups due  ·  "
            + ("profile saved locally" if self.store.profile() else "start with Profile [p]"))
        self.update_detail()

    def selected_site(self):
        index = self.query_one("#sites-table", DataTable).cursor_row
        return self.sites[self.site_keys[min(index, len(self.site_keys) - 1)]]

    def selected_listing(self):
        active = self.query_one("#tabs", TabbedContent).active
        table_id = "due-table" if active == "due-tab" else "listings-table"
        if active == "sites-tab":
            self.message("Select a listing in the Listings or Due tab first.")
            return None
        index = self.query_one("#" + table_id, DataTable).cursor_row
        rows = self.listing_rows.get(table_id, [])
        if index >= len(rows):
            self.message("No listing selected. Add a listing or run discovery first.")
            return None
        return self.store.listing(rows[index]["id"])

    def update_detail(self):
        active = self.query_one("#tabs", TabbedContent).active
        if active == "sites-tab":
            site = self.selected_site()
            text = f"{site.name} · {site.validation}\n{site.instructions}"
        else:
            table_id = "due-table" if active == "due-tab" else "listings-table"
            rows = self.listing_rows.get(table_id, [])
            index = self.query_one("#" + table_id, DataTable).cursor_row
            if index < len(rows):
                row = rows[index]
                observation = f"{row['observation']} ({row['observation_source']}, {row['observed_at']})" if row['observation'] else "not checked"
                text = f"Listing #{row['id']} · {row['url']}\n{row['evidence']}\nLast check: {observation}. Broker completion is tracked separately."
            else:
                text = "No follow-ups due." if active == "due-tab" else "Candidates appear here after discovery. Use Add listing for any supported site."
        self.query_one("#detail", Static).update("\n".join(clean_text(line, 650) for line in text.splitlines()))

    def on_data_table_row_highlighted(self, _):
        if self.is_mounted:
            self.update_detail()

    def on_tabbed_content_tab_activated(self, _):
        self.update_detail()

    def on_button_pressed(self, event: Button.Pressed):
        action = event.button.id or ""
        if action.startswith("due-"):
            action = action[4:]
        if action == "scan-all":
            self.browser_work("scan-all")
        elif action == "refresh":
            self.refresh_data()
        else:
            method = getattr(self, "action_" + action, None)
            if method:
                method()

    def action_profile(self):
        def save(profile):
            if profile:
                self.store.save_profile(profile)
                self.refresh_data()
                self.message("Profile saved locally.")
        self.push_screen(ProfileScreen(self.store.profile()), save)

    def action_add(self):
        def save(result):
            if result:
                site_id, url = result
                listing_id = add_listing(self.store, self.sites[site_id], url)
                self.refresh_data()
                self.message(f"Candidate #{listing_id} saved. Confirm its identity in Listings.")
        self.push_screen(AddListingScreen(self.sites, self.selected_site().id), save)

    def change_match(self, decision):
        row = self.selected_listing()
        if row:
            try:
                self.store.review(row["id"], decision)
                self.refresh_data()
                self.message("Match decision saved.")
            except ValueError as error:
                self.message(str(error))

    def action_confirm(self):
        self.change_match("confirmed")

    def action_reject(self):
        self.change_match("rejected")

    def update_listing(self, row, value):
        if not value:
            return
        kind, status = value.split(":", 1)
        try:
            if kind == "request":
                self.store.record_request(row["id"], status)
            else:
                self.store.record_observation(row["id"], status, "user")
            self.refresh_data()
            self.message("Step saved with user-provided evidence.")
        except ValueError as error:
            self.message(str(error))

    def action_update(self):
        row = self.selected_listing()
        if row:
            self.push_screen(UpdateScreen(), lambda value: self.update_listing(row, value))

    def action_history(self):
        row = self.selected_listing()
        if row:
            self.push_screen(HistoryScreen(self.store.history(row["id"])))

    def action_scan(self):
        self.browser_work("scan", site_id=self.selected_site().id)

    def action_guided(self):
        self.browser_work("guided", site_id=self.selected_site().id)

    def action_remove(self):
        row = self.selected_listing()
        if row:
            self.browser_work("remove", listing_id=row["id"])

    def action_check(self):
        row = self.selected_listing()
        if row:
            self.browser_work("check", listing_id=row["id"])

    @work(group="browser", exit_on_error=False)
    async def browser_work(self, kind, site_id=None, listing_id=None):
        if self.busy:
            self.message("Finish the active browser operation first.")
            return
        self.busy = True
        self.message("Browser operation started. Use the visible browser if interaction is needed.")
        try:
            if kind in {"scan", "scan-all"}:
                chosen = [self.sites[site_id]] if site_id else list(self.sites.values())
                await scan_sites(self.store, chosen, lambda site, outcome, count: self.message(f"{site}: {outcome} · {count} candidates"))
            elif kind == "guided":
                async def wait(message):
                    await self.push_screen_wait(BrowserScreen(message))
                outcome, count = await guided_search(self.store, self.sites[site_id], wait)
                self.message(f"Assisted search: {outcome} · {count} candidates. Add listing URLs manually if needed.")
            else:
                row = self.store.listing(listing_id)
                if row["match_status"] != "confirmed":
                    raise ValueError("Confirm that the listing is yours before removal or checking.")
                site = self.sites[row["site_id"]]
                if kind == "remove":
                    async def wait(message):
                        profile = self.store.profile()
                        await self.push_screen_wait(BrowserScreen(message, row["url"], profile.contact_email if profile else ""))
                    await visit_listing(self.store, site, row, wait, removal=True)
                    value = await self.push_screen_wait(UpdateScreen())
                    self.update_listing(row, value)
                else:
                    profile = self.store.profile()
                    if not profile:
                        raise ValueError("Create a profile before automatic checking.")
                    if not site.accepts_listing(row["url"]):
                        raise ValueError("Saved listing does not belong to this site.")
                    async with BrowserSession(self.store.data_dir) as browser:
                        outcome = await browser.check(site, profile, row["url"])
                    self.store.record_observation(listing_id, outcome, "automatic")
                    self.message(f"Listing check: {outcome}. Use Record step for an observation you made manually.")
        except (ValueError, BrowserUnavailable) as error:
            self.message(str(error))
        except Exception:
            self.message("Browser operation could not finish. Saved work is retained; try guided review.")
        finally:
            self.busy = False
            self.refresh_data()
