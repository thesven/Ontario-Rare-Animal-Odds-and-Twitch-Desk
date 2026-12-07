# Google Apps Script iNaturalist Relay

Cloudflare Workers outbound `fetch()` uses shared egress IPs that `api.inaturalist.org` frequently throttles with `HTTP 429`. To keep **Birds**, **Mammals**, **Amphibians**, and **Insects** updating reliably every 30 minutes for free without GitHub Actions, a lightweight Google Apps Script fetches iNaturalist from Google's IPs and posts the trimmed results to `POST /api/ingest-inat`.

## 2-Minute Setup

1. Open [script.google.com](https://script.google.com/) and click **New project**.
2. Paste the contents of [`scripts/google_apps_script_inat.gs`](../scripts/google_apps_script_inat.gs) into `Code.gs` and save.
3. Open **Project Settings → Script Properties → Add script property**:
   * **Property:** `INGEST_SECRET`
   * **Value:** the secret configured on your Cloudflare Worker (`npx wrangler secret put INGEST_SECRET`)
4. In the editor toolbar, select `syncInaturalistToDesk` and click **Run** once to grant Google permission for `UrlFetchApp`.
5. Click **Triggers (clock icon) → Add Trigger**:
   * **Function:** `syncInaturalistToDesk`
   * **Event source:** `Time-driven`
   * **Type:** `Minutes timer` → `Every 30 minutes`
