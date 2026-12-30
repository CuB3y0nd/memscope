import { readFileSync } from "node:fs";
import type { IncomingMessage, ServerResponse } from "node:http";
import type { Plugin } from "vite";
import { csrf, journal } from "./journal.ts";
import { createPlayback, playbackRates, type Playback } from "./playback.ts";
import { replayCases } from "./scenarios.ts";

const desk = new URL("../../benchmarks/walkthrough/desk/", import.meta.url);

function tryout() {
  return readFileSync(new URL("index.html", desk), "utf8")
    .replace(
      /<div class="spending">[\s\S]*?<\/div>/,
      `<div class="spending">
      <h2>Frontend Preview</h2>
      <p>Watch an actual Benchmark Agent run, including the replies, findings and repair checks it recorded. At 1×, replies and checks follow their original recorded timing.</p>
      <p>Open Workbench during playback to follow the same recording and try the recorded repair. Reply protection was on for this run.</p>
      <a id="budget-workbench" hidden></a>
    </div>`,
    )
    .replace(
      /<label class="protection" id="protection">[\s\S]*?<\/label>/,
      '<span id="protection" style="display:none"><input id="protect-replies" type="checkbox" checked /></span>',
    )
    .replace(
      '<p id="mode"></p>',
      '<p id="mode"></p><p class="intro">Recorded run</p>',
    )
    .replace(
      '          <div class="replay-progress">',
      `          <div class="replay-progress">
      <label class="preview-speed">Speed
        <select id="preview-speed">
          ${playbackRates.map((rate) => `<option value="${String(rate)}">${String(rate)}×</option>`).join("")}
        </select>
      </label>
      <span id="preview-speed-error" role="status" hidden>Couldn't change playback speed.</span>
      <form method="post" action="/demo/reset"><button type="submit">Choose another scenario</button></form>`,
    )
    .replace(
      "      </section>\n    </main>",
      `        <p id="preview-wait" class="intro" role="status">Waiting for the recorded reply…</p>
      </section>
    </main>
    <style>
      #preview-wait { display: none; }
      #log:has(> .operator:last-child) + #preview-wait { display: block; }
      .preview-speed { display: inline-flex; align-items: center; gap: .35rem; color: var(--ms-muted); font-size: .75rem; }
      .preview-speed select { border: 1px solid var(--ms-border); border-radius: var(--ms-radius-sm); padding: .18rem .3rem; background: var(--ms-surface); color: var(--ms-ink); font: inherit; }
      #preview-speed-error { color: var(--ms-warn); font-size: .75rem; }
      .replay-progress form button { padding: .2rem .5rem; border: 1px solid var(--ms-border); background: var(--ms-surface); color: var(--ms-ink); font-size: .75rem; }
    </style>`,
    );
}

function json(response: ServerResponse, data: unknown, status = 200) {
  response.writeHead(status, {
    "Content-Type": "application/json",
    "Cache-Control": "no-store",
  });
  response.end(JSON.stringify(data));
}

function previewEvent(name: string, data: unknown = {}) {
  return `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
}

async function readJson(
  request: IncomingMessage,
): Promise<Record<string, unknown>> {
  if (!request.headers["content-type"]?.startsWith("application/json"))
    throw new Error("Expected JSON");
  const chunks: Buffer[] = [];
  let bytes = 0;
  for await (const chunk of request as AsyncIterable<Buffer>) {
    bytes += chunk.length;
    if (bytes > 8192) throw new Error("Request exceeds preview limit");
    chunks.push(chunk);
  }
  const data: unknown = JSON.parse(Buffer.concat(chunks).toString("utf8"));
  if (typeof data !== "object" || !data || Array.isArray(data))
    throw new Error("Expected an object");
  return data as Record<string, unknown>;
}

const sources = Object.entries(replayCases).map(
  ([name, { title, description, category }]) => ({
    name,
    title,
    description,
    category,
  }),
);

function knownCase(name: unknown): name is keyof typeof replayCases {
  return typeof name === "string" && Object.hasOwn(replayCases, name);
}

/** Serve the archived Journal only on the frontend preview server. */
export function replayDemo(): Plugin {
  let run: Playback | undefined;
  const listeners = new Set<ServerResponse>();
  let observed = "";

  function publish(name = "changed", data: unknown = {}) {
    const message = previewEvent(name, data);
    for (const client of listeners) client.write(message);
  }

  async function request(req: IncomingMessage, res: ServerResponse, url: URL) {
    const path = url.pathname;
    const elapsed = run?.elapsed() ?? 0;
    if (req.method === "GET" || req.method === "HEAD") {
      if (path === "/") {
        res.writeHead(302, { Location: "/replay" }).end();
        return;
      }
      if (path === "/replay" || path === "/desk.js" || path === "/desk.css") {
        const content =
          path === "/replay"
            ? tryout()
            : readFileSync(new URL(path.slice(1), desk));
        res.writeHead(200, {
          "Content-Type":
            path === "/replay"
              ? "text/html; charset=utf-8"
              : path === "/desk.js"
                ? "text/javascript"
                : "text/css",
          "Cache-Control": "no-store",
        });
        res.end(content);
        return;
      }
      if (path === "/status") {
        const workbench = new URL("/workbench", url).href;
        json(
          res,
          run
            ? { ...run.status(elapsed), workbench }
            : { state: "idle", sources, workbench },
        );
        return;
      }
      if (path === "/v1/updates") {
        res.writeHead(200, {
          "Content-Type": "text/event-stream",
          "Cache-Control": "no-cache",
        });
        res.write(previewEvent("preview-rate", run?.rate ?? null));
        listeners.add(res);
        res.on("close", () => listeners.delete(res));
        return;
      }
      const value = journal(url, run);
      if (value !== undefined) {
        json(res, value);
        return;
      }
      json(res, { error: "preview_evidence_not_found" }, 404);
      return;
    }
    if (req.method === "POST") {
      const origin = req.headers.origin;
      if (origin !== undefined && origin !== url.origin) {
        json(res, { error: "invalid_origin" }, 403);
        return;
      }
      if (path === "/demo/reset") {
        run = undefined;
        publish("preview-reset");
        publish();
        res.writeHead(303, { Location: "/replay" }).end();
        return;
      }
      const body = await readJson(req);
      if (path === "/demo/speed") {
        const rate = playbackRates.find((option) => option === body.rate);
        if (rate === undefined) {
          json(res, { error: "invalid_playback_speed" }, 400);
          return;
        }
        if (!run) {
          json(res, { error: "preview_not_started" }, 409);
          return;
        }
        run.setRate(rate);
        publish("preview-rate", run.rate);
        publish();
        json(res, { rate });
        return;
      }
      if (path === "/start" && knownCase(body.scenario)) {
        if (run) {
          json(res, { error: "preview_already_started" }, 409);
          return;
        }
        run = createPlayback(replayCases[body.scenario]);
        publish("preview-rate", run.rate);
        publish();
        json(res, {});
        return;
      }
      if (path === "/retry" && typeof body.request === "string") {
        if (run?.retry(body.request, run.elapsed())) {
          json(res, {});
          return;
        }
        json(res, { error: "retry_not_available" }, 409);
        return;
      }
      if (path === "/v1/memories/search") {
        json(res, journal(url, run, body));
        return;
      }
      if (
        path === "/v1/checks/prepare" &&
        req.headers["x-csrf-token"] === csrf
      ) {
        const prepared = journal(url, run, body);
        if (prepared === undefined)
          json(res, { error: "preview_evidence_not_found" }, 404);
        else json(res, prepared);
        return;
      }
      const comparison =
        /^\/v1\/experiments\/([a-f0-9-]+)\/([1-9]\d*)\/decision$/.exec(path);
      if (
        run &&
        comparison &&
        comparison[1] &&
        comparison[2] &&
        req.headers["x-csrf-token"] === csrf &&
        typeof body.target_id === "string" &&
        (body.decision === "approve" || body.decision === "decline")
      ) {
        const reference = { id: comparison[1], revision: comparison[2] };
        if (
          !run.decide(reference, body.target_id, body.decision, run.elapsed())
        ) {
          json(res, { error: "decision_not_available" }, 409);
          return;
        }
        publish();
        json(res, reference);
        return;
      }
    }
    json(res, { error: "not_supported_in_frontend_preview" }, 405);
  }

  return {
    name: "memscope-frontend-preview",
    configureServer(server) {
      const updates = setInterval(() => {
        const current = run;
        if (!current) return;
        const elapsed = current.elapsed();
        const key = JSON.stringify([
          current.id,
          current.observe(elapsed).length,
          current.checks(elapsed).length,
          current.usage(elapsed).length,
          current.records.map((finding) => [
            elapsed >= finding.at,
            elapsed >= finding.readyAt,
            current.progress(finding, elapsed),
            current.approval(finding, elapsed)?.state,
            current.declined(finding),
          ]),
        ]);
        if (observed !== key) {
          observed = key;
          publish();
        }
      }, 200);
      updates.unref();
      server.httpServer?.on("close", () => {
        clearInterval(updates);
      });
      server.middlewares.use((req, res, next) => {
        const host = req.headers.host;
        const address = req.url;
        if (!host || !/^(127\.0\.0\.1|localhost)(:[0-9]+)?$/.test(host)) {
          next();
          return;
        }
        if (!address || !address.startsWith("/") || address.startsWith("//")) {
          next();
          return;
        }
        const url = new URL(address, "http://" + host);
        if (!(
          url.pathname.startsWith("/v1/") ||
          [
            "/",
            "/replay",
            "/desk.js",
            "/desk.css",
            "/status",
            "/start",
            "/retry",
            "/demo/reset",
            "/demo/speed",
          ].includes(url.pathname)
        )) {
          next();
          return;
        }
        void request(req, res, url).catch(() => {
          if (!res.headersSent)
            json(res, { error: "preview_request_failed" }, 400);
          else res.end();
        });
      });
    },
    transformIndexHtml() {
      return [
        { tag: "meta", attrs: { name: "memscope-recorded-preview" } },
        {
          tag: "script",
          children: `
            const updates = new EventSource('/v1/updates');
            const speed = document.getElementById('preview-workbench-speed');
            updates.addEventListener('preview-rate', (event) => {
              const rate = JSON.parse(event.data);
              speed.textContent = rate === null ? '' : 'Playback ' + rate + '×';
              speed.hidden = rate === null;
            });
            updates.addEventListener('preview-reset', () => {
              updates.close();
              window.location.replace('/workbench');
            });`,
          injectTo: "body",
        },
        {
          tag: "aside",
          attrs: {
            style:
              "display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:0.5rem;padding:.35rem .75rem;border-bottom:1px solid var(--ms-accent-border);background:var(--ms-accent-bg);color:var(--ms-accent-ink);font:500 .8rem system-ui",
          },
          children:
            "Frontend preview · Recorded conversation and evidence <output id='preview-workbench-speed' aria-label='Playback speed' hidden></output> <a href='/replay' style='text-decoration:underline'>Replay</a>",
          injectTo: "body-prepend",
        },
      ];
    },
  };
}
