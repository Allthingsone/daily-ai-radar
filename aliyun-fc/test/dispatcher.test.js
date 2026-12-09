"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");

const {
  handleTimer,
  mayStartPublish,
  parseTimerEvent,
  requestFromTimerEvent,
  resolveAutomaticPhase,
  shanghaiDate,
} = require("../index.js");

const ENV = {
  GITHUB_OWNER: "Allthingsone",
  GITHUB_REPO: "daily-ai-radar",
  GITHUB_WORKFLOW: "pages.yml",
  GITHUB_REF: "main",
  PAGES_LATEST_URL: "https://allthingsone.github.io/daily-ai-radar/data/latest.json",
  GITHUB_ACTIONS_TOKEN: "test-token",
  HTTP_TIMEOUT_MS: "15000",
};

test("Alibaba timer event and JSON payload are parsed", () => {
  const event = parseTimerEvent(
    Buffer.from(
      JSON.stringify({
        triggerTime: "2026-09-02T23:15:00Z",
        triggerName: "daily-radar-news",
        payload: '{"phase":"news","dry_run":true}',
      }),
    ),
  );
  assert.deepEqual(requestFromTimerEvent(event), { phase: "news", dryRun: true });
  assert.deepEqual(requestFromTimerEvent({ payload: "publish" }), {
    phase: "publish",
    dryRun: false,
  });
  assert.deepEqual(requestFromTimerEvent({ payload: '{"phase":"auto"}' }), {
    phase: "auto",
    dryRun: false,
  });
});

test("unsupported or missing timer phases fail closed", () => {
  assert.throws(() => requestFromTimerEvent({ payload: "paper" }), /Timer payload/);
  assert.throws(
    () => requestFromTimerEvent({ payload: '{"dry_run":true}' }),
    /Unsupported timer phase/,
  );
});

test("Shanghai date conversion is independent of the UTC calendar day", () => {
  assert.equal(shanghaiDate(new Date("2026-09-02T23:15:00Z")), "2026-09-03");
});

test("D-2 papers publish at 00:40 regardless of US daylight saving", () => {
  const summerBefore = new Date("2026-09-02T16:39:00Z");
  const summerReady = new Date("2026-09-02T16:40:00Z");
  const winterBefore = new Date("2026-12-02T16:39:00Z");
  const winterReady = new Date("2026-12-02T16:40:00Z");

  assert.equal(mayStartPublish(summerBefore), false);
  assert.equal(mayStartPublish(summerReady), true);
  assert.equal(mayStartPublish(winterBefore), false);
  assert.equal(mayStartPublish(winterReady), true);
});

test("overnight automatic window includes both boundaries and excludes daytime", () => {
  assert.equal(resolveAutomaticPhase(new Date("2026-09-02T16:09:00Z")), null);
  assert.equal(resolveAutomaticPhase(new Date("2026-09-02T16:10:00Z")), "news");
  assert.equal(resolveAutomaticPhase(new Date("2026-09-02T16:39:00Z")), "news");
  assert.equal(resolveAutomaticPhase(new Date("2026-09-02T16:40:00Z")), "publish");
  assert.equal(resolveAutomaticPhase(new Date("2026-12-02T16:40:00Z")), "publish");
  assert.equal(resolveAutomaticPhase(new Date("2026-09-02T21:30:00Z")), "publish");
  assert.equal(resolveAutomaticPhase(new Date("2026-09-02T21:31:00Z")), null);
  assert.equal(resolveAutomaticPhase(new Date("2026-09-03T00:00:00Z")), null);
  assert.equal(resolveAutomaticPhase(new Date("2026-09-03T08:00:00Z")), null);
});

test("weekends follow the same overnight window; collectors resolve closure dates", () => {
  assert.equal(mayStartPublish(new Date("2026-09-04T16:39:00Z")), false);
  assert.equal(mayStartPublish(new Date("2026-09-04T16:40:00Z")), true);
});

test("watchdog makes no network call before the publish window", async () => {
  let called = false;
  const result = await handleTimer(
    {
      triggerTime: "2026-12-02T16:39:00Z",
      payload: '{"phase":"publish"}',
    },
    ENV,
    async () => {
      called = true;
    },
  );

  assert.equal(result.reason, "before-publish-window");
  assert.equal(called, false);
});

test("automatic interval calls outside the delivery window make no network request", async () => {
  let called = false;
  const result = await handleTimer(
    {
      triggerTime: "2026-09-03T02:31:00Z",
      payload: '{"phase":"auto"}',
    },
    ENV,
    async () => {
      called = true;
    },
  );

  assert.equal(result.reason, "outside-window");
  assert.equal(result.phase, "auto");
  assert.equal(called, false);
});

test("automatic interval resolves to yesterday's news at 00:10 Shanghai", async () => {
  const calls = [];
  const fakeFetch = async (url, options = {}) => {
    calls.push({ url: String(url), options });
    if (String(url).includes("latest.json")) {
      return { ok: false, status: 404 };
    }
    if (String(url).includes("/runs?")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ workflow_runs: [] }),
      };
    }
    return { ok: true, status: 204, text: async () => "" };
  };

  const result = await handleTimer(
    {
      triggerTime: "2026-09-02T16:10:00Z",
      payload: '{"phase":"auto"}',
    },
    ENV,
    fakeFetch,
  );

  assert.equal(result.action, "dispatch");
  assert.equal(result.phase, "news");
  assert.equal(result.requestedPhase, "auto");
  assert.deepEqual(JSON.parse(calls[2].options.body).inputs, {
    phase: "news",
    force: "false",
  });
});

test("watchdog stops when Pages already contains today's digest", async () => {
  let calls = 0;
  const result = await handleTimer(
    {
      triggerTime: "2026-09-03T00:20:00Z",
      payload: '{"phase":"publish"}',
    },
    ENV,
    async () => {
      calls += 1;
      return {
        ok: true,
        status: 200,
        json: async () => ({ generated_at: "2026-09-03T00:10:00Z" }),
      };
    },
  );

  assert.equal(result.reason, "already-published");
  assert.equal(calls, 1);
});

test("successful news pre-screen suppresses later news retry", async () => {
  let calls = 0;
  const fakeFetch = async (url) => {
    calls += 1;
    if (String(url).includes("latest.json")) {
      return { ok: false, status: 404 };
    }
    return {
      ok: true,
      status: 200,
      json: async () => ({
        workflow_runs: [
          {
            status: "completed",
            conclusion: "success",
            display_title: "Daily radar · news",
            created_at: "2026-09-02T23:16:00Z",
          },
        ],
      }),
    };
  };

  const result = await handleTimer(
    {
      triggerTime: "2026-09-02T23:35:00Z",
      payload: '{"phase":"news"}',
    },
    ENV,
    fakeFetch,
  );

  assert.equal(result.reason, "phase-complete");
  assert.equal(calls, 2);
});

test("safe dry-run checks state but never posts a dispatch", async () => {
  const calls = [];
  const fakeFetch = async (url, options = {}) => {
    calls.push({ url: String(url), options });
    if (String(url).includes("latest.json")) {
      return { ok: false, status: 404 };
    }
    return {
      ok: true,
      status: 200,
      json: async () => ({ workflow_runs: [] }),
    };
  };

  const result = await handleTimer(
    {
      triggerTime: "2026-09-02T23:15:00Z",
      payload: '{"phase":"news","dry_run":true}',
    },
    ENV,
    fakeFetch,
  );

  assert.equal(result.reason, "dry-run-would-dispatch");
  assert.equal(calls.length, 2);
  assert.equal(calls.some((call) => call.options.method === "POST"), false);
});

test("a historical replay completed today does not suppress today's publication", async () => {
  const result = await handleTimer(
    { triggerTime: "2026-09-26T00:05:00Z", payload: '{"phase":"publish","dry_run":true}' },
    ENV,
    async (url, options = {}) => {
      assert.notEqual(options.method, "POST");
      if (String(url).includes("latest.json")) {
        return { ok: true, status: 200, json: async () => ({ generated_at: "2026-09-24T02:00:00Z" }) };
      }
      return { ok: true, status: 200, json: async () => ({ workflow_runs: [{
        status: "completed", conclusion: "success",
        display_title: "Daily radar · publish · replay 2026-09-25",
        created_at: "2026-09-25T18:28:47Z",
      }] }) };
    },
  );
  assert.equal(result.reason, "dry-run-would-dispatch");
});

test("watchdog dispatches the requested phase when no run is active", async () => {
  const calls = [];
  const fakeFetch = async (url, options = {}) => {
    calls.push({ url: String(url), options });
    if (String(url).includes("latest.json")) {
      return { ok: false, status: 404 };
    }
    if (String(url).includes("/runs?")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ workflow_runs: [] }),
      };
    }
    return { ok: true, status: 200, text: async () => "" };
  };

  const result = await handleTimer(
    {
      triggerTime: "2026-09-03T00:05:00Z",
      payload: '{"phase":"publish"}',
    },
    ENV,
    fakeFetch,
  );

  assert.equal(result.action, "dispatch");
  assert.equal(calls.length, 3);
  assert.equal(calls[2].options.method, "POST");
  assert.equal(calls[2].options.headers["X-GitHub-Api-Version"], "2026-03-10");
  assert.deepEqual(JSON.parse(calls[2].options.body).inputs, {
    phase: "publish",
    force: "false",
  });
});

test("watchdog does not dispatch while this workflow is active", async () => {
  let calls = 0;
  const fakeFetch = async (url) => {
    calls += 1;
    if (String(url).includes("latest.json")) {
      return { ok: false, status: 404 };
    }
    return {
      ok: true,
      status: 200,
      json: async () => ({
        workflow_runs: [{ status: "in_progress", created_at: "2026-09-03T00:00:00Z" }],
      }),
    };
  };

  const result = await handleTimer(
    {
      triggerTime: "2026-09-03T00:05:00Z",
      payload: '{"phase":"publish"}',
    },
    ENV,
    fakeFetch,
  );

  assert.equal(result.reason, "workflow-active");
  assert.equal(calls, 2);
});

test("missing token is reported by name without exposing any value", async () => {
  const env = { ...ENV };
  delete env.GITHUB_ACTIONS_TOKEN;
  await assert.rejects(
    handleTimer({ payload: "news" }, env, async () => undefined),
    /GITHUB_ACTIONS_TOKEN/,
  );
});
