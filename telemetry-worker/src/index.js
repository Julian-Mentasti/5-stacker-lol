/**
 * Cloudflare Worker + D1 collector for opt-in, anonymous 5-Stack Coordinator telemetry.
 *
 * Endpoints:
 *   POST /ingest   - Accepts strictly validated anonymous bot_heartbeat & web_event payloads.
 *   GET  /stats    - Public, edge-cached CORS JSON summary for portfolio/case-study display.
 *   GET  /report   - Bearer-protected (env.REPORT_TOKEN) detailed product improvement report.
 */

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Authorization",
};

const MAX_PAYLOAD_BYTES = 16 * 1024;
const ALLOWED_WEB_EVENTS = new Set(["page_view", "tab_view", "mode_switch"]);
const ALLOWED_MODES = new Set(["live", "demo"]);
const ALLOWED_TABS = new Set(["overview", "sessions", "players", "synergies", "builder", "trends", "faq"]);
const ALLOWED_BUCKETS = new Set(["0", "1-5", "6-10", "11-20", "21+"]);
const ALLOWED_FEATURES = [
  "riot_api",
  "github_pages",
  "github_feedback",
  "local_dashboard_server",
  "ranked_5s_enabled",
  "custom_flavor",
];
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const SAFE_KEY_RE = /^[a-z0-9_-]{1,64}$/i;

function jsonResponse(body, status = 200, extraHeaders = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      ...CORS_HEADERS,
      ...extraHeaders,
    },
  });
}

function sanitizeCounterMap(obj) {
  if (!obj || typeof obj !== "object" || Array.isArray(obj)) return {};
  const clean = {};
  let entries = 0;
  for (const [k, v] of Object.entries(obj)) {
    if (entries >= 60) break;
    if (!SAFE_KEY_RE.test(k)) continue;
    const num = Number(v);
    if (!Number.isFinite(num) || num < 0) continue;
    clean[k] = Math.min(10000000, Math.floor(num));
    entries += 1;
  }
  return clean;
}

function sanitizeFeatures(obj) {
  if (!obj || typeof obj !== "object" || Array.isArray(obj)) return {};
  const clean = {};
  for (const key of ALLOWED_FEATURES) {
    clean[key] = Boolean(obj[key]);
  }
  return clean;
}

function safeParseJson(str) {
  try {
    const parsed = JSON.parse(str || "{}");
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

async function handleIngest(request, env) {
  const contentLength = Number(request.headers.get("content-length") || 0);
  if (contentLength > MAX_PAYLOAD_BYTES) {
    return jsonResponse({ ok: false, error: "Payload too large" }, 413);
  }

  let raw;
  try {
    raw = await request.text();
  } catch {
    return jsonResponse({ ok: false, error: "Could not read body" }, 400);
  }
  if (raw.length > MAX_PAYLOAD_BYTES) {
    return jsonResponse({ ok: false, error: "Payload too large" }, 413);
  }

  let payload;
  try {
    payload = JSON.parse(raw);
  } catch {
    return jsonResponse({ ok: false, error: "Invalid JSON" }, 400);
  }

  if (!payload || typeof payload !== "object") {
    return jsonResponse({ ok: false, error: "Invalid payload" }, 400);
  }

  const nowIso = new Date().toISOString();

  if (payload.type === "bot_heartbeat") {
    const installId = String(payload.install_id || "").trim();
    if (!UUID_RE.test(installId)) {
      return jsonResponse({ ok: false, error: "Invalid install_id" }, 400);
    }

    const appVersion = String(payload.app_version || "1.0.0").slice(0, 24);
    const totals = payload.totals && typeof payload.totals === "object" ? payload.totals : {};
    const sessionsTotal = Math.max(0, Math.min(1000000, Math.floor(Number(totals.sessions_total || 0))));
    const matchesTotal = Math.max(0, Math.min(10000000, Math.floor(Number(totals.matches_total || 0))));
    const bucket = ALLOWED_BUCKETS.has(totals.roster_size_bucket) ? totals.roster_size_bucket : "0";

    const featuresJson = JSON.stringify(sanitizeFeatures(payload.features));
    const commandsJson = JSON.stringify(sanitizeCounterMap(payload.commands));
    const errorsJson = JSON.stringify(sanitizeCounterMap(payload.errors));
    const eventsJson = JSON.stringify(sanitizeCounterMap(payload.events));

    await env.DB.prepare(
      `INSERT INTO installations (
        install_id, app_version, sessions_total, matches_total, roster_size_bucket,
        features_json, commands_json, errors_json, events_json, first_seen_at, last_seen_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(install_id) DO UPDATE SET
        app_version = excluded.app_version,
        sessions_total = excluded.sessions_total,
        matches_total = excluded.matches_total,
        roster_size_bucket = excluded.roster_size_bucket,
        features_json = excluded.features_json,
        commands_json = excluded.commands_json,
        errors_json = excluded.errors_json,
        events_json = excluded.events_json,
        last_seen_at = excluded.last_seen_at`
    )
      .bind(
        installId,
        appVersion,
        sessionsTotal,
        matchesTotal,
        bucket,
        featuresJson,
        commandsJson,
        errorsJson,
        eventsJson,
        nowIso,
        nowIso
      )
      .run();

    return jsonResponse({ ok: true, type: "bot_heartbeat" }, 202);
  }

  if (payload.type === "web_event") {
    const event = String(payload.event || "").trim();
    const mode = String(payload.mode || "live").trim().toLowerCase();
    const tab = String(payload.tab || "overview").trim().toLowerCase();
    if (!ALLOWED_WEB_EVENTS.has(event) || !ALLOWED_MODES.has(mode) || !ALLOWED_TABS.has(tab)) {
      return jsonResponse({ ok: false, error: "Invalid web_event fields" }, 400);
    }

    await env.DB.prepare(
      `INSERT INTO web_events (event, mode, tab, created_at) VALUES (?, ?, ?, ?)`
    )
      .bind(event, mode, tab, nowIso)
      .run();

    return jsonResponse({ ok: true, type: "web_event" }, 202);
  }

  return jsonResponse({ ok: false, error: "Unsupported payload type" }, 400);
}

async function computeAggregates(env) {
  const cutoff30d = new Date(Date.now() - 30 * 24 * 3600 * 1000).toISOString();
  const cutoff14d = new Date(Date.now() - 14 * 24 * 3600 * 1000).toISOString();

  const { results: installs } = await env.DB.prepare(
    `SELECT app_version, sessions_total, matches_total, roster_size_bucket,
            features_json, commands_json, errors_json, last_seen_at
     FROM installations`
  ).all();

  const totalSquads = installs.length;
  let activeSquads30d = 0;
  let totalSessions = 0;
  let totalMatches = 0;
  const featureAdoption = {};
  for (const f of ALLOWED_FEATURES) featureAdoption[f] = 0;
  const commandsTotals = {};
  const errorsTotals = {};
  const rosterDistribution = {};
  const versionDistribution = {};

  for (const row of installs) {
    if (row.last_seen_at >= cutoff30d) activeSquads30d += 1;
    totalSessions += Number(row.sessions_total || 0);
    totalMatches += Number(row.matches_total || 0);

    rosterDistribution[row.roster_size_bucket] = (rosterDistribution[row.roster_size_bucket] || 0) + 1;
    versionDistribution[row.app_version] = (versionDistribution[row.app_version] || 0) + 1;

    const features = safeParseJson(row.features_json);
    for (const f of ALLOWED_FEATURES) {
      if (features[f]) featureAdoption[f] += 1;
    }

    const cmds = safeParseJson(row.commands_json);
    for (const [k, v] of Object.entries(cmds)) {
      commandsTotals[k] = (commandsTotals[k] || 0) + Number(v || 0);
    }

    const errs = safeParseJson(row.errors_json);
    for (const [k, v] of Object.entries(errs)) {
      errorsTotals[k] = (errorsTotals[k] || 0) + Number(v || 0);
    }
  }

  const webSummary = await env.DB.prepare(
    `SELECT
       COUNT(*) AS total_views,
       SUM(CASE WHEN mode = 'live' THEN 1 ELSE 0 END) AS live_views,
       SUM(CASE WHEN mode = 'demo' THEN 1 ELSE 0 END) AS demo_views
     FROM web_events
     WHERE event = 'page_view' AND created_at >= ?`
  )
    .bind(cutoff30d)
    .first();

  const { results: dailyRows } = await env.DB.prepare(
    `SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS views
     FROM web_events
     WHERE event = 'page_view' AND created_at >= ?
     GROUP BY day
     ORDER BY day ASC`
  )
    .bind(cutoff14d)
    .all();

  const { results: tabRows } = await env.DB.prepare(
    `SELECT tab, COUNT(*) AS views
     FROM web_events
     WHERE event IN ('page_view', 'tab_view') AND created_at >= ?
     GROUP BY tab
     ORDER BY views DESC`
  )
    .bind(cutoff30d)
    .all();

  const topCommands = Object.entries(commandsTotals)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 10)
    .map(([command, count]) => ({ command, count }));

  return {
    publicStats: {
      total_squads: totalSquads,
      active_squads_30d: activeSquads30d,
      total_sessions: totalSessions,
      total_matches: totalMatches,
      web_views_30d: Number(webSummary?.total_views || 0),
      mode_split: {
        live: Number(webSummary?.live_views || 0),
        demo: Number(webSummary?.demo_views || 0),
      },
      feature_adoption: featureAdoption,
      top_commands: topCommands,
      updated_at: new Date().toISOString(),
    },
    privateReport: {
      commands_all: commandsTotals,
      errors_by_type: errorsTotals,
      roster_size_distribution: rosterDistribution,
      version_distribution: versionDistribution,
      web_tabs_30d: tabRows || [],
      daily_web_views_14d: dailyRows || [],
    },
  };
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/+$/, "") || "/";

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    if (path === "/ingest" && request.method === "POST") {
      return handleIngest(request, env);
    }

    if (path === "/stats" && request.method === "GET") {
      const { publicStats } = await computeAggregates(env);
      return jsonResponse(publicStats, 200, { "Cache-Control": "public, max-age=300" });
    }

    if (path === "/report" && request.method === "GET") {
      const expected = env.REPORT_TOKEN || "";
      const auth = request.headers.get("Authorization") || "";
      if (!expected || auth !== `Bearer ${expected}`) {
        return jsonResponse({ ok: false, error: "Unauthorized" }, 401);
      }
      const { publicStats, privateReport } = await computeAggregates(env);
      return jsonResponse({ ...publicStats, ...privateReport }, 200, { "Cache-Control": "no-store" });
    }

    return jsonResponse({ ok: false, error: "Not found" }, 404);
  },
};
