"use strict";
const $ = (id) => document.getElementById(id);
let data,
  key = 1,
  at = null,
  h = 24,
  sensor = "",
  tab = "overview",
  generation = 0,
  follow = false;
const fmt = (v, n = 1) => (v == null ? "—" : v.toFixed(n));
const score = (v) => (v == null ? "—" : fmt(v * 100));
const units = {
  pressure_bar: "Pressure (bar)",
  oil_temp_c: "Oil temperature (°C)",
  current_a: "Motor current (A)",
  load_fraction: "Load fraction",
  inlet_bar: "Compressor pressure (bar)",
  discharge_bar: "Discharge pressure (bar)",
  current_sd: "Current SD (A)",
  pressure_min: "Minimum pressure (bar)",
};
const label = (c) => {
  const [k, ...rest] = c.split(" · ");
  return [
    Object.hasOwn(units, k)
      ? units[k]
      : k.replaceAll("_", " ").replace(/^./, (x) => x.toUpperCase()),
    ...rest,
  ].join(" · ");
};
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const path = () => "/api/assets/" + key;
async function request(url, opts = {}) {
  const r = await fetch(url, {
    ...opts,
    headers: { "X-Machina": "1", ...opts.headers },
  });
  const json = await r.json();
  if (!r.ok)
    throw Error(
      typeof json.detail === "string"
        ? json.detail
        : "Check your request and try again.",
    );
  return json;
}
function message(e) {
  $("error").hidden = false;
  $("error").textContent = e.message;
}
async function list() {
  const a = await request("/api/assets");
  $("machines").replaceChildren(...a.map((x) => new Option(x.name, x.id)));
  $("machines").value = key;
}
function switchTab(id) {
  tab = id;
  document.querySelectorAll("[data-tab]").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === id);
    $(b.dataset.tab).hidden = b.dataset.tab !== id;
  });
  if (id === "work") tickets().catch(message);
  if (id === "overview" && data) charts();
}
document
  .querySelectorAll("[data-tab]")
  .forEach((b) => (b.onclick = () => switchTab(b.dataset.tab)));
async function load(reset = false) {
  const g = ++generation;
  if (reset) {
    $("results").hidden = true;
    $("wait").hidden = false;
  }
  $("error").hidden = true;
  const p = new URLSearchParams({
    h,
    span: $("span").value,
    sensor,
    replay: reset && key === 1,
  });
  if (at != null && !follow) p.set("at", at);
  try {
    const d = await request(path() + "?" + p);
    if (g !== generation) return;
    data = d;
    at = d.at;
    h = d.horizon || 24;
    sensor = d.sensor;
    $("results").hidden = false;
    render();
  } catch (e) {
    if (g === generation) message(e);
  } finally {
    if (g === generation) $("wait").hidden = true;
  }
}
function render() {
  const d = data,
    m = d.metrics[h]?.[0],
    now = m ? d.risk[h] : d.anomaly,
    threshold = m ? m.threshold : d.anomaly_cut;
  $("when").textContent = d.when;
  $("mode").textContent =
    key === 1 ? "Historical replay" : follow ? "Latest • hourly" : "History";
  $("event").hidden = key !== 1;
  $("latest").textContent = follow && key !== 1 ? "Following" : "Latest";
  Object.assign($("scrub"), { min: d.start, max: d.end, value: d.at });
  $("prev").disabled = d.at === d.start;
  $("next").disabled = d.at === d.end;
  $("forecastLabel").textContent = m
    ? "Failure forecast"
    : "Anomaly monitoring";
  $("score").textContent = score(now);
  const high = d.ready && now >= threshold;
  $("badge").textContent = d.offline
    ? "Offline"
    : !d.ready
      ? "Data gap"
      : high
        ? "Review signal"
        : "Below threshold";
  $("badge").className = "badge" + (high || !d.ready ? " hot" : "");
  $("scoretext").innerHTML = m
    ? "<b>Next " + h + " hours</b><br>Uncalibrated score"
    : "<b>Isolation Forest</b><br>Unusual behaviour";
  $("horizons").innerHTML = Object.keys(d.risk)
    .map(
      (x) =>
        '<button class="' +
        (+x === h ? "selected" : "") +
        '" data-h="' +
        x +
        '">' +
        (+x === 168 ? "7 days" : x + " h") +
        "<b>" +
        score(d.risk[x]) +
        "</b></button>",
    )
    .join("");
  $("horizons")
    .querySelectorAll("button")
    .forEach(
      (b) =>
        (b.onclick = () => {
          h = +b.dataset.h;
          load();
        }),
    );
  $("key").textContent = "Threshold " + score(threshold);
  $("gaps").textContent =
    "Unscored hours · " + d.history.filter((v) => v === null).length;
  $("drivers").innerHTML =
    d.reasons
      .map((r) => {
        const c = r.contribution,
          col = c >= 0 ? "#ca5828" : "#087f76";
        return (
          '<div class="driver"><div class="line"><span>' +
          esc(label(r.name)) +
          '</span><b style="color:' +
          col +
          '">' +
          (c >= 0 ? "+" : "") +
          fmt(c, 2) +
          '</b></div><div class="track"><i style="background:' +
          col +
          ";width:" +
          (100 * Math.abs(c)) / (Math.abs(d.reasons[0].contribution) || 1) +
          '%"></i></div></div>'
        );
      })
      .join("") ||
    "<p>" +
      (m
        ? "Waiting for six complete operating hours."
        : "Training needs earlier recorded failures and enough follow-up time to generate a forecast.") +
      "</p>";
  $("anomaly").innerHTML =
    '<div class="line"><b>Anomaly score</b><b>' +
    score(d.anomaly) +
    "</b></div><span>Isolation Forest · threshold " +
    score(d.anomaly_cut) +
    "</span>";
  $("notice").innerHTML =
    "<b>" +
    (key === 1 ? "Real benchmark · " : "Machine history · ") +
    d.train_events +
    " training events.</b> " +
    (m
      ? (m.events
          ? "The " +
            h +
            "h model warned before " +
            m.caught +
            " of " +
            m.events +
            " eligible test events. "
          : "No eligible test events. ") +
        "Scores are experimental, not probabilities."
      : "Anomaly monitoring only. No eligible supervised horizon.") +
    ' <a id="viewresults" href="#validation">Review results →</a>';
  $("viewresults").onclick = (e) => {
    e.preventDefault();
    switchTab("validation");
  };
  $("sensor").replaceChildren(...d.sensors.map((x) => new Option(label(x), x)));
  $("sensor").value = sensor;
  $("readings").innerHTML = d.sensors
    .map(
      (s) =>
        '<button data-s="' +
        s +
        '" class="' +
        (s === sensor ? "on" : "") +
        '">' +
        esc(label(s)) +
        "<b>" +
        fmt(d.readings[s], 3) +
        "</b></button>",
    )
    .join("");
  $("readings")
    .querySelectorAll("button")
    .forEach(
      (b) =>
        (b.onclick = () => {
          sensor = b.dataset.s;
          load();
        }),
    );
  $("credit").innerHTML =
    key === 1
      ? 'MetroPT-3 · Davari et al. · <a href="https://doi.org/10.24432/C5VW3R">UCI</a> · <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a> · Hourly aggregates'
      : "Uploaded history · UTC · Check the reading time before use";
  $("raw").href = path() + "/readings.csv";
  validation();
  switchTab(tab);
}
function validation() {
  const d = data;
  $("valH").replaceChildren(
    ...Object.keys(d.metrics).map((x) => new Option(x + " hours", x)),
  );
  $("valH").value = h;
  $("valH").hidden = !d.horizon;
  $("splits").innerHTML = [
    ["Training begins", d.first.slice(0, 10)],
    ["Validation begins", d.split.slice(0, 10)],
    ["Test begins", d.test.slice(0, 10)],
    ["Scorable hours", d.usable + " / " + d.rows],
  ]
    .map((v) => "<div>" + v[0] + "<b>" + v[1] + "</b></div>")
    .join("");
  const a = d.metrics[h];
  $("alarms").innerHTML = a?.[0].alarms
    ? "<h2>Logistic regression alerts</h2><p>Select a time to replay the readings behind each alert. The outcome uses later observations.</p>" +
      a[0].alert_log
        .map(
          (v) =>
            '<button data-time="' +
            v.at +
            '">' +
            v.time +
            " · " +
            (v.hit ? "Event followed" : "False alert") +
            "</button>",
        )
        .join(" ")
    : "";
  $("alarms")
    .querySelectorAll("button")
    .forEach(
      (b) =>
        (b.onclick = () => {
          switchTab("overview");
          seek(+b.dataset.time);
        }),
    );

  $("metricTable").innerHTML = !a
    ? "No eligible supervised model."
    : "<table><thead><tr>" +
      [
        "Model",
        "Precision",
        "Recall",
        "F1",
        "AP",
        "ROC-AUC",
        "MCC",
        "Events caught",
        "False alerts",
        "Lead time",
      ]
        .map((x) => "<th>" + x + "</th>")
        .join("") +
      "</tr></thead><tbody>" +
      a
        .map(
          (m, i) =>
            "<tr><td>" +
            (i ? "Random forest" : "Logistic regression") +
            "</td>" +
            ["precision", "recall", "f1", "ap", "auc", "mcc"]
              .map((k) => "<td>" + fmt(m[k], 3) + "</td>")
              .join("") +
            "<td>" +
            m.caught +
            " / " +
            m.events +
            "</td><td>" +
            m.false +
            "</td><td>" +
            (m.lead ? m.lead + " h" : "—") +
            "</td></tr>",
        )
        .join("") +
      "</tbody></table>";
  $("details").textContent =
    (a
      ? a[0].hours +
        " evaluated test hours, " +
        a[0].positive +
        " positive labels. "
      : "") +
    d.events +
    " recorded onset(s) across the whole file. Test onsets (rounded up to the hour) — " +
    (d.alerts.join(", ") || "none") +
    ". Results cover the full test period, independent of replay time.";
}
function plot(id, ys, limit, color) {
  const el = $(id),
    w = el.clientWidth,
    height = id === "signal" ? 158 : 180;
  if (!w) return;
  const ok = ys.filter((v) => v != null),
    left = id === "signal" ? 58 : 33,
    top = 10,
    bottom = height - 26,
    right = w - 16;
  let min = limit != null ? 0 : Math.min(...ok),
    max = limit != null ? 100 : Math.max(...ok);
  if (!ok.length) {
    el.textContent = "No readings in this interval.";
    return;
  }
  if (limit == null) {
    let pad = (max - min) * 0.12 || 1;
    min -= pad;
    max += pad;
  }
  const X = (i) =>
      left + (right - left) * (ys.length === 1 ? 1 : i / (ys.length - 1)),
    Y = (v) => bottom - ((v - min) / (max - min)) * (bottom - top);
  let s =
    '<defs><linearGradient id="' +
    id +
    'fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stop-color="' +
    color +
    '" stop-opacity=".19"/><stop offset="100%" stop-color="' +
    color +
    '" stop-opacity=".01"/></linearGradient></defs>';
  for (let i = 0; i <= 4; i++) {
    const v = min + (i * (max - min)) / 4,
      y = Y(v);
    s +=
      '<path d="M' +
      left +
      " " +
      y +
      "H" +
      right +
      '" stroke="#e6ecee"/><text text-anchor="end" x="' +
      (left - 8) +
      '" y="' +
      (y + 4) +
      '">' +
      (limit == null ? Number(v.toPrecision(3)) : v) +
      "</text>";
  }
  let cnt = Math.min(w < 540 ? 3 : 5, ys.length);
  for (let j = 0; j < cnt; j++) {
    const k = Math.round((j * (ys.length - 1)) / (cnt - 1 || 1)),
      t = data.times[k];
    s +=
      '<text text-anchor="' +
      (!j ? "start" : j === cnt - 1 ? "end" : "middle") +
      '" x="' +
      X(k) +
      '" y="' +
      (height - 5) +
      '">' +
      (ys.length > 168 ? t.slice(5, 10) : t.slice(5, 16)) +
      "</text>";
  }
  if (limit != null)
    s +=
      '<path d="M' +
      left +
      " " +
      Y(limit) +
      "H" +
      right +
      '" stroke="#cf7246" stroke-width="1.5" stroke-dasharray="5 4"/>';
  for (let i = 0; i < ys.length; ) {
    if (ys[i] == null) {
      i++;
      continue;
    }
    let j = i,
      d = "M" + X(i) + " " + Y(ys[i]);
    while (j + 1 < ys.length && ys[j + 1] != null) {
      j++;
      d += "L" + X(j) + " " + Y(ys[j]);
    }
    s +=
      '<path fill="url(#' +
      id +
      'fill)" d="' +
      d +
      "L" +
      X(j) +
      " " +
      bottom +
      "H" +
      X(i) +
      'Z"/><path fill="none" stroke="' +
      color +
      '" stroke-width="2" stroke-linejoin="round" d="' +
      d +
      '"/>';
    if (i === j || j === ys.length - 1)
      s +=
        '<circle cx="' +
        X(j) +
        '" cy="' +
        Y(ys[j]) +
        '" r="4" fill="' +
        color +
        '" stroke="white"/>';
    i = j + 1;
  }
  el.innerHTML =
    '<svg viewBox="0 0 ' +
    w +
    " " +
    height +
    '" role="img" aria-label="Hourly values. Blank intervals represent gaps.">' +
    s +
    "</svg>";
  el.onpointermove = (e) => {
    const i = Math.max(
      0,
      Math.min(
        ys.length - 1,
        Math.round(
          ((e.clientX - el.getBoundingClientRect().left - left) /
            (right - left)) *
            (ys.length - 1),
        ),
      ),
    );
    const t = $("tip");
    t.textContent = data.times[i] + " · " + fmt(ys[i], limit == null ? 3 : 1);
    t.hidden = false;
    t.style.left =
      Math.max(0, Math.min(e.clientX + 12, innerWidth - t.offsetWidth - 5)) +
      "px";
    t.style.top = Math.max(0, e.clientY - 42) + "px";
  };
  el.onpointerleave = () => ($("tip").hidden = true);
}
function charts() {
  if (!data || tab !== "overview") return;
  plot(
    "plot",
    data.history.map((x) => (x == null ? null : x * 100)),
    100 * (data.metrics[h]?.[0].threshold ?? data.anomaly_cut),
    "#058779",
  );
  plot("signal", data.signal, null, "#336eae");
}
window.onresize = charts;
function seek(i) {
  follow = false;
  at = i;
  load();
}
$("prev").onclick = () => seek(data.at - 1);
$("next").onclick = () => seek(data.at + 1);
$("scrub").onchange = (e) => seek(+e.target.value);
$("event").onclick = () => {
  at = null;
  h = 48;
  follow = false;
  load(true);
};
$("latest").onclick = () => {
  at = null;
  follow = key !== 1;
  load();
};
$("sensor").onchange = (e) => {
  sensor = e.target.value;
  load();
};
$("span").onchange = () => load();
$("valH").onchange = (e) => {
  h = +e.target.value;
  load();
};
$("export").onclick = () => (location.href = path() + "/predictions.csv");
$("print").onclick = () => window.print();
function change(id) {
  key = +id;
  at = null;
  h = 24;
  sensor = "";
  follow = key !== 1;
  switchTab("overview");
  load(true);
}
$("machines").onchange = (e) => change(e.target.value);
setInterval(() => {
  if (
    follow &&
    !document.hidden &&
    !document.querySelector("dialog[open]") &&
    tab === "overview"
  )
    load();
}, 60000);
$("add").onclick = () => $("upload").showModal();
$("new").onclick = () => {
  if (!data) return;
  $("context").textContent =
    $("machines").selectedOptions[0].text + " · " + data.when;
  $("create").showModal();
};
document
  .querySelectorAll(".cancel")
  .forEach((b) => (b.onclick = () => b.closest("dialog").close()));
function submit(id, action) {
  const f = $(id);
  f.onsubmit = async (e) => {
    e.preventDefault();
    const b = f.querySelector("[type=submit]"),
      err = f.querySelector(".err");
    b.disabled = true;
    err.textContent = "Working…";
    try {
      await action(f);
      f.reset();
      f.closest("dialog").close();
      err.textContent = "";
    } catch (e) {
      err.textContent = e.message;
    } finally {
      b.disabled = false;
    }
  };
}
submit("importForm", async (f) => {
  const a = await request("/api/assets", {
    method: "POST",
    body: new FormData(f),
  });
  key = a.id;
  await list();
  change(key);
});
submit("orderForm", async () => {
  await request(path() + "/tickets", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ note: $("note").value, at: data.at }),
  });
  switchTab("work");
});
async function tickets() {
  const asset = key,
    a = await request(path() + "/tickets");
  if (asset !== key) return;
  $("count").textContent =
    a.filter((t) => t.status === "Open").length + " open";
  $("tickets").innerHTML =
    a
      .map(
        (t) =>
          '<div class="line ticket"><div><small>#' +
          t.id +
          " · " +
          esc(t.asof) +
          " · " +
          t.status +
          "</small>" +
          esc(t.note) +
          "</div>" +
          (t.status === "Open"
            ? '<button data-close="' + t.id + '">Mark complete</button>'
            : "") +
          "</div>",
      )
      .join("") ||
    "<p>No work orders for this machine. Use “＋ Work order” to request an inspection.</p>";
  $("tickets")
    .querySelectorAll("button")
    .forEach(
      (b) =>
        (b.onclick = () =>
          request("/api/tickets/" + b.dataset.close + "/close", {
            method: "POST",
          })
            .then(tickets)
            .catch(message)),
    );
}
function calculate() {
  const vals = ["repair", "service", "hourly", "hours"].map(
      (x) => $(x).valueAsNumber,
    ),
    [r, s, l, t] = vals;
  $("saving").textContent = vals.some((x) => !(x >= 0))
    ? "Enter non-negative amounts."
    : "Potential difference per avoided failure · ₹" +
      (r + l * t - s).toLocaleString("en-IN");
}
$("costs").oninput = calculate;
calculate();
list()
  .then(() => change(1))
  .catch(message);
