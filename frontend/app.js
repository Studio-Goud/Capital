/* ============================================================
   Trading Bot Dashboard — app.js
   ============================================================ */

const REFRESH_INTERVAL_MS = 60_000;   // signalen & status elk minuut
let portfolioChart = null;
let miniCharts = {};

// ---------------------------------------------------------------- formatters

const eur = (v) =>
  new Intl.NumberFormat("nl-NL", { style: "currency", currency: "EUR" }).format(v);

const pct = (v) => (v >= 0 ? "+" : "") + v.toFixed(2) + "%";

const fmt_date = (iso) => {
  const d = new Date(iso);
  return d.toLocaleDateString("nl-NL", { day: "2-digit", month: "short", year: "numeric" }) +
    " " + d.toLocaleTimeString("nl-NL", { hour: "2-digit", minute: "2-digit" });
};

// ---------------------------------------------------------------- toast

function toast(msg, type = "success") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  document.getElementById("toast-container").appendChild(el);
  setTimeout(() => el.remove(), 4000);
}

// ---------------------------------------------------------------- status

async function loadStatus() {
  try {
    const data = await fetch("/api/status").then((r) => r.json());

    const dot   = document.getElementById("connection-dot");
    const label = document.getElementById("connection-label");

    if (data.online) {
      dot.className = "dot online";
      label.textContent = "Verbonden";
    } else {
      dot.className = "dot offline";
      label.textContent = "Niet verbonden";
    }

    document.getElementById("last-updated").textContent =
      "· " + new Date().toLocaleTimeString("nl-NL");

    const modeBadge = document.getElementById("mode-badge");
    if (data.demo_mode) {
      modeBadge.textContent = "DEMO";
      modeBadge.className = "badge demo";
    } else {
      modeBadge.textContent = "LIVE";
      modeBadge.className = "badge live";
    }

    setCardValue("balance",   eur(data.balance ?? 0));
    setCardValue("available", eur(data.available ?? 0));

    const pnlEl = document.getElementById("pnl");
    const pnlVal = data.pnl ?? 0;
    pnlEl.textContent = eur(pnlVal);
    pnlEl.className = "card-value" + (pnlVal >= 0 ? " positive" : " negative");

  } catch (e) {
    document.getElementById("connection-dot").className = "dot offline";
    document.getElementById("connection-label").textContent = "Offline";
  }
}

function setCardValue(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

// ---------------------------------------------------------------- next trade

async function loadNextTrade() {
  try {
    const { next_run } = await fetch("/api/next-trade").then((r) => r.json());
    const el = document.getElementById("next-dca");
    if (next_run) {
      el.textContent = fmt_date(next_run);
    } else {
      el.textContent = "Onbekend";
    }
  } catch (_) {
    document.getElementById("next-dca").textContent = "—";
  }
}

// ---------------------------------------------------------------- signals

async function loadSignals() {
  try {
    const signals = await fetch("/api/signals").then((r) => r.json());
    const grid = document.getElementById("signals-grid");
    grid.innerHTML = "";

    for (const s of signals) {
      if (s.error) {
        grid.innerHTML += `
          <div class="signal-card">
            <div class="signal-top">
              <div>
                <div class="signal-name">${s.name || s.epic}</div>
                <div class="signal-desc muted">Fout: ${s.error}</div>
              </div>
            </div>
          </div>`;
        continue;
      }

      const rsiColor = s.signal_color || "#6366f1";
      const rsiPct = Math.min(100, Math.max(0, s.rsi));
      const canvasId = `mini-${s.epic}`;
      const weight_pct = Math.round(s.weight * 100);

      grid.innerHTML += `
        <div class="signal-card">
          <div class="signal-top">
            <div>
              <div class="signal-name">${s.name}</div>
              <div class="signal-desc muted">${s.description} &nbsp;·&nbsp; ${weight_pct}% van budget</div>
            </div>
            <span class="signal-badge"
              style="background:${rsiColor}22; color:${rsiColor}; border:1px solid ${rsiColor}">
              ${s.signal}
            </span>
          </div>

          <div class="signal-stats">
            <div class="stat">
              <span class="stat-label">Prijs</span>
              <span class="stat-value">${eur(s.current_price)}</span>
            </div>
            <div class="stat">
              <span class="stat-label">RSI (14)</span>
              <span class="stat-value" style="color:${rsiColor}">${s.rsi}</span>
            </div>
            <div class="stat">
              <span class="stat-label">Trend</span>
              <span class="stat-value" style="color:${s.trend_color}; font-size:13px">${s.trend}</span>
            </div>
          </div>

          <div>
            <div style="display:flex; justify-content:space-between; font-size:11px; color:var(--muted); margin-bottom:4px">
              <span>RSI: ${s.rsi}</span>
              <span>MA20: ${eur(s.ma20)} &nbsp; MA50: ${eur(s.ma50)}</span>
            </div>
            <div class="rsi-bar-wrap">
              <div class="rsi-bar" style="width:${rsiPct}%; background:${rsiColor}"></div>
            </div>
          </div>

          <div class="signal-mini-chart">
            <canvas id="${canvasId}"></canvas>
          </div>
        </div>`;

      // Draw mini sparkline after DOM update
      setTimeout(() => drawMiniChart(canvasId, s.price_history, rsiColor), 0);
    }
  } catch (e) {
    console.error("Signalen fout:", e);
  }
}

function drawMiniChart(canvasId, data, color) {
  const canvas = document.getElementById(canvasId);
  if (!canvas || !data || !data.length) return;

  if (miniCharts[canvasId]) {
    miniCharts[canvasId].destroy();
  }

  miniCharts[canvasId] = new Chart(canvas, {
    type: "line",
    data: {
      labels: data.map((_, i) => i),
      datasets: [{
        data,
        borderColor: color,
        borderWidth: 1.5,
        pointRadius: 0,
        fill: true,
        backgroundColor: color + "18",
        tension: 0.3,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false }, tooltip: { enabled: false } },
      scales: { x: { display: false }, y: { display: false } },
      animation: false,
    },
  });
}

// ---------------------------------------------------------------- portfolio chart

async function loadPortfolioChart() {
  try {
    const data = await fetch("/api/portfolio").then((r) => r.json());

    const noDataMsg = document.getElementById("no-data-msg");
    const chartWrap = document.querySelector(".chart-wrap");

    if (!data.length) {
      noDataMsg.classList.remove("hidden");
      chartWrap.classList.add("hidden");
      return;
    }

    noDataMsg.classList.add("hidden");
    chartWrap.classList.remove("hidden");

    const labels   = data.map((d) => fmt_date(d.timestamp));
    const values   = data.map((d) => d.value);
    const invested = data.map((d) => d.invested);

    if (portfolioChart) {
      portfolioChart.data.labels = labels;
      portfolioChart.data.datasets[0].data = values;
      portfolioChart.data.datasets[1].data = invested;
      portfolioChart.update();
      return;
    }

    const ctx = document.getElementById("portfolio-chart").getContext("2d");
    portfolioChart = new Chart(ctx, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Portfolio waarde",
            data: values,
            borderColor: "#6366f1",
            backgroundColor: "#6366f118",
            borderWidth: 2,
            pointRadius: 0,
            fill: true,
            tension: 0.3,
          },
          {
            label: "Ingelegd",
            data: invested,
            borderColor: "#22c55e",
            backgroundColor: "transparent",
            borderWidth: 1.5,
            borderDash: [4, 4],
            pointRadius: 0,
            fill: false,
            tension: 0.1,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: "#1e2535",
            borderColor: "#2a3347",
            borderWidth: 1,
            titleColor: "#94a3b8",
            bodyColor: "#e2e8f0",
            callbacks: {
              label: (ctx) => ` ${ctx.dataset.label}: ${eur(ctx.raw)}`,
            },
          },
        },
        scales: {
          x: {
            ticks: { color: "#64748b", maxTicksLimit: 8, maxRotation: 0 },
            grid: { color: "#2a3347" },
          },
          y: {
            ticks: {
              color: "#64748b",
              callback: (v) => eur(v),
            },
            grid: { color: "#2a3347" },
          },
        },
      },
    });
  } catch (e) {
    console.error("Portfolio fout:", e);
  }
}

// ---------------------------------------------------------------- trades

async function loadTrades() {
  try {
    const trades = await fetch("/api/trades").then((r) => r.json());
    const tbody = document.getElementById("trades-body");

    if (!trades.length) {
      tbody.innerHTML = `<tr><td colspan="9" class="muted center" style="padding:24px">
        Nog geen trades — klik "Nu uitvoeren" om te testen.
      </td></tr>`;
      return;
    }

    tbody.innerHTML = trades.map((t) => {
      const dirTag = `<span class="tag ${t.direction.toLowerCase()}">${t.direction}</span>`;
      const statusTag = `<span class="tag ${t.status.toLowerCase()}">${t.status}</span>`;
      const pnlColor = t.pnl >= 0 ? "var(--green)" : "var(--red)";
      const pnlText = t.status === "OPEN" ? "<span class='muted'>—</span>" :
        `<span style="color:${pnlColor}">${eur(t.pnl)}</span>`;

      return `<tr>
        <td>${fmt_date(t.timestamp)}</td>
        <td><strong>${t.epic}</strong></td>
        <td>${dirTag}</td>
        <td>${t.size}</td>
        <td>${eur(t.price)}</td>
        <td>${eur(t.value_eur)}</td>
        <td><span style="color:${rsiToColor(t.rsi)}">${t.rsi ?? "—"}</span></td>
        <td class="muted" style="font-size:12px">${t.reason ?? "—"}</td>
        <td>${statusTag}</td>
      </tr>`;
    }).join("");

  } catch (e) {
    console.error("Trades fout:", e);
  }
}

function rsiToColor(rsi) {
  if (!rsi) return "var(--muted)";
  if (rsi < 35) return "var(--green)";
  if (rsi < 50) return "#86efac";
  if (rsi < 65) return "var(--yellow)";
  return "var(--red)";
}

// ---------------------------------------------------------------- manual trigger

async function triggerNow() {
  const btn = document.getElementById("run-btn");
  btn.disabled = true;
  btn.textContent = "⟳ Bezig...";

  try {
    const resp = await fetch("/api/run-now", { method: "POST" });
    const data = await resp.json();

    if (data.success) {
      const ok = data.results.filter((r) => r.success).length;
      const fail = data.results.length - ok;
      toast(`DCA uitgevoerd: ${ok} trades geplaatst${fail ? `, ${fail} mislukt` : ""}.`, "success");
      await loadAll();
    } else {
      toast("DCA mislukt: " + (data.detail || "onbekende fout"), "error");
    }
  } catch (e) {
    toast("Verbindingsfout: " + e.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = "▶ Nu uitvoeren";
  }
}

// ---------------------------------------------------------------- refresh all

async function loadAll() {
  await Promise.all([
    loadStatus(),
    loadNextTrade(),
    loadSignals(),
    loadPortfolioChart(),
    loadTrades(),
  ]);
}

// ---------------------------------------------------------------- init

document.addEventListener("DOMContentLoaded", () => {
  loadAll();
  setInterval(loadAll, REFRESH_INTERVAL_MS);
});
