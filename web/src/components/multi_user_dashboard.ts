import {
  parseMultiUserSummary,
  rankedPolicies,
  type MultiUserSummary,
} from "../model/multi_user";

const format = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const percent = new Intl.NumberFormat("en-US", {
  style: "percent",
  maximumFractionDigits: 1,
});

export class MultiUserDashboard {
  public constructor(private readonly root: HTMLElement) {
    this.root.innerHTML = `
      <nav class="page-nav"><a href="/">Trace replay</a><a class="current" href="/multi-user.html">Multi-user statistics</a><a href="/sensitivity.html">Sensitivity</a></nav>
      <header><div><p class="eyebrow">BATCH EVALUATION</p><h1>Multi-user policy statistics</h1></div><p id="multi-status">Loading bundled result…</p></header>
      <section class="loaders"><label>Winner summary <input id="summary-file" type="file" accept=".json,application/json"></label></section>
      <section id="overview" class="metric-cards"></section>
      <section class="panel"><h2>Launch-weighted ranking</h2><p class="metric-note">Lower penalty and Oracle regret are better. Launch weighting gives each replayed step equal influence.</p><div id="weighted-ranking" class="ranking"></div></section>
      <section class="panel"><h2>User-weighted vs launch-weighted</h2><div class="table-scroll"><table><thead><tr><th>Policy</th><th>Win/tie users</th><th>User win rate</th><th>Launch-weighted win rate</th><th>User-mean penalty</th><th>Launch-weighted penalty</th><th>Weighted Oracle regret</th></tr></thead><tbody id="policy-table"></tbody></table></div></section>
      <section class="panel"><h2>Windowed refault rate</h2><p class="metric-note">An eviction counts only when its full observation window fits inside the trace. Lower is better.</p><div id="windowed-refault" class="table-scroll"></div></section>
      <section class="panel"><h2>Winner sets</h2><div id="winner-sets" class="winner-grid"></div></section>`;
    this.root
      .querySelector<HTMLInputElement>("#summary-file")
      ?.addEventListener("change", (event) => void this.loadFile(event));
    void this.loadDefault();
  }

  private async loadDefault(): Promise<void> {
    try {
      const response = await fetch("/examples/multi-user/winner-summary.json");
      if (!response.ok)
        throw new Error("bundled multi-user result unavailable");
      this.render(parseMultiUserSummary(await response.text()));
    } catch (error) {
      this.status(error);
    }
  }

  private async loadFile(event: Event): Promise<void> {
    const file = (event.currentTarget as HTMLInputElement).files?.[0];
    if (file === undefined) return;
    try {
      this.render(parseMultiUserSummary(await file.text()));
    } catch (error) {
      this.status(error);
    }
  }

  private status(value: unknown): void {
    const status = this.root.querySelector("#multi-status");
    if (status !== null) {
      status.textContent =
        value instanceof Error ? value.message : String(value);
    }
  }

  private render(summary: MultiUserSummary): void {
    const ranking = rankedPolicies(summary);
    const winner = ranking[0];
    this.status(
      `${summary.users} users · ${summary.total_launches.toLocaleString()} launches · ${summary.workers} workers`,
    );
    this.replace("#overview", [
      this.card("Users", summary.users.toLocaleString()),
      this.card("Total launches", summary.total_launches.toLocaleString()),
      this.card("Weighted winner", winner?.[0] ?? "—"),
      this.card("Tie users", summary.tie_users.toLocaleString()),
    ]);

    const maxPenalty = Math.max(
      ...ranking.map(([, item]) => item.launch_weighted_penalty),
    );
    this.replace(
      "#weighted-ranking",
      ranking.map(([name, item], index) => {
        const row = document.createElement("div");
        row.className = "rank-row";
        const width = (item.launch_weighted_penalty / maxPenalty) * 100;
        row.innerHTML = `<strong>${index + 1}. ${name}</strong><div class="rank-track"><i style="width:${width}%"></i></div><span>${format.format(item.launch_weighted_penalty)} penalty · ${format.format(item.launch_weighted_oracle_regret)} regret</span>`;
        return row;
      }),
    );

    this.replace(
      "#policy-table",
      ranking.map(([name, item]) => {
        const row = document.createElement("tr");
        row.innerHTML = `<th>${name}</th><td>${item.win_or_tie_users}</td><td>${percent.format(item.win_or_tie_ratio)}</td><td>${percent.format(item.launch_weighted_win_or_tie_ratio)}</td><td>${format.format(item.mean_penalty_per_launch)}</td><td>${format.format(item.launch_weighted_penalty)}</td><td>${format.format(item.launch_weighted_oracle_regret)}</td>`;
        return row;
      }),
    );

    this.replace(
      "#winner-sets",
      Object.entries(summary.winner_sets)
        .sort(([, a], [, b]) => b - a)
        .map(([name, count]) => this.card(name, `${count} users`)),
    );

    const windows = Object.keys(ranking[0]?.[1].windowed_refault_rates ?? {})
      .map(Number)
      .sort((a, b) => a - b);
    const windowed = document.createElement("table");
    windowed.innerHTML = `<thead><tr><th>Policy</th>${windows.map((window) => `<th>≤ ${window} ticks</th>`).join("")}</tr></thead><tbody>${ranking
      .map(
        ([name, item]) =>
          `<tr><th>${name}</th>${windows
            .map((window) => {
              const rate = item.windowed_refault_rates[String(window)];
              return `<td>${rate === null || rate === undefined ? "n/a" : percent.format(rate)}</td>`;
            })
            .join("")}</tr>`,
      )
      .join("")}</tbody>`;
    this.root.querySelector("#windowed-refault")?.replaceChildren(windowed);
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
