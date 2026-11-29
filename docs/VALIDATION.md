# Validation status

ForgetMe distinguishes three levels of evidence:

1. **Offline tests:** synthetic parsing fixtures, private storage, reminders, CLI/TUI flows, and Chromium tests using intercepted HTML. These exercise application behavior, not a broker's production deletion system.
2. **Public entry-page probes:** user-initiated navigation to public home and removal pages. These test reachability without sending a personal profile. Results are saved locally in the `probes` table. A blocked entry may still work in a manually operated browser.
3. **Live workflow validation:** discovery, identity matching, submission, verification, and a later listing check using a consenting person's local profile. This has not been performed. No built-in site claims a validated live flow.

The initial automatic adapters are experimental. A failed parser never establishes that a person has no listing. Six sites have guided workflows only; there is no promise of unattended automation for those sites. All requests and verification remain manual.

## Checks on November 28, 2026

- All 10 public home entries and all 10 removal entries were probed in Chromium without a personal profile. None could be reached in this execution environment. A diagnostic repeat of Whitepages reported navigation timeouts for both entries. These results do not establish that the sites are down for ordinary users.
- The complete automated suite passed, including Chromium tests whose website responses are intercepted with synthetic HTML. Application tests do not depend on broker availability.
- No real-person discovery, opt-out submission, email verification, or broker deletion was tested. Production flow-validation dates remain unset.
- Radaris is retained as a legacy/status-review entry. Its current operation must be verified before attempting removal; its historical control URL is not advertised as a validated flow.

When validating a site manually, confirm the official search/removal links, use a locally entered authorized profile, check identity before making any request, and record each stage separately. Update the site's `last_validated` and `validation` fields only after observing the specific capability being claimed. Do not put personal validation evidence in Git.
