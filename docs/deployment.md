# Hosted Deployment

The intended host is [Streamlit Community Cloud](https://share.streamlit.io/). The app can be public while deploying from the private `utkarshaanduh/Market1` repository, keeping the source code and database branch private.

## Data flow

1. GitHub Actions runs the daily update and writes the SQLite database to the private `data` branch. It contacts only the registry-approved automated sources.
2. The hosted app uses a fine-grained GitHub token with read-only Contents permission for `Market1` to download `capital_flow.db` from that branch.
3. The app caches the database for 55 minutes, atomically replaces its local copy only when the file changes, and reruns the dashboard hourly. Expected lag after Actions finishes is up to about one hour while a viewer session is active.

The hosted app does not fetch financial data from AMFI, ECB, Frankfurter, Coin Metrics or other providers. Those requests remain in the GitHub-hosted workflow. Its token is only used to read the database file from the private repository.

## Deploy

1. Create a fine-grained personal access token in GitHub. Limit it to the `Market1` repository and grant **Contents: read-only**. Do not grant write access.
2. Sign in to Streamlit Community Cloud using the GitHub account that owns `Market1`. Connect the private repository when prompted. Streamlit requires repository access to deploy, but the repository does not need to be made public.
3. Create an app for repository `utkarshaanduh/Market1`, branch `main`, entrypoint `dashboard/app.py`. Choose a memorable subdomain if available.
4. In the app's **Advanced settings** or **App settings > Secrets**, add the following TOML and replace the placeholder with the token. Never commit this value or send it in chat.

   ```toml
   [github]
   read_token = "YOUR_FINE_GRAINED_READ_ONLY_TOKEN"
   ```

5. Deploy the app, then use **Share** or **App settings > Sharing** to set **Who can view this app** to public. Copy the `*.streamlit.app` URL and share it.

The app shows a warning if the GitHub secret is absent or invalid; it never prints the token. If the hosted database is not yet available, the app shows the normal no-data state. Rotate an expiring or revoked token in GitHub and update the app secret.

## Terms and use

This deployment is for non-commercial use. Keep the existing source attribution visible. AMFI terms restrict use to personal, non-commercial purposes and prohibit storing a significant portion of the site; this project stores only the specific monthly figures in its registry. However, the project's source review specifically calls for written AMFI permission before sharing the app publicly. Obtain that permission before making AMFI values public, or exclude the three AMFI series (`MF_NET_FLOW_TOTAL`, `MF_AUM_TOTAL`, `GOLD_ETF_NET_FLOW`) from the hosted copy. Non-commercial intent alone does not resolve the public-sharing question. Coin Metrics BTC data is CC BY-NC 4.0 and requires attribution. Do not monetize the app or expand the data it republishes without reviewing the applicable terms and obtaining any required permission.