"""Render synthetic dashboard previews; never uses the user's profile or websites."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from textual.widgets import TabbedContent

from forgetme.models import Candidate, Profile
from forgetme.registry import load_sites
from forgetme.store import Store
from forgetme.tui import ForgetMeApp


async def main():
    output = Path("artifacts").absolute()
    output.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="forgetme-preview-") as directory:
        store = Store(Path(directory) / "private")
        sites = load_sites(store.data_dir)
        store.save_profile(Profile("Example Person", "Albany", "NY"))
        for index, site_id in enumerate(("whitepages", "spokeo", "truepeoplesearch", "fastpeoplesearch")):
            site = sites[site_id]
            listing_id = store.add_candidate(site_id, Candidate(f"https://{site.domain}/synthetic-preview/{index}",
                "Example Person", "Synthetic preview. Name and city match; identity requires review."))
            if index:
                store.review(listing_id, "confirmed")
                store.record_request(listing_id, "broker_completed" if index == 1 else "submitted")
            if index == 2:
                store.record_observation(listing_id, "absent", "user")
        app = ForgetMeApp(store, sites)
        async with app.run_test(size=(140, 44)) as pilot:
            await pilot.pause()
            (output / "sites.svg").write_text(app.export_screenshot())
            app.query_one("#tabs", TabbedContent).active = "listings-tab"
            await pilot.pause()
            (output / "listings.svg").write_text(app.export_screenshot())
    print("Synthetic SVG previews saved in artifacts/.")


if __name__ == "__main__":
    asyncio.run(main())
