import { parseEventLog, type LaunchEvent } from "../model/events";
import {
  eventSummary,
  renderApps,
  renderGraph,
  renderMemory,
} from "../renderer/views";

export class Dashboard {
  private readonly logs = new Map<string, LaunchEvent[]>();
  private config: unknown;
  private step = 0;
  private timer: number | undefined;

  public constructor(private readonly root: HTMLElement) {
    this.root.innerHTML = `
      <header><div><p class="eyebrow">TRACE REPLAY</p><h1>Per-app reclaim simulator</h1></div><p id="status">Load policy JSONL files to begin.</p></header>
      <section class="loaders"><label>Event logs <input id="event-files" type="file" accept=".jsonl,application/json" multiple></label><label>Resolved config <input id="config-file" type="file" accept=".json,application/json"></label></section>
      <section class="controls"><label>Policy <select id="policy"></select></label><button id="previous">Previous</button><button id="play">Play</button><button id="next">Next</button><label>Speed <select id="speed"><option value="0.5">0.5×</option><option value="1">1×</option><option value="2" selected>2×</option><option value="5">5×</option><option value="10">10×</option></select></label><input id="timeline" type="range" min="0" max="0" value="0"><output id="step">0 / 0</output></section>
      <section class="panel"><h2>System memory</h2><svg id="memory" viewBox="0 0 900 60"></svg></section>
      <section class="split"><article class="panel"><h2>Event detail</h2><pre id="detail">No event loaded.</pre></article><article class="panel"><h2>Same-step comparison</h2><div id="comparison"></div></article></section>
      <section class="panel"><h2>Cumulative latency</h2><svg id="graph" viewBox="0 0 900 220"></svg></section>
      <section class="panel"><h2>Application memory</h2><div class="legend">file hot · file cold · anon hot · anon cold · <span>evicted</span></div><div id="apps" class="apps"></div></section>
      <details class="panel"><summary>Resolved configuration</summary><pre id="config">No config loaded.</pre></details>`;
    this.bind();
  }

  private element<T extends Element = HTMLElement>(id: string): T {
    const element = this.root.querySelector<T>(`#${id}`);
    if (element === null) throw new Error(`missing dashboard element ${id}`);
    return element;
  }

  private bind(): void {
    this.element<HTMLInputElement>("event-files").addEventListener(
      "change",
      (event) => void this.loadEvents(event),
    );
    this.element<HTMLInputElement>("config-file").addEventListener(
      "change",
      (event) => void this.loadConfig(event),
    );
    this.element<HTMLSelectElement>("policy").addEventListener("change", () =>
      this.render(),
    );
    this.element<HTMLButtonElement>("previous").addEventListener("click", () =>
      this.move(-1),
    );
    this.element<HTMLButtonElement>("next").addEventListener("click", () =>
      this.move(1),
    );
    this.element<HTMLButtonElement>("play").addEventListener("click", () =>
      this.togglePlayback(),
    );
    this.element<HTMLInputElement>("timeline").addEventListener(
      "input",
      (event) => {
        this.step = Number((event.currentTarget as HTMLInputElement).value);
        this.render();
      },
    );
  }

  private async loadEvents(event: Event): Promise<void> {
    const files = (event.currentTarget as HTMLInputElement).files;
    if (files === null) return;
    try {
      for (const file of files) {
        const events = parseEventLog(await file.text());
        const first = events[0];
        if (first !== undefined) this.logs.set(first.policy, events);
      }
      const select = this.element<HTMLSelectElement>("policy");
      select.replaceChildren(
        ...[...this.logs.keys()].map((policy) => new Option(policy, policy)),
      );
      this.step = 0;
      this.render();
    } catch (error) {
      this.element("status").textContent =
        error instanceof Error ? error.message : String(error);
    }
  }

  private async loadConfig(event: Event): Promise<void> {
    const file = (event.currentTarget as HTMLInputElement).files?.[0];
    if (file === undefined) return;
    try {
      this.config = JSON.parse(await file.text()) as unknown;
      this.element("config").textContent = JSON.stringify(this.config, null, 2);
      const visualization = this.visualizationConfig();
      if (typeof visualization?.["default_policy"] === "string") {
        const policy = this.element<HTMLSelectElement>("policy");
        const requested = visualization["default_policy"];
        if ([...policy.options].some((option) => option.value === requested)) {
          policy.value = requested;
        }
      }
      if (typeof visualization?.["playback_events_per_second"] === "number") {
        const speed = this.element<HTMLSelectElement>("speed");
        const requested = String(visualization["playback_events_per_second"]);
        if ([...speed.options].some((option) => option.value === requested)) {
          speed.value = requested;
        }
      }
      this.render();
    } catch (error) {
      this.element("status").textContent = `invalid config: ${String(error)}`;
    }
  }

  private selectedEvents(): LaunchEvent[] {
    return this.logs.get(this.element<HTMLSelectElement>("policy").value) ?? [];
  }

  private move(delta: number): void {
    const events = this.selectedEvents();
    this.step = Math.max(0, Math.min(events.length - 1, this.step + delta));
    this.render();
  }

  private togglePlayback(): void {
    if (this.timer !== undefined) {
      window.clearInterval(this.timer);
      this.timer = undefined;
      this.element<HTMLButtonElement>("play").textContent = "Play";
      return;
    }
    const speed = Number(this.element<HTMLSelectElement>("speed").value);
    this.timer = window.setInterval(() => {
      if (this.step >= this.selectedEvents().length - 1) this.step = 0;
      else this.step += 1;
      this.render();
    }, 1000 / speed);
    this.element<HTMLButtonElement>("play").textContent = "Pause";
  }

  private render(): void {
    const events = this.selectedEvents();
    const current = events[this.step];
    if (current === undefined) return;
    const timeline = this.element<HTMLInputElement>("timeline");
    timeline.max = String(events.length - 1);
    timeline.value = String(this.step);
    this.element("step").textContent = `${this.step + 1} / ${events.length}`;
    this.element("status").textContent =
      `${current.policy} · step ${current.step} · ${current.launched_app}`;
    this.element("detail").textContent = eventSummary(
      current,
      this.visualizationBoolean("show_cost_breakdown", true),
    );
    renderMemory(this.element<SVGSVGElement>("memory"), current, this.config);
    renderApps(
      this.element("apps"),
      current,
      this.maxVisibleApps(),
      this.visualizationBoolean("show_evicted_memory", true),
    );
    renderGraph(this.element<SVGSVGElement>("graph"), this.logs, this.step);
    const comparison = this.element("comparison");
    comparison.replaceChildren(
      ...[...this.logs.entries()].map(([policy, policyEvents]) => {
        const card = document.createElement("p");
        const item = policyEvents[this.step];
        card.textContent =
          item === undefined
            ? `${policy}: unavailable`
            : `${policy}: penalty ${item.launch_penalty.toFixed(2)}, refault ${item.cumulative.refault_pages.toLocaleString()}, cumulative ${item.cumulative.latency.toFixed(2)}`;
        return card;
      }),
    );
  }

  private maxVisibleApps(): number {
    const value = this.visualizationConfig()?.["max_visible_apps"];
    if (typeof value === "number") return value;
    return 30;
  }

  private visualizationConfig(): Record<string, unknown> | undefined {
    if (
      typeof this.config !== "object" ||
      this.config === null ||
      !("visualization" in this.config)
    ) {
      return undefined;
    }
    const visualization = (this.config as { visualization?: unknown })
      .visualization;
    return typeof visualization === "object" && visualization !== null
      ? (visualization as Record<string, unknown>)
      : undefined;
  }

  private visualizationBoolean(key: string, fallback: boolean): boolean {
    const value = this.visualizationConfig()?.[key];
    return typeof value === "boolean" ? value : fallback;
  }
}
