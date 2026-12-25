/* SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io> */
/* SPDX-License-Identifier: MIT */

const { types } = JSON.parse(document.getElementById("page-data").textContent);
const place = (name, root = document) => root.querySelector(`[data-place="${name}"]`);
const selection = { type: null, tools: null, metrics: new Map() };
const comparisonBlockingStatements = ["failed_measurements", "invalid", "noise_measurements_unavailable", "single_machine_set"];
let sections = [];

const currentType = () => types.find((type) => type.name === selection.type);
const selectedTools = (section) => section.run.tools.filter((tool) => selection.tools.has(tool.id));
const comparedTools = (section) => selectedTools(section).filter((tool) => !tool.isNoiseCheck);
const measuredTools = () => [...new Map(currentType().tests.flatMap(({ run }) => run?.tools ?? []).map((tool) => [tool.id, tool])).values()];

function readSelectionFromLink() {
  const link = new URLSearchParams(location.search);
  selection.type = link.get("type");
  selection.tools = link.has("tools") ? new Set(link.get("tools").split(",").filter(Boolean)) : null;
  for (const [name, value] of link) if (name.startsWith("metric-")) selection.metrics.set(name.slice(7), value);
}

function correctSelection() {
  if (!currentType()) selection.type = (types.find((type) => type.tests.some((test) => test.run)) ?? types[0]).name;
  const measured = measuredTools();
  if (!selection.tools || (selection.tools.size && !measured.some((tool) => selection.tools.has(tool.id)))) {
    selection.tools = new Set(measured.filter((tool) => !tool.isNoiseCheck).map((tool) => tool.id));
  }
}

function writeSelectionToLink() {
  const link = new URL(location);
  link.search = "";
  if (!document.getElementById(decodeURIComponent(link.hash.slice(1)))) link.hash = "";
  link.searchParams.set("type", selection.type);
  const measured = measuredTools();
  if (measured.length) link.searchParams.set("tools", measured.map((tool) => tool.id).filter((id) => selection.tools.has(id)).join(","));
  for (const { test, run, metricName } of sections) {
    if (run && metricName !== Object.keys(run.metrics)[0]) link.searchParams.set(`metric-${test}`, metricName);
  }
  history.replaceState(null, "", link.href.replaceAll("%2C", ","));
}

function element(name, attributes = {}, ...children) {
  const created = Object.assign(document.createElement(name), attributes);
  created.append(...children);
  return created;
}

function markerElement(tool) {
  const marker = element("i", { className: tool.isNoiseCheck ? "marker hollow" : "marker" });
  marker.style.setProperty("--marker", `var(--tool-${tool.color})`);
  return marker;
}

function showTypeButtons() {
  place("types").hidden = types.length < 2;
  place("types").replaceChildren(
    ...types.map((type) => {
      const button = element("button", { type: "button", textContent: type.name });
      button.setAttribute("aria-pressed", type.name === selection.type);
      button.addEventListener("click", () => {
        selection.type = type.name;
        update();
        place("types").querySelector("[aria-pressed=true]").focus();
      });
      return button;
    }),
  );
}

function showToolButtons() {
  const measured = measuredTools();
  const names = new Set(measured.map((tool) => tool.id));
  const missing = currentType().tools.filter((name) => !names.has(name));
  const buttons = measured.map((tool) => {
    const input = element("input", { type: "checkbox", checked: selection.tools.has(tool.id) });
    input.addEventListener("change", () => {
      selection.tools[input.checked ? "add" : "delete"](tool.id);
      update();
      place("tools").querySelector(`[data-tool="${CSS.escape(tool.id)}"] input`).focus();
    });
    const label = element("label", { className: "tool" }, input, markerElement(tool), tool.name);
    label.dataset.tool = tool.id;
    if (tool.isNoiseCheck) label.append(element("small", { textContent: "noise check" }));
    return label;
  });
  const disabled = missing.map((name) =>
    element("label", { className: "tool missing" }, element("input", { type: "checkbox", disabled: true }), name, element("small", { textContent: "no data yet" })),
  );
  place("tools").replaceChildren(...buttons, ...disabled);
}

function pairsOfSelectedTools(section) {
  const chosen = new Set(comparedTools(section).map((tool) => tool.id));
  return section.metric.comparisons.filter((item) => !item.isNoiseCheck && item.tools.every((tool) => chosen.has(tool)));
}

function showComparisonSentence(section) {
  const { metric } = section;
  const tools = comparedTools(section);
  const failing = tools.filter((tool) => metric.tools[tool.id].failed);
  const pairs = pairsOfSelectedTools(section);
  const blocked = pairs.find((pair) => comparisonBlockingStatements.includes(pair.statement));
  const best = tools.find((tool) =>
    pairs
      .filter((pair) => pair.tools.includes(tool.id))
      .every((pair) => pair.statement === (pair.tools[0] === tool.id ? "better" : "worse")),
  );
  const mostText = metric.better === "lower" ? "needs the fewest" : "reaches the most";
  let sentence = best ? `${best.name} ${mostText} ${metric.unit} of ${tools.length} tools` : `No clear best of ${tools.length} tools`;
  if (blocked) sentence = blocked.sentence.replace(blocked.tools.join(" and "), `these ${tools.length} tools`);
  if (pairs.length === 1) sentence = pairs[0].sentence;
  if (failing.length) sentence = `${failing.map((tool) => tool.name).join(" and ")} failed measurements`;
  if (failing.length === 1) sentence = metric.tools[failing[0].id].sentence;
  if (!tools.length) sentence = selection.tools.size ? "No measurements of the selected tools" : "Select a tool";
  if (tools.length === 1) sentence = metric.tools[tools[0].id].sentence;
  section.place("comparison").textContent = `${sentence}.`;
}

function pageColor(name) {
  const probe = document.body.appendChild(element("span"));
  probe.style.color = `var(--${name})`;
  const color = getComputedStyle(probe).color;
  probe.remove();
  return color;
}

function drawGraph(target, traces, layout, height, label) {
  target.setAttribute("aria-label", label);
  const axis = { fixedrange: true, zeroline: false, gridcolor: pageColor("grid"), tickfont: { color: pageColor("quiet") }, automargin: true };
  Plotly.react(
    target,
    traces,
    {
      height,
      margin: { l: 4, r: 4, t: 8, b: 44 },
      paper_bgcolor: pageColor("panel"),
      plot_bgcolor: pageColor("panel"),
      font: { family: getComputedStyle(document.body).fontFamily, size: 14, color: pageColor("text") },
      showlegend: false,
      dragmode: false,
      hovermode: "closest",
      hoverlabel: { bgcolor: pageColor("text"), bordercolor: pageColor("text"), font: { color: pageColor("panel"), size: 14 }, align: "left" },
      ...layout,
      xaxis: { ...axis, ...layout.xaxis },
      yaxis: { ...axis, ...layout.yaxis },
    },
    { displayModeBar: false, responsive: true },
  );
}

const axisTitle = (text) => ({ text, font: { color: pageColor("quiet"), size: 14 } });

function rowTexts(rows) {
  const text = (row, x, xanchor, value) => ({
    x, y: row, xref: "paper", yref: "y", xanchor, yanchor: "bottom", yshift: 24, text: value, showarrow: false, font: { size: 16, weight: 700 }, bgcolor: pageColor("panel"),
  });
  return rows.flatMap(({ name, value }, row) => [text(row, 0, "left", name), ...(value ? [text(row, 1, "right", value)] : [])]);
}

function toolMarker(tool, size) {
  const color = pageColor(`tool-${tool.color}`);
  return { size, color: tool.isNoiseCheck ? pageColor("panel") : color, line: { color, width: 1.6 } };
}

function drawMeasurements(section) {
  const { metric } = section;
  const tools = selectedTools(section).filter((tool) => metric.tools[tool.id].successful);
  section.place("measurements-figure").hidden = !tools.length;
  if (!tools.length) return;
  const machineSets = Math.max(...tools.flatMap((tool) => metric.tools[tool.id].machineSets.map(([number]) => number)));
  const highest = Math.max(...tools.map((tool) => metric.tools[tool.id].highest));
  const traces = tools.flatMap((tool, row) => {
    const summary = metric.tools[tool.id];
    const isDense = summary.successful > 40;
    return [
      {
        type: "scatter", mode: "markers", opacity: isDense ? 0.55 : 0.85, marker: toolMarker(tool, isDense ? 6 : 9), cliponaxis: false,
        x: summary.measurements.map(([value]) => value),
        y: summary.measurements.map(([, number], index) => row - 0.16 + (0.44 * (number - 0.5 + (isDense ? ((index % 5) - 2) * 0.17 : 0))) / machineSets),
        customdata: summary.measurements.map(([, number, input]) => [number, input]),
        hovertemplate: `<b>%{x:.4g} ${metric.unit}</b><br>${tool.name}<br>machine set %{customdata[0]}, input %{customdata[1]}<extra></extra>`,
      },
      {
        type: "scatter", mode: "lines", line: { color: pageColor("text"), width: 2.5 },
        x: [summary.median, summary.median], y: [row - 0.2, row + 0.32],
        hovertemplate: `<b>${summary.text.median} ${metric.unit}</b><br>median of ${tool.name}<extra></extra>`,
      },
    ];
  });
  drawGraph(
    section.place("measurements"), traces,
    {
      annotations: rowTexts(tools.map((tool) => ({ name: `${tool.name}, median ${metric.tools[tool.id].text.median}` }))),
      xaxis: { range: [-highest * 0.01, highest * 1.04], title: axisTitle(`${metric.unit}, ${metric.better} is better`) },
      yaxis: { range: [tools.length - 0.6, -0.62], showticklabels: false, showgrid: false },
    },
    60 + 104 * tools.length, `Every measurement in ${metric.unit}. ${tools.map((tool) => `${tool.name}: median ${metric.tools[tool.id].text.median}`).join(", ")}`,
  );
}

function formatToolRatio(ratio) {
  return `${ratio < 0.1 ? ratio.toPrecision(2) : ratio.toFixed(ratio < 100 ? 2 : 0)}×`;
}

function intervalText({ ratio, interval }, row, range) {
  const position = Math.log10(ratio) / range;
  const xanchor = position > 0.7 ? "right" : position < -0.7 ? "left" : "center";
  return {
    x: Math.log10(ratio), y: row, xref: "x", yref: "y", xanchor, yanchor: "top", yshift: -11, showarrow: false,
    text: interval ? interval.map(formatToolRatio).join(" to ") : "no interval", font: { size: 14, color: pageColor("quiet") }, bgcolor: pageColor("panel"),
  };
}

function drawRatios(section) {
  const { metric } = section;
  const names = Object.fromEntries(section.run.tools.map((tool) => [tool.id, tool.name]));
  const shown = [...pairsOfSelectedTools(section), ...metric.comparisons.filter((item) => item.isNoiseCheck)].filter((item) => item.ratio);
  section.place("ratio-figure").hidden = !shown.length;
  if (!shown.length) return;
  const caption = shown.some((item) => item.interval) ? "Average ratio of all machine sets, with 95% interval" : "Ratio in one machine set";
  section.place("ratio-caption").textContent = caption;
  const limit = 1 + metric.smallestRelevantDifference;
  const furthest = Math.max(limit ** 3, ...shown.flatMap((item) => [item.ratio, ...(item.interval ?? [])]).map((value) => Math.max(value, 1 / value)));
  const range = Math.log10(furthest) * 1.12;
  const ticks = [1];
  for (const value of [1e6, 1e4, 1000, 100, 30, 10, 5, 3, 2, 1.5, 1.2, 1.1, 1.05, 1e-6, 1e-4, 0.001, 0.01, 0.03, 0.1, 0.2, 0.3, 0.5, 0.7, 0.8, 0.9, 0.95]) {
    const position = Math.log10(value);
    if (Math.abs(position) < range * 0.93 && ticks.every((tick) => Math.abs(Math.log10(tick) - position) > range * 0.3)) ticks.push(value);
  }
  const traces = shown.flatMap((item, row) => {
    const color = pageColor(item.isNoiseCheck ? "quiet" : "text");
    const interval = item.interval ? `95% interval ${item.interval.map(formatToolRatio).join(" to ")}` : "no interval";
    const text = `<b>${formatToolRatio(item.ratio)}</b><br>${interval}<extra></extra>`;
    return [
      { type: "scatter", mode: "lines", x: item.interval ?? [], y: item.interval ? [row, row] : [], line: { color, width: 3 }, hovertemplate: text },
      { type: "scatter", mode: "markers", x: [item.ratio], y: [row], marker: { size: 13, color: item.isNoiseCheck ? pageColor("panel") : color, line: { color, width: 2.5 } }, hovertemplate: text },
    ];
  });
  const height = Math.max(220, 60 + 96 * shown.length);
  const halfRowHeight = (9 * (shown.length + 0.1)) / (height - 52);
  drawGraph(
    section.place("ratios"), traces,
    {
      annotations: [
        ...rowTexts(shown.map((item) => ({ name: item.tools.map((tool) => names[tool]).join(" / "), value: formatToolRatio(item.ratio) }))).map((text) => ({ ...text, yshift: 12 })),
        ...shown.map((item, row) => intervalText(item, row, range)),
      ],
      shapes: [
        ...shown.map((_, row) => ({ type: "rect", xref: "x", yref: "y", x0: 1 / limit, x1: limit, y0: row - halfRowHeight, y1: row + halfRowHeight, fillcolor: pageColor("band"), line: { width: 0 }, layer: "below" })),
        { type: "line", xref: "x", yref: "paper", x0: 1, x1: 1, y0: 0, y1: 1, line: { color: pageColor("quiet"), width: 1.5 }, layer: "below" },
      ],
      xaxis: { type: "log", range: [-range, range], tickvals: ticks, ticktext: ticks.map(formatToolRatio), title: axisTitle("shaded: too small to matter") },
      yaxis: { range: [shown.length - 0.6, -0.7], showticklabels: false, showgrid: false },
    },
    height, `${caption}. ${shown.map((item) => `${item.tools.map((tool) => names[tool]).join(" / ")}: ${formatToolRatio(item.ratio)}`).join(", ")}`,
  );
}

function drawMachineSets(section) {
  const { metric } = section;
  const tools = selectedTools(section);
  section.place("machine-set-caption").textContent = `Median ${metric.unit} per machine set`;
  const traces = tools.map((tool, position) => {
    const points = metric.tools[tool.id].machineSets;
    const shift = (position - (tools.length - 1) / 2) * 0.12;
    return {
      type: "scatter", mode: "markers", x: points.map(([number]) => number + shift), customdata: points.map(([number]) => number), y: points.map(([, value]) => value), cliponaxis: false,
      marker: toolMarker(tool, 11),
      hovertemplate: `<b>%{y:.4g} ${metric.unit}</b><br>${tool.name}<br>machine set %{customdata}<extra></extra>`,
    };
  });
  const highest = Math.max(...traces.flatMap((trace) => trace.y));
  const last = Math.max(...traces.flatMap((trace) => trace.customdata));
  const isBesideRatios = section.place("machine-set-figure").offsetTop === section.place("ratio-figure").offsetTop;
  drawGraph(
    section.place("machine-sets"), traces,
    {
      xaxis: { range: [0.5, last + 0.5], tick0: 1, dtick: Math.ceil(last / 12), showgrid: false, title: axisTitle("machine set (one full repetition)") },
      yaxis: { range: [-highest * 0.01, highest * 1.08], nticks: 6 },
    },
    isBesideRatios ? Math.max(220, section.place("ratios").offsetHeight) : 260, `Median ${metric.unit} per machine set`,
  );
}

function showTable(section) {
  const { metric } = section;
  section.place("table").replaceChildren(
    ...selectedTools(section).map((tool) => {
      const { text, successful, failed } = metric.tools[tool.id];
      const numbers = [text.median, successful ? `${text.lowest} to ${text.highest}` : "-", `${failed} of ${successful + failed}`].map((value) => element("td", { className: "number", textContent: value }));
      return element("tr", {}, element("td", {}, markerElement(tool), tool.name), ...numbers, element("td", { textContent: tool.version }));
    }),
  );
}

function showRunFacts(section) {
  const { run } = section;
  const facts = [element("span", { className: run.isPublished ? "kind" : "kind preview", textContent: run.source })];
  facts.push(element("span", { textContent: `${run.measurementCount} measurements, ${run.date}` }));
  if (!run.isFinished) facts.push(element("span", { className: "kind preview", textContent: "Stopped early" }));
  if (run.link) facts.push(element("a", { href: run.link, textContent: "Limits and raw data" }));
  section.place("facts").replaceChildren(...facts);
}

function drawGraphs(section) {
  drawMeasurements(section);
  const hasSeveralMachineSets = selectedTools(section).some((tool) => section.metric.tools[tool.id].machineSets.length > 1);
  section.place("machine-set-figure").hidden = !hasSeveralMachineSets;
  drawRatios(section);
  if (hasSeveralMachineSets) drawMachineSets(section);
}

function renderTestSection(section) {
  const isCompared = comparedTools(section).length > 0;
  section.metric = section.run.metrics[section.metricName];
  section.place("result").hidden = !isCompared;
  showRunFacts(section);
  const noise = section.metric.comparisons.find((item) => item.isNoiseCheck);
  section.place("noise").textContent = noise.sentence;
  section.place("noise").classList.toggle("failed", noise.statement !== "no_relevant_difference");
  showComparisonSentence(section);
  if (!isCompared) return;
  showTable(section);
  drawGraphs(section);
}

function appendTestSection({ test, name, description, run }) {
  const root = place("test-template").content.firstElementChild.cloneNode(true);
  root.id = `test-${test}`;
  place("tests").append(root);
  const section = { test, run, place: (name) => place(name, root) };
  section.place("name").textContent = name;
  section.place("description").textContent = description;
  const metrics = Object.keys(run?.metrics ?? {});
  const wanted = selection.metrics.get(test);
  section.metricName = metrics.includes(wanted) ? wanted : metrics[0];
  const select = section.place("metric");
  select.closest("label").hidden = metrics.length < 2;
  select.replaceChildren(...metrics.map((metric) => new Option(metric, metric, false, metric === section.metricName)));
  select.addEventListener("change", () => {
    section.metricName = select.value;
    selection.metrics.set(test, select.value);
    update();
  });
  if (!run) {
    section.place("comparison").textContent = "No measurements yet.";
    for (const name of ["noise", "facts"]) section.place(name).hidden = true;
  }
  return section;
}

function showTestsOfType() {
  const { name, tests } = currentType();
  place("tests").replaceChildren();
  place("tests").dataset.type = name;
  sections = tests.map(appendTestSection);
  if (!tests.length) place("tests").append(element("p", { textContent: `No ${name} tests yet.` }));
  place("test-links").hidden = tests.length < 2;
  place("test-links").replaceChildren(...tests.map(({ test, name }) => element("a", { href: `#test-${test}`, textContent: name })));
}

function update() {
  correctSelection();
  if (place("tests").dataset.type !== selection.type) showTestsOfType();
  writeSelectionToLink();
  showTypeButtons();
  showToolButtons();
  sections.filter((section) => section.run).forEach(renderTestSection);
}

matchMedia("(prefers-color-scheme: dark)").addEventListener("change", update);
readSelectionFromLink();
document.fonts.load("16px 'Atkinson Hyperlegible Next'").finally(() => {
  update();
  document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView();
});
