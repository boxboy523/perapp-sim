import { parseEventLog, type LaunchEvent } from "../model/events";
import { parsePlaygroundCommand } from "../model/commands";
import {
  eventSummary,
  renderApps,
  renderGraph,
  renderMemory,
  renderSequence,
} from "../renderer/views";

export class Dashboard {
  private readonly logs = new Map<string, LaunchEvent[]>();
  private config: unknown;
  private step = 0;
  private timer: number | undefined;

  public constructor(private readonly root: HTMLElement) {
    this.root.innerHTML = `
      <nav class="page-nav"><a class="current" href="/">Trace replay</a><a href="/multi-user.html">Multi-user statistics</a><a href="/sensitivity.html">Sensitivity</a></nav>
      <header><div><p class="eyebrow">TRACE REPLAY</p><h1>Per-app reclaim simulator</h1></div><p id="status">Load policy JSONL files to begin.</p></header>
      <section class="loaders"><button id="load-playground">Reload 3-app playground</button><label>Event logs <input id="event-files" type="file" accept=".jsonl,application/json" multiple></label><label>Resolved config <input id="config-file" type="file" accept=".json,application/json"></label></section>
      <section class="command-bar"><span class="prompt">$</span><input id="command" type="text" value="next" aria-label="Playground command"><button id="run-command">Run command</button><code id="command-result">Commands: next, prev, goto, policy, play, pause, reset, help</code></section>
      <section class="controls"><label>Policy <select id="policy"></select></label><button id="previous">Previous</button><button id="play">Play</button><button id="next">Next</button><label>Speed <select id="speed"><option value="0.5">0.5×</option><option value="1">1×</option><option value="2" selected>2×</option><option value="5">5×</option><option value="10">10×</option></select></label><input id="timeline" type="range" min="0" max="0" value="0"><output id="step">0 / 0</output></section>
      <section class="panel"><h2>System memory</h2><svg id="memory" viewBox="0 0 900 60"></svg></section>
      <section class="panel"><h2>Policy sequence</h2><div id="sequence"></div></section>
      <section class="panel"><h2>Application memory</h2><div class="legend"><span><i class="file_hot"></i>File Hot</span><span><i class="anon_hot"></i>Anon Hot</span><span><i class="file_cold"></i>File Cold</span><span><i class="anon_cold"></i>Anon Cold</span><span><i class="nonresident">×</i>Nonresident</span><span><i class="access-outline"></i>Accessed segment</span><span><i class="reclaim-outline"></i>Evicted this step</span></div><div id="apps" class="apps"></div></section>
      <section class="split"><article class="panel"><h2>Event detail</h2><pre id="detail">No event loaded.</pre></article><article class="panel"><h2>Same-step comparison</h2><div id="comparison"></div></article></section>
      <section class="panel"><h2>Cumulative latency</h2><svg id="graph" viewBox="0 0 900 260"></svg></section>
      <details class="panel"><summary>Resolved configuration</summary><pre id="config">No config loaded.</pre></details>`;
    this.bind();
    void this.loadPlayground();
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
    this.element<HTMLButtonElement>("load-playground").addEventListener(
      "click",
      () => void this.loadPlayground(),
    );
    this.element<HTMLButtonElement>("run-command").addEventListener(
      "click",
      () => this.runCommand(),
    );
    this.element<HTMLInputElement>("command").addEventListener(
      "keydown",
      (event) => {
        if (event.key === "Enter") this.runCommand();
      },
    );
  }

  private async loadEvents(event: Event): Promise<void> {
    const files = (event.currentTarget as HTMLInputElement).files;
    if (files === null) return;
    try {
      this.logs.clear();
      for (const file of files) {
        const events = parseEventLog(await file.text());
        const first = events[0];
        if (first !== undefined) this.logs.set(first.policy, events);
      }
      this.refreshPolicyOptions();
      this.step = 0;
      this.render();
    } catch (error) {
      this.element("status").textContent =
        error instanceof Error ? error.message : String(error);
    }
  }

  private async loadPlayground(): Promise<void> {
    try {
      const base = "/examples/playground";
      const manifestResponse = await fetch(`${base}/manifest.json`);
      if (!manifestResponse.ok)
        throw new Error("playground manifest unavailable");
      const manifest = (await manifestResponse.json()) as {
        config: string;
        events: string[];
      };
      this.logs.clear();
      for (const eventFile of manifest.events) {
        const response = await fetch(`${base}/${eventFile}`);
        if (!response.ok)
          throw new Error(`playground log unavailable: ${eventFile}`);
        const events = parseEventLog(await response.text());
        const first = events[0];
        if (first !== undefined) this.logs.set(first.policy, events);
      }
      const configResponse = await fetch(`${base}/${manifest.config}`);
      if (!configResponse.ok) throw new Error("playground config unavailable");
      this.config = (await configResponse.json()) as unknown;
      this.element("config").textContent = JSON.stringify(this.config, null, 2);
      this.refreshPolicyOptions();
      this.applyVisualizationDefaults();
      this.step = 0;
      this.element("command-result").textContent =
        "Loaded real Python trace: 3 apps × about 100 pages.";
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
      this.applyVisualizationDefaults();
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
      this.pausePlayback();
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

  private pausePlayback(): void {
    if (this.timer !== undefined) window.clearInterval(this.timer);
    this.timer = undefined;
    this.element<HTMLButtonElement>("play").textContent = "Play";
  }

  private runCommand(): void {
    const input = this.element<HTMLInputElement>("command");
    const output = this.element("command-result");
    try {
      const command = parsePlaygroundCommand(input.value);
      if (command.name === "next") this.move(command.count);
      else if (command.name === "prev") this.move(-command.count);
      else if (command.name === "goto") {
        const index = this.selectedEvents().findIndex(
          (event) => event.step === command.step,
        );
        if (index < 0) throw new Error(`Step ${command.step} is unavailable`);
        this.step = index;
        this.render();
      } else if (command.name === "policy") {
        const policy = this.element<HTMLSelectElement>("policy");
        if (!this.logs.has(command.policy)) {
          throw new Error(`Unknown policy: ${command.policy}`);
        }
        policy.value = command.policy;
        this.render();
      } else if (command.name === "play") {
        this.pausePlayback();
        if (command.speed !== undefined) {
          const speed = this.element<HTMLSelectElement>("speed");
          const value = String(command.speed);
          if (![...speed.options].some((option) => option.value === value)) {
            speed.append(new Option(`${value}×`, value));
          }
          speed.value = value;
        }
        this.togglePlayback();
      } else if (command.name === "pause") this.pausePlayback();
      else if (command.name === "reset") {
        this.pausePlayback();
        this.step = 0;
        this.render();
      } else {
        output.textContent =
          "next [n] · prev [n] · goto <step> · policy <name> · play [speed] · pause · reset";
        return;
      }
      output.textContent = `ok: ${input.value}`;
    } catch (error) {
      output.textContent =
        error instanceof Error ? error.message : String(error);
    }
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
      this.segmentGranularity(),
    );
    renderSequence(this.element("sequence"), current, this.config);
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

  private segmentGranularity(): number {
    if (typeof this.config !== "object" || this.config === null) return 10;
    const policy = (this.config as { policy?: unknown }).policy;
    if (typeof policy !== "object" || policy === null) return 10;
    const lru = (policy as { lru?: unknown }).lru;
    if (typeof lru !== "object" || lru === null) return 10;
    const value = (lru as { group_granularity_pages?: unknown })
      .group_granularity_pages;
    return typeof value === "number" && value > 0 ? value : 10;
  }

  private refreshPolicyOptions(): void {
    const select = this.element<HTMLSelectElement>("policy");
    select.replaceChildren(
      ...[...this.logs.keys()].map((policy) => new Option(policy, policy)),
    );
  }

  private applyVisualizationDefaults(): void {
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
