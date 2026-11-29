from textual.widgets import DataTable, Input, Select, TabbedContent

from forgetme.actions import add_listing
from forgetme.tui import AddListingScreen, ProfileScreen, ForgetMeApp, UpdateScreen


async def test_dashboard_profile_and_listing_flow(store, sites):
    app = ForgetMeApp(store, sites)
    async with app.run_test(size=(140, 48)) as pilot:
        assert app.query_one("#sites-table", DataTable).row_count == 10
        await pilot.press("p")
        await pilot.pause()
        assert isinstance(app.screen, ProfileScreen)
        app.screen.query_one("#field-full_name", Input).value = "Example Person"
        app.screen.query_one("#field-city", Input).value = "Albany"
        app.screen.query_one("#field-state", Input).value = "NY"
        await pilot.click("#save")
        await pilot.pause()
        assert store.profile().city == "Albany"
        await pilot.press("n")
        await pilot.pause()
        assert isinstance(app.screen, AddListingScreen)
        app.screen.query_one("#listing-url", Input).value = "https://whitepages.com/name/Example-Person/Albany-NY/a1"
        await pilot.click("#save")
        await pilot.pause()
        app.query_one("#tabs", TabbedContent).active = "listings-tab"
        await pilot.pause()
        await pilot.press("c")
        assert store.listings()[0]["match_status"] == "confirmed"
        await pilot.press("u")
        await pilot.pause()
        assert isinstance(app.screen, UpdateScreen)
        app.screen.query_one("#step", Select).value = "request:broker_completed"
        await pilot.click("#save")
        await pilot.pause()
        assert store.listings()[0]["request_status"] == "broker_completed"
        assert store.listings()[0]["observation"] is None
        assert app.query_one("#due-table", DataTable).row_count == 1


async def test_dashboard_starts_without_any_network_or_browser(store, sites, monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("startup must remain offline")
    monkeypatch.setattr("forgetme.tui.BrowserSession", forbidden)
    app = ForgetMeApp(store, sites)
    async with app.run_test(size=(100, 35)) as pilot:
        await pilot.pause()
        assert app.query_one("#sites-table", DataTable).row_count == 10
