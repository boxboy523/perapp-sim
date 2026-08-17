import {
  aggregateSensitivity,
  parseSensitivitySummary,
  sensitivityFactors,
  sensitivityMetrics,
  uniqueFactorValues,
  type SensitivityFactor,
  type SensitivityMetric,
  type SensitivityPoint,
  type SensitivityRow,
} from "../model/sensitivity";

const labels: Record<SensitivityFactor | SensitivityMetric, string> = {
  sweep__system__capacity_pages: "Physical capacity (pages)",
  sweep__app_profile__size_dispersion_sigma: "App size dispersion (σ)",
  sweep__app_profile__override_hot_ratio: "Hot-page ratio",
  average_launch_penalty: "Mean launch penalty",
  total_simulated_latency: "Total normalized latency",
  oracle_regret: "Oracle regret",
  total_refault_pages: "Refault pages",
  hot_refault_pages: "Hot refault pages",
  total_reclaimed_pages: "Reclaimed pages",
};

const format = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const colors = ["#5fe0bf", "#48cae4", "#f9c74f", "#f9844a", "#b388eb"];

export class SensitivityDashboard {
  private rows: SensitivityRow[] = [];
  private controlsInitialized = false;

  public constructor(private readonly root: HTMLElement) {
    this.root.innerHTML = `
      <nav class="page-nav"><a href="/">Trace replay</a><a href="/multi-user.html">Multi-user statistics</a><a class="current" href="/sensitivity.html">Sensitivity</a></nav>
      <header><div><p class="eyebrow">CONTROLLED EXPERIMENT</p><h1>Policy sensitivity</h1></div><p id="sensitivity-status">Load a combined batch summary.</p></header>
      <section class="loaders"><label>Combined summary.json <input id="sensitivity-file" type="file" accept=".json,application/json"></label></section>
      <section id="sensitivity-controls" class="controls" hidden>
        <label>X axis <select id="x-factor"></select></label>
        <label>Metric <select id="metric"></select></label>
        <span id="fixed-controls" class="controls inline-controls"></span>
      </section>
      <section id="sensitivity-overview" class="metric-cards"></section>
      <section class="panel"><h2>Seed-mean policy comparison</h2><p class="metric-note">Each point is the arithmetic mean across matching seeds. Lower is better. Oracle-page is an offline lower bound.</p><div class="table-scroll"><svg id="sensitivity-chart" class="sensitivity-chart" viewBox="0 0 1000 460" role="img" aria-label="Sensitivity line chart"></svg></div></section>
      <section class="panel"><h2>Values for selected slice</h2><div class="table-scroll"><table><thead><tr><th>X value</th><th>Policy</th><th>Seed mean</th><th>Samples</th></tr></thead><tbody id="sensitivity-table"></tbody></table></div></section>
      <section class="panel"><h2>How to read this view</h2><p class="metric-note">Choose one variable for the X axis and hold the other two constant. This preserves the experiment's controlled comparison. Latency values are normalized, not milliseconds.</p></section>`;
    this.element<HTMLInputElement>("sensitivity-file").addEventListener(
      "change",
      (event) => void this.loadFile(event),
    );
  }

  private element<T extends Element = HTMLElement>(id: string): T {
    const element = this.root.querySelector<T>(`#${id}`);
    if (element === null) throw new Error(`missing sensitivity element ${id}`);
    return element;
  }

  private async loadFile(event: Event): Promise<void> {
    const file = (event.currentTarget as HTMLInputElement).files?.[0];
    if (file === undefined) return;
    try {
      this.rows = parseSensitivitySummary(await file.text());
      this.initializeControls();
      this.render();
      this.status(
        `${file.name} · ${this.rows.length.toLocaleString()} policy rows`,
      );
    } catch (error) {
      this.rows = [];
      this.status(error);
    }
  }

  private initializeControls(): void {
    const x = this.element<HTMLSelectElement>("x-factor");
    x.replaceChildren(
      ...sensitivityFactors.map((factor) => new Option(labels[factor], factor)),
    );
    const metric = this.element<HTMLSelectElement>("metric");
    metric.replaceChildren(
      ...sensitivityMetrics.map((item) => new Option(labels[item], item)),
    );
    if (!this.controlsInitialized) {
      x.addEventListener("change", () => {
        this.renderFixedControls();
        this.render();
      });
      metric.addEventListener("change", () => this.render());
      this.controlsInitialized = true;
    }
    this.element("sensitivity-controls").removeAttribute("hidden");
    this.renderFixedControls();
  }

  private renderFixedControls(): void {
    const xFactor = this.element<HTMLSelectElement>("x-factor")
      .value as SensitivityFactor;
    const container = this.element("fixed-controls");
    container.replaceChildren(
      ...sensitivityFactors
        .filter((factor) => factor !== xFactor)
        .map((factor) => {
          const label = document.createElement("label");
          label.textContent = `${labels[factor]} `;
          const select = document.createElement("select");
          select.dataset.factor = factor;
          select.replaceChildren(
            ...uniqueFactorValues(this.rows, factor).map(
              (value) => new Option(format.format(value), String(value)),
            ),
          );
          select.addEventListener("change", () => this.render());
          label.append(select);
          return label;
        }),
    );
  }

  private selectedPoints(): {
    points: SensitivityPoint[];
    xFactor: SensitivityFactor;
    metric: SensitivityMetric;
  } {
    const xFactor = this.element<HTMLSelectElement>("x-factor")
      .value as SensitivityFactor;
    const metric = this.element<HTMLSelectElement>("metric")
      .value as SensitivityMetric;
    const fixed: Partial<Record<SensitivityFactor, number>> = {};
    for (const select of this.root.querySelectorAll<HTMLSelectElement>(
      "#fixed-controls select",
    )) {
      fixed[select.dataset.factor as SensitivityFactor] = Number(select.value);
    }
    return {
      points: aggregateSensitivity(this.rows, xFactor, fixed, metric),
      xFactor,
      metric,
    };
  }

  private render(): void {
    if (this.rows.length === 0) return;
    const { points, xFactor, metric } = this.selectedPoints();
    const policies = [...new Set(points.map((point) => point.policy))];
    const runs = new Set(this.rows.map((row) => row.run_id)).size;
    const seeds = new Set(this.rows.map((row) => row.seed)).size;
    this.replace("#sensitivity-overview", [
      this.card("Resolved runs", String(runs)),
      this.card("Seeds", String(seeds)),
      this.card("Policies", policies.join(", ")),
      this.card("Selected metric", labels[metric]),
    ]);
    this.renderChart(points, xFactor, metric, policies);
    this.replace(
      "#sensitivity-table",
      points.map((point) => {
        const row = document.createElement("tr");
        row.innerHTML = `<td>${format.format(point.factorValue)}</td><th>${point.policy}</th><td>${format.format(point.mean)}</td><td>${point.samples}</td>`;
        return row;
      }),
    );
  }

  private renderChart(
    points: SensitivityPoint[],
    xFactor: SensitivityFactor,
    metric: SensitivityMetric,
    policies: string[],
  ): void {
    const svg = this.element<SVGSVGElement>("sensitivity-chart");
    if (points.length === 0) {
      svg.innerHTML = `<text x="500" y="210" text-anchor="middle" class="chart-tick">No rows match this slice.</text>`;
      return;
    }
    const xs = [...new Set(points.map((point) => point.factorValue))].sort(
      (a, b) => a - b,
    );
    const maxY = Math.max(...points.map((point) => point.mean), 1);
    const left = 90;
    const right = 960;
    const top = 35;
    const bottom = 350;
    const xPosition = (value: number): number =>
      xs.length === 1
        ? (left + right) / 2
        : left + (xs.indexOf(value) / (xs.length - 1)) * (right - left);
    const yPosition = (value: number): number =>
      bottom - (value / maxY) * (bottom - top);
    const grid = Array.from({ length: 5 }, (_, index) => {
      const value = (maxY * index) / 4;
      const y = yPosition(value);
      return `<line x1="${left}" y1="${y}" x2="${right}" y2="${y}" class="chart-grid"/><text x="${left - 12}" y="${y + 4}" text-anchor="end" class="chart-tick">${format.format(value)}</text>`;
    }).join("");
    const series = policies
      .map((policy, index) => {
        const items = points.filter((point) => point.policy === policy);
        const color = colors[index % colors.length];
        const coordinates = items
          .map(
            (point) =>
              `${xPosition(point.factorValue)},${yPosition(point.mean)}`,
          )
          .join(" ");
        const circles = items
          .map(
            (point) =>
              `<circle cx="${xPosition(point.factorValue)}" cy="${yPosition(point.mean)}" r="5" fill="${color}"><title>${policy}: ${format.format(point.mean)} (${point.samples} seeds)</title></circle>`,
          )
          .join("");
        return `<polyline points="${coordinates}" fill="none" stroke="${color}" stroke-width="3"/>${circles}<g transform="translate(${left + index * 190} 432)"><line x2="24" stroke="${color}" stroke-width="3"/><text x="31" y="4" class="chart-tick">${policy}</text></g>`;
      })
      .join("");
    const ticks = xs
      .map(
        (value) =>
          `<text x="${xPosition(value)}" y="373" text-anchor="middle" class="chart-tick">${format.format(value)}</text>`,
      )
      .join("");
    svg.innerHTML = `${grid}<line x1="${left}" y1="${bottom}" x2="${right}" y2="${bottom}" class="chart-axis"/>${series}${ticks}<text x="525" y="400" text-anchor="middle" class="chart-label">${labels[xFactor]}</text><text transform="translate(20 190) rotate(-90)" text-anchor="middle" class="chart-label">${labels[metric]}</text>`;
  }

  private status(value: unknown): void {
    this.element("sensitivity-status").textContent =
      value instanceof Error ? value.message : String(value);
  }

  private card(label: string, value: string): HTMLElement {
    const card = document.createElement("article");
    card.className = "metric-card";
    card.innerHTML = `<span>${label}</span><strong>${value}</strong>`;
    return card;
  }

  private replace(selector: string, children: HTMLElement[]): void {
    this.root.querySelector(selector)?.replaceChildren(...children);
  }
}
