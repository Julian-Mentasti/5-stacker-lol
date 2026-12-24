-- Cloudflare D1 (SQLite) schema for anonymous, opt-in 5-Stack Coordinator telemetry.
-- No IP addresses, Discord IDs, channel names, role names, player names, or Riot IDs are stored.

CREATE TABLE IF NOT EXISTS installations (
  install_id TEXT PRIMARY KEY,
  app_version TEXT NOT NULL DEFAULT '1.0.0',
  sessions_total INTEGER NOT NULL DEFAULT 0,
  matches_total INTEGER NOT NULL DEFAULT 0,
  roster_size_bucket TEXT NOT NULL DEFAULT '0',
  features_json TEXT NOT NULL DEFAULT '{}',
  commands_json TEXT NOT NULL DEFAULT '{}',
  errors_json TEXT NOT NULL DEFAULT '{}',
  events_json TEXT NOT NULL DEFAULT '{}',
  first_seen_at TEXT NOT NULL,
  last_seen_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_installations_last_seen
  ON installations(last_seen_at);

CREATE TABLE IF NOT EXISTS web_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  event TEXT NOT NULL,
  mode TEXT NOT NULL,
  tab TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_web_events_created
  ON web_events(created_at);
