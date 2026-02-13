import http from "k6/http";
import { check, group, sleep } from "k6";
import { Trend } from "k6/metrics";

const BASE_URL = (__ENV.BASE_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");
const GUILD_ID = __ENV.GUILD_ID || "";
const AUTH_COOKIE = __ENV.AUTH_COOKIE || "";
const INCLUDE_ACCESS = String(__ENV.INCLUDE_ACCESS || "0") === "1";
const THINK_TIME_MS = Number(__ENV.THINK_TIME_MS || 300);

const dashboardTrend = new Trend("panel_dashboard_ms");
const guildPageTrend = new Trend("panel_guild_page_ms");
const guildApiTrend = new Trend("panel_guild_api_ms");
const guildStatsTrend = new Trend("panel_guild_stats_ms");
const accessTrend = new Trend("panel_access_ms");

export const options = {
  scenarios: {
    panel_web: {
      executor: "ramping-vus",
      startVUs: Number(__ENV.START_VUS || 2),
      stages: [
        { duration: __ENV.STAGE_1 || "2m", target: Number(__ENV.VUS_1 || 8) },
        { duration: __ENV.STAGE_2 || "10m", target: Number(__ENV.VUS_2 || 16) },
        { duration: __ENV.STAGE_3 || "3m", target: Number(__ENV.VUS_3 || 2) },
      ],
      gracefulRampDown: "30s",
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.02"],
    http_req_duration: ["p(95)<1200", "p(99)<2200"],
    panel_dashboard_ms: ["p(95)<1100"],
    panel_guild_page_ms: ["p(95)<1400"],
    panel_guild_api_ms: ["p(95)<1100"],
    panel_guild_stats_ms: ["p(95)<900"],
    panel_access_ms: ["p(95)<1200"],
  },
};

function authHeaders(extra = {}) {
  const headers = {
    "User-Agent": "k6-panel-benchmark/1.0",
    Accept: "text/html,application/json;q=0.9,*/*;q=0.8",
    ...extra,
  };
  if (AUTH_COOKIE) headers.Cookie = AUTH_COOKIE;
  return headers;
}

function req(name, url, tags = {}, expectedStatuses = [200]) {
  const res = http.get(url, {
    headers: authHeaders(),
    redirects: 2,
    tags: { endpoint: name, ...tags },
  });
  check(res, {
    [`${name}:status_ok`]: (r) => expectedStatuses.includes(r.status),
  });
  return res;
}

function jitterSleep() {
  const base = Math.max(0, THINK_TIME_MS);
  sleep((base + Math.random() * base) / 1000);
}

export default function () {
  group("dashboard", () => {
    const res = req("dashboard", `${BASE_URL}/dashboard`, { route: "dashboard" });
    dashboardTrend.add(res.timings.duration);
    jitterSleep();
  });

  if (GUILD_ID) {
    group("guild", () => {
      const page = req(
        "guild_page",
        `${BASE_URL}/guild/${GUILD_ID}?tab=overview`,
        { route: "guild_page" },
      );
      guildPageTrend.add(page.timings.duration);

      const api = req(
        "guild_api",
        `${BASE_URL}/api/guild/${GUILD_ID}?tab=overview`,
        { route: "guild_api" },
      );
      guildApiTrend.add(api.timings.duration);

      const stats = req(
        "guild_stats",
        `${BASE_URL}/guild/${GUILD_ID}/stats_json`,
        { route: "guild_stats" },
      );
      guildStatsTrend.add(stats.timings.duration);
      jitterSleep();
    });
  }

  if (INCLUDE_ACCESS) {
    group("access", () => {
      const access = req(
        "access",
        `${BASE_URL}/access`,
        { route: "access" },
        [200, 303],
      );
      accessTrend.add(access.timings.duration);
      jitterSleep();
    });
  }
}

