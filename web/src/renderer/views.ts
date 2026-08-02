import type { AppSnapshot, LaunchEvent, MemoryClass } from "../model/events";

const SVG_NS = "http://www.w3.org/2000/svg";
const memoryClasses: MemoryClass[] = [
  "file_hot",
  "file_cold",
  "anon_hot",
  "anon_cold",
];

function svgElement<K extends keyof SVGElementTagNameMap>(
  name: K,
  attributes: Record<string, string>,
): SVGElementTagNameMap[K] {
  const element = document.createElementNS(SVG_NS, name);
  for (const [key, value] of Object.entries(attributes)) {
    element.setAttribute(key, value);
  }
  return element;
}

export function renderMemory(
  svg: SVGSVGElement,
  event: LaunchEvent,
  config: unknown,
): void {
  svg.replaceChildren();
  const capacity =
    event.memory_after.used_pages + event.memory_after.free_pages;
  const width = 900;
  const usedWidth =
    capacity === 0 ? 0 : (event.memory_after.used_pages / capacity) * width;
  svg.append(
    svgElement("rect", {
      x: "0",
      y: "12",
      width: String(width),
      height: "34",
      class: "memory-free",
    }),
    svgElement("rect", {
      x: "0",
      y: "12",
      width: String(usedWidth),
      height: "34",
      class: "memory-used",
    }),
  );
  const system =
    typeof config === "object" && config !== null && "system" in config
      ? (
          config as {
            system?: {
              low_watermark_ratio?: number;
              high_watermark_ratio?: number;
            };
          }
        ).system
      : undefined;
  for (const [ratio, label] of [
    [system?.low_watermark_ratio, "low"],
    [system?.high_watermark_ratio, "high"],
  ] as const) {
    if (typeof ratio === "number") {
      const x = width * (1 - ratio);
      svg.append(
        svgElement("line", {
          x1: String(x),
          x2: String(x),
          y1: "5",
          y2: "54",
          class: `watermark ${label}`,
        }),
      );
    }
  }
  const text = svgElement("text", { x: "10", y: "35", class: "memory-label" });
  text.textContent = `used ${event.memory_after.used_pages.toLocaleString()} / ${capacity.toLocaleString()} pages`;
  svg.append(text);
}

function pages(
  app: AppSnapshot,
  prefix: "resident" | "evicted",
  memoryClass: MemoryClass,
): number {
  return app[`${prefix}_${memoryClass}`];
}

export function renderApps(
  container: HTMLElement,
  event: LaunchEvent,
  maxApps: number,
  showEvicted = true,
  segmentGranularity = 10,
): void {
  container.replaceChildren();
  const victims = new Set(event.reclaim.victims.map((victim) => victim.app_id));
  for (const app of (event.apps ?? []).slice(0, maxApps)) {
    const reclaimedByClass = new Map<MemoryClass, number>();
    for (const victim of event.reclaim.victims) {
      if (victim.app_id !== app.app_id) continue;
      reclaimedByClass.set(
        victim.memory_class,
        (reclaimedByClass.get(victim.memory_class) ?? 0) + victim.pages,
      );
    }
    const card = document.createElement("article");
    card.className = "app-card";
    if (app.app_id === event.launched_app) card.classList.add("launched");
    if (victims.has(app.app_id)) card.classList.add("victim");
    const title = document.createElement("h3");
    title.textContent = `${app.app_id} · ${app.queue_state}`;
    if (app.app_id === event.launched_app) {
      const activity = document.createElement("p");
      const accessed = Object.values(event.accessed_pages).reduce(
        (sum, value) => sum + value,
        0,
      );
      activity.className = "activity";
      activity.textContent = `accessed ${accessed.toLocaleString()} · refault ${(event.refault.file_pages + event.refault.anon_pages).toLocaleString()}`;
      card.append(title, activity);
    } else {
      card.append(title);
    }
    const svg = svgElement("svg", { viewBox: "0 0 400 42", role: "img" });
    const total = memoryClasses.reduce(
      (sum, memoryClass) =>
        sum +
        pages(app, "resident", memoryClass) +
        (showEvicted ? pages(app, "evicted", memoryClass) : 0),
      0,
    );
    if (total <= 120) {
      const grid = document.createElement("div");
      grid.className = "page-grid";
      for (const memoryClass of memoryClasses) {
        const resident = pages(app, "resident", memoryClass);
        const evicted = showEvicted ? pages(app, "evicted", memoryClass) : 0;
        const groupTotal = resident + evicted;
        const reclaimed = Math.min(
          reclaimedByClass.get(memoryClass) ?? 0,
          evicted,
        );
        const accessed = new Set(event.accessed_segments?.[memoryClass] ?? []);
        for (let pageIndex = 0; pageIndex < groupTotal; pageIndex += 1) {
          const page = document.createElement("span");
          const isResident = pageIndex < resident;
          page.className = `page ${memoryClass}`;
          if (!isResident) page.classList.add("nonresident");
          if (
            !isResident &&
            pageIndex >= resident &&
            pageIndex < resident + reclaimed
          ) {
            page.classList.add("reclaimed");
          }
          if (
            app.app_id === event.launched_app &&
            accessed.has(Math.floor(pageIndex / segmentGranularity))
          ) {
            page.classList.add("accessed");
          }
          page.title = `${app.app_id} ${memoryClass} page ${pageIndex} · ${isResident ? "resident" : "nonresident (evicted)"}${page.classList.contains("accessed") ? " · accessed segment" : ""}${page.classList.contains("reclaimed") ? " · evicted this step" : ""}`;
          grid.append(page);
        }
      }
      card.append(grid);
      container.append(card);
      continue;
    }
    let x = 0;
    for (const memoryClass of memoryClasses) {
      const resident = pages(app, "resident", memoryClass);
      const evicted = showEvicted ? pages(app, "evicted", memoryClass) : 0;
      const groupTotal = resident + evicted;
      const reclaimed = Math.min(
        reclaimedByClass.get(memoryClass) ?? 0,
        evicted,
      );
      const width = total === 0 ? 0 : (groupTotal / total) * 400;
      const residentRatio = groupTotal === 0 ? 0 : resident / groupTotal;
      svg.append(
        svgElement("rect", {
          x: String(x),
          y: "2",
          width: String(width * residentRatio),
          height: "38",
          class: `group ${memoryClass}`,
        }),
      );
      if (showEvicted) {
        svg.append(
          svgElement("rect", {
            x: String(x + width * residentRatio),
            y: "2",
            width: String(width * (1 - residentRatio)),
            height: "38",
            class: `group ${memoryClass} nonresident`,
          }),
        );
      }
      if (reclaimed > 0) {
        svg.append(
          svgElement("rect", {
            x: String(x + width * residentRatio),
            y: "2",
            width: String(width * (reclaimed / groupTotal)),
            height: "38",
            class: "reclaimed-range",
          }),
        );
      }
      x += width;
    }
    card.append(svg);
    container.append(card);
  }
}

const policyDescriptions: Record<string, string> = {
  lru: "Global CLOCK scans fixed-size segments. Referenced segments get a second chance; unreferenced segments become victims.",
  perapp:
    "Cold classes are exhausted globally first; within each class, lower frequency/recency priority apps are selected first.",
  "2q": "Cold classes are exhausted first. Within each class, inactive queue apps precede active queue apps.",
  hierarchical:
    "Inactive apps are reclaimed as whole-app batches. Only after that are active apps reclaimed cold-first.",
  "oracle-page":
    "Offline reference: page groups whose next future access is farthest away are selected first.",
};

export function renderSequence(
  container: HTMLElement,
  event: LaunchEvent,
  config: unknown,
): void {
  container.replaceChildren();
  const accessed = Object.values(event.accessed_pages).reduce(
    (sum, value) => sum + value,
    0,
  );
  const refaulted = event.refault.file_pages + event.refault.anon_pages;
  const required = refaulted + event.required_pages.new_anon;
  const expectedFree = event.memory_before.free_pages - required;
  const freeAfterEvict =
    event.memory_before.free_pages + event.reclaim.actual_pages;
  const freeAfterRefault = freeAfterEvict - refaulted;
  const capacity =
    event.memory_before.free_pages + event.memory_before.used_pages;
  const system =
    typeof config === "object" && config !== null && "system" in config
      ? (
          config as {
            system?: {
              low_watermark_ratio?: number;
              high_watermark_ratio?: number;
            };
          }
        ).system
      : undefined;
  const lowPages =
    typeof system?.low_watermark_ratio === "number"
      ? Math.floor(capacity * system.low_watermark_ratio)
      : undefined;
  const highPages =
    typeof system?.high_watermark_ratio === "number"
      ? Math.floor(capacity * system.high_watermark_ratio)
      : undefined;
  const lowLabel = lowPages === undefined ? "unknown (load config)" : lowPages;
  const highLabel =
    highPages === undefined ? "unknown (load config)" : highPages;
  const stages = [
    {
      title: "1 · Launch request",
      description: `${event.launched_app} starts; free memory ${event.memory_before.free_pages}`,
      kind: "normal",
    },
    {
      title: "2 · Resolve accesses",
      description: `${accessed} touched → ${refaulted} refault + ${event.required_pages.new_anon} new anon = ${required} required`,
      kind: "normal",
    },
    {
      title: "3 · Predict pressure",
      description: `${event.memory_before.free_pages} free − ${required} required = ${expectedFree}; low watermark ${lowLabel}`,
      kind: event.reclaim.triggered ? "pressure" : "safe",
    },
    {
      title: "4 · Set target",
      description: event.reclaim.triggered
        ? `restore expected free to high ${highLabel}: target ${event.reclaim.target_pages}`
        : `expected free ${expectedFree} stays above low ${lowLabel}; target 0`,
      kind: event.reclaim.triggered ? "pressure" : "skipped",
    },
    {
      title: "5 · Select victims",
      description: event.reclaim.triggered
        ? `${event.policy} scans ${event.reclaim.scanned_pages} pages and returns ${event.reclaim.victims.length} ordered victim groups`
        : "skipped: reclaim was not requested",
      kind: event.reclaim.triggered ? "decision" : "skipped",
    },
    {
      title: "6 · Evict",
      description: event.reclaim.triggered
        ? `free ${event.memory_before.free_pages} + ${event.reclaim.actual_pages} reclaimed = ${freeAfterEvict}${event.reclaim.over_reclaim_pages > 0 ? `; over-reclaim ${event.reclaim.over_reclaim_pages}` : ""}`
        : `no pages evicted; free remains ${freeAfterEvict}`,
      kind: event.reclaim.triggered ? "evict" : "skipped",
    },
    {
      title: "7 · Refault",
      description: `${event.refault.file_pages} file + ${event.refault.anon_pages} anon return; free ${freeAfterEvict} → ${freeAfterRefault}`,
      kind: refaulted > 0 ? "action" : "skipped",
    },
    {
      title: "8 · Allocate",
      description: `${event.required_pages.new_anon} new anon allocated; free ${freeAfterRefault} → ${event.memory_after.free_pages}`,
      kind: event.required_pages.new_anon > 0 ? "action" : "skipped",
    },
    {
      title: "9 · Commit",
      description: `state valid; free ${event.memory_after.free_pages}, launch penalty ${event.launch_penalty.toFixed(2)}`,
      kind: "complete",
    },
  ] as const;
  const flow = document.createElement("div");
  flow.className = "sequence-flow";
  stages.forEach(({ title, description, kind }, index) => {
    const stage = document.createElement("article");
    stage.className = `sequence-stage ${kind}`;
    const heading = document.createElement("strong");
    heading.textContent = title;
    const detail = document.createElement("span");
    detail.textContent = description;
    stage.append(heading, detail);
    flow.append(stage);
    if (index < stages.length - 1) {
      const arrow = document.createElement("span");
      arrow.className = "sequence-arrow";
      arrow.textContent = "→";
      flow.append(arrow);
    }
  });
  const explanation = document.createElement("p");
  explanation.className = "policy-explanation";
  explanation.textContent =
    policyDescriptions[event.policy] ??
    "Victims are read directly from the Python-generated event log.";
  const victims = document.createElement("ol");
  victims.className = "victim-sequence";
  for (const [index, victim] of event.reclaim.victims.entries()) {
    const item = document.createElement("li");
    item.textContent = `victim ${index + 1}: ${victim.app_id} / ${victim.memory_class} / ${victim.pages} pages${victim.segment_id ? ` / ${victim.segment_id}` : ""}${victim.whole_app_batch ? " / whole-app batch" : ""}`;
    victims.append(item);
  }
  if (event.reclaim.victims.length === 0) {
    const item = document.createElement("li");
    item.textContent = "No victim at this step.";
    victims.append(item);
  }
  container.append(explanation, flow, victims);
}

export function renderGraph(
  svg: SVGSVGElement,
  logs: ReadonlyMap<string, LaunchEvent[]>,
  step: number,
): void {
  svg.replaceChildren();
  const width = 900;
  const height = 220;
  const visible = [...logs.entries()].map(
    ([policy, events]) => [policy, events.slice(0, step + 1)] as const,
  );
  const maximum = Math.max(
    1,
    ...visible.flatMap(([, events]) =>
      events.map((event) => event.cumulative.latency),
    ),
  );
  visible.forEach(([policy, events], index) => {
    if (events.length === 0) return;
    const points = events.map((event, pointIndex) => {
      const x =
        events.length === 1 ? 0 : (pointIndex / Math.max(1, step)) * width;
      const y = height - (event.cumulative.latency / maximum) * (height - 20);
      return `${x},${y}`;
    });
    const line = svgElement("polyline", {
      points: points.join(" "),
      class: `chart-line color-${index % 6}`,
    });
    const label = svgElement("text", {
      x: "8",
      y: String(18 + index * 18),
      class: `chart-label color-${index % 6}`,
    });
    label.textContent = policy;
    svg.append(line, label);
  });
}

export function eventSummary(
  event: LaunchEvent,
  showCostBreakdown = true,
): string {
  const lines = [
    `launch: ${event.launched_app}`,
    `session: ${event.session_duration_seconds.toFixed(2)}s`,
    `accessed: file hot ${event.accessed_pages.file_hot}, file cold ${event.accessed_pages.file_cold}, anon hot ${event.accessed_pages.anon_hot}, anon cold ${event.accessed_pages.anon_cold}`,
    `required: file refault ${event.required_pages.file_refault}, anon refault ${event.required_pages.anon_refault}, new anon ${event.required_pages.new_anon}`,
    `reclaim: ${event.reclaim.actual_pages}/${event.reclaim.target_pages} pages, over ${event.reclaim.over_reclaim_pages}, scanned ${event.reclaim.scanned_pages}`,
    `refault: file ${event.refault.file_pages}, anon ${event.refault.anon_pages}`,
  ];
  lines.push(
    showCostBreakdown
      ? `latency: reclaim ${event.reclaim.latency.toFixed(2)} + refault ${event.refault.latency.toFixed(2)} = ${event.launch_penalty.toFixed(2)}`
      : `launch latency: ${event.launch_penalty.toFixed(2)}`,
    `cumulative latency: ${event.cumulative.latency.toFixed(2)}`,
  );
  return lines.join("\n");
}
