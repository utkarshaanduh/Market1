# Daily Automation

The workflow in `.github/workflows/daily-update.yml` runs daily at 11:30 UTC (17:00 India Standard Time) and can also be started with `workflow_dispatch`. It uses `ubuntu-latest`, Python 3.12, a 30-minute timeout, serialized runs, and only the `contents: write` permission required to persist the database.

The order is dependency installation and the full test suite, database restore, source fetch, database persistence, and artifact upload. The workflow does not modify the source branch. If a source fails or is partial, successful observations are still persisted and uploaded, then the job is marked failed so the problem is visible.

## Source access boundary

The fetcher runner consults `config/series.yaml` and only runs fetchers whose series are all marked `AUTOMATED`. `fetchers.guard.require_network()` additionally requires `GITHUB_ACTIONS=true` and `RUNNER_ENVIRONMENT=github-hosted`. The 2026-12-18 run reached ECB and Frankfurter successfully; AMFI's parser needed a layout fix and was subsequently updated.

Current automated series are AMFI monthly reports, ECB-derived USD/INR, Frankfurter gold and silver spot rates, and BTC/USD through Frankfurter/Coin Metrics. Use remains subject to each source's terms and attribution requirements; AMFI and Coin Metrics are non-commercial. Frankfurter publishes no service-level guarantee.

GitHub Actions is not a way around website terms, CAPTCHA, WAF blocks, or access restrictions. Do not automate NSE or NSDL collection without written permission, do not bypass RBI's CAPTCHA or MCX's denial, and do not copy CCIL non-downloadable content. SEBI terms were not verified, so retain the documented manual route unless permission and a permitted machine-readable route are established. See [sources.md](sources.md) for the evidence and caveats.

## Database persistence and download

The workflow reads the prior database from the `data` branch, runs idempotent upserts, and writes the new SQLite file as `capital_flow.db` at the root of that branch. It also uploads `capital-flow-db-<run number>` as a 90-day artifact. The branch is durable; the artifact is the convenient download for the local dashboard.

For a public Streamlit Cloud deployment, the app reads the same branch with a read-only GitHub token stored in Streamlit Secrets. The app checks for updates hourly and does not make requests to financial data providers. See [deployment.md](deployment.md).

To run an update manually:

1. Open the repository's **Actions** tab.
2. Select **Daily data update**, then **Run workflow**.
3. Wait for the run to finish. A red result can mean a source failed; inspect the per-source summary in the run log. Successful data is still published if the persistence steps succeeded.
4. Open the run's **Artifacts** section and download `capital-flow-db-<run number>`.
5. Extract `capital_flow.db` into the repository's `data/` folder, replacing the local copy if present.
6. Start the dashboard using the command in the top-level README.

Artifact download is a GitHub download, not a call to a data source. If that distinction matters under a device or organization policy, confirm it before downloading. Manual upload files in the local `uploads/` folder are git-ignored and are not sent to Actions.

The workflow uses Node 24-compatible major action tags (`checkout@v7`, `setup-python@v7`, `upload-artifact@v7`), not immutable commit SHAs. Pin verified SHAs before adopting a stricter supply-chain policy.