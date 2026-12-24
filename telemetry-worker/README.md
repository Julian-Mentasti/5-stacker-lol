# 5-Stack Coordinator — Cloudflare Worker + D1 Telemetry Collector

A zero-maintenance, free-tier collector for **opt-in, anonymous** usage stats from self-hosted 5-Stack Coordinator bots and web dashboards.

## What It Collects (Zero PII)
- **Bot heartbeats** (`POST /ingest`): random UUID4 `install_id`, app version, coarse roster size bucket (`0`, `1-5`, `6-10`, `11-20`, `21+`), session/match totals, boolean feature flags, slash-command counts, and error class names.
- **Web beacons** (`POST /ingest`): `page_view`, `tab_view`, and `mode_switch` (`live` vs `demo`).
- **Never stores**: IP addresses, Discord guild/channel/user IDs, player names, Riot IDs, PUUIDs, cookies, or error stack traces.

## 5-Minute Deployment

1. Install & log in to Wrangler:
   ```bash
   npm install -g wrangler
   wrangler login
   ```
2. Create the D1 SQLite database inside `telemetry-worker/`:
   ```bash
   cd telemetry-worker
   wrangler d1 create 5-stacker-telemetry
   ```
   Copy the returned `database_id` into `wrangler.toml`.
3. Initialize the schema:
   ```bash
   wrangler d1 execute 5-stacker-telemetry --remote --file=schema.sql
   ```
4. Set a secret token for your private `/report` endpoint:
   ```bash
   wrangler secret put REPORT_TOKEN
   ```
5. Deploy:
   ```bash
   wrangler deploy
   ```
   Note the deployed URL (e.g. `https://5-stacker-telemetry.<your-subdomain>.workers.dev`).

## Using the Endpoints

- **Public portfolio / case study stats (`GET /stats`)** — CORS-enabled, cached 5 minutes:
  ```js
  fetch("https://5-stacker-telemetry.<your-subdomain>.workers.dev/stats")
    .then(r => r.json())
    .then(stats => {
      console.log(stats.active_squads_30d, stats.total_sessions, stats.total_matches);
    });
  ```
- **Private improvement report (`GET /report`)** — includes error breakdown, version split, roster size buckets, and 14-day web views:
  ```bash
  curl -H "Authorization: Bearer <REPORT_TOKEN>" \
    https://5-stacker-telemetry.<your-subdomain>.workers.dev/report
  ```
- **Connect your bot**: Paste the Worker URL into **Setup Wizard → Tab 4 → Anonymous Usage Telemetry** (and opt in) or set `telemetry.enabled: true` and `telemetry.endpoint` in `config.json`.
