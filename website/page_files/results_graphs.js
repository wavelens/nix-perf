/* SPDX-FileCopyrightText: 2026 Wavelens GmbH <info@wavelens.io> */
/* SPDX-License-Identifier: MIT */

const resultsBySwitchPosition = JSON.parse(document.getElementById("page-data").textContent);
const publishedOnlySwitch = document.getElementById("published-only");
const place = (name) => document.querySelector(`[data-place="${name}"]`);
const comparisonBlockingStatements = ["failed_measurements", "noise_measurements_unavailable", "single_machine_set"];
const allToolNames = new Set(Object.values(resultsBySwitchPosition).flatMap((results) => results.tools.map((tool) => tool.name)));

const link = new URLSearchParams(location.search);
const linkedTools = (link.get("tools") ?? "").split(",").filter((name) => allToolNames.has(name));
const unselectedNames = new Set(linkedTools.length ? [...allToolNames].filter((name) => !linkedTools.includes(name)) : []);
let chosenMetricName = link.get("metric");
let run, metricNames, metricName;

const selectedTools = () => run.tools.filter((tool) => !unselectedNames.has(tool.name));

function selectedToolsByMedian(metric) {
  const rank = ({ name }) => (metric.better === "lower" ? 1 : -1) * (metric.tools[name].median ?? NaN);
  const isMissing = (tool) => Number.isNaN(rank(tool));
  return selectedTools().sort((first, second) => isMissing(first) - isMissing(second) || rank(first) - rank(second));
}

function writeSelectionToLink() {
  const address = new URL(location);
  address.search = "";
  const tools = [...allToolNames].filter((name) => !unselectedNames.has(name));
  if (publishedOnlySwitch && !publishedOnlySwitch.checked) address.searchParams.set("published_only", "no");
  if (unselectedNames.size) address.searchParams.set("tools", tools.join());
  if (metricName !== metricNames[0]) address.searchParams.set("metric", metricName);
  history.replaceState(null, "", address.href.replaceAll("%2C", ","));
}

function element(name, attributes = {}, ...children) {
  const created = Object.assign(document.createElement(name), attributes);
  created.append(...children);
  return created;
}

function markerElement(tool) {
  const marker = element("i", { className: "marker" });
  marker.style.setProperty("--marker", `var(--tool-${tool.color})`);
  return marker;
}

function warningElements({ warning }) {
  if (!warning) return [];
  const sign = element("span", { className: "tool-warning", title: warning, role: "img", ariaLabel: warning, textContent: "⚠" });
  return [" ", sign];
}

function toolCheckbox(tool) {
  const input = element("input", { type: "checkbox", checked: !unselectedNames.has(tool.name) });
  input.addEventListener("change", () => {
    unselectedNames[input.checked ? "delete" : "add"](tool.name);
    writeSelectionToLink();
    update();
  });
  return element("label", { className: "tool" }, input, markerElement(tool), tool.name, ...warningElements(tool));
}

function drawPublishedResults() {
  const { published, newest } = resultsBySwitchPosition;
  run = publishedOnlySwitch?.checked && published ? published : newest;
  metricNames = Object.keys(run.metrics);
  metricName = metricNames.includes(chosenMetricName) ? chosenMetricName : metricNames[0];
  place("tools").replaceChildren(...run.tools.map(toolCheckbox));
  const select = place("metric");
  select.closest("label").hidden = metricNames.length < 2;
  select.replaceChildren(...metricNames.map((name) => new Option(name, name, false, name === metricName)));
  writeSelectionToLink();
  update();
}

function pairsOfSelectedTools(metric) {
  return metric.comparisons.filter((item) => item.tools.every((name) => !unselectedNames.has(name)));
}

function largestComparableGroup(tools) {
  const groups = Object.values(Object.groupBy(tools, (tool) => tool.comparableGroup));
  return groups.reduce((largest, group) => (group.length > largest.length ? group : largest), []);
}

function comparisonSentence(metric) {
  const isMeasured = ({ name }) => metric.tools[name].successful + metric.tools[name].failed > 0;
  const measured = selectedTools().filter(isMeasured);
  const comparable = largestComparableGroup(measured);
  const others = measured.filter((tool) => !comparable.includes(tool)).map((tool) => tool.name);
  const reason = "because the computers, inputs, or test versions differ";
  if (!others.length) return sentenceOfComparableTools(metric, measured.length ? measured : selectedTools());
  if (comparable.length === 1) return `Can't compare ${measured.map((tool) => tool.name).join(" and ")} ${reason}`;
  const sentences = [sentenceOfComparableTools(metric, comparable), `Can't compare ${others.join(" and ")} with them ${reason}`];
  return sentences.filter(Boolean).join(". ");
}

function sentenceOfComparableTools(metric, tools) {
  const names = tools.map((tool) => tool.name);
  const failing = tools.filter((tool) => metric.tools[tool.name].failed);
  const pairs = pairsOfSelectedTools(metric).filter((pair) => pair.tools.every((name) => names.includes(name)));
  const blocked = pairs.find((pair) => comparisonBlockingStatements.includes(pair.statement));
  const best = tools.find((tool) =>
    pairs
      .filter((pair) => pair.tools.includes(tool.name))
      .every((pair) => pair.statement === (pair.tools[0] === tool.name ? "better" : "worse")),
  );
  const mostText = metric.better === "lower" ? "needs the fewest" : "reaches the most";
  let sentence = best ? `${best.name} ${mostText} ${metric.unit} of ${tools.length} tools` : "";
  if (blocked) sentence = blocked.sentence.replace(blocked.tools.join(" and "), `these ${tools.length} tools`);
  if (!pairs.length) sentence = "The page of this test compares all tools";
  if (pairs.length === 1) sentence = pairs[0].sentence;
  if (failing.length) sentence = `${failing.map((tool) => tool.name).join(" and ")} failed measurements`;
  if (failing.length === 1) sentence = metric.tools[failing[0].name].sentence;
  if (!tools.length) sentence = "Select a tool";
  if (tools.length === 1) sentence = metric.tools[tools[0].name].sentence;
  return sentence;
}

function showRelevance(metric) {
  place("relevance").hidden = !metric.relevance;
  place("relevance").querySelector("p").textContent = metric.relevance;
}

function showNoiseCheck(metric) {
  place("noise").hidden = !metric.repeatToolNoiseCheck;
  place("noise").textContent = metric.repeatToolNoiseCheck;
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
      margin: { l: 4, r: 4, t: 8, b: 32 },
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
const rowAxis = (names) => ({
  range: [names.length - 0.45, -0.55], tickvals: names.map((_, row) => row), ticktext: names, tickfont: { color: pageColor("text"), size: 15 }, ticklabelstandoff: 10, showgrid: false,
});

function toolMarker(tool, size) {
  const color = pageColor(`tool-${tool.color}`);
  return { size, color, line: { color, width: 2 } };
}

function drawToolMeasurements(metric) {
  const tools = selectedToolsByMedian(metric).filter((tool) => metric.tools[tool.name].successful);
  place("measurements-figure").hidden = !tools.length;
  if (!tools.length) return;
  const summaries = tools.map((tool) => metric.tools[tool.name]);
  const hasSeveral = summaries.some((summary) => summary.successful > 1);
  const caption = `Median, ${metric.better} is better`;
  place("measurements-caption").textContent = caption;
  place("measurements-note").hidden = !hasSeveral;
  const machineSets = Math.max(...summaries.flatMap((summary) => summary.machineSets.map(([number]) => number)));
  const colors = tools.map((tool) => toolMarker(tool));
  const bars = {
    type: "bar", orientation: "h", width: 0.62,
    marker: { color: colors.map((item) => item.color), line: { color: colors.map((item) => item.line.color), width: 2 }, cornerradius: 4 },
    x: summaries.map((summary) => summary.median), y: tools.map((_, row) => row),
    customdata: tools.map((tool) => tool.name), hovertemplate: `<b>%{x:.4g} ${metric.unit}</b><br>median of %{customdata}<extra></extra>`,
  };
  const dots = summaries.flatMap(({ successful, measurements }, row) =>
    successful < 2 ? [] : [{
      type: "scatter", mode: "markers", cliponaxis: false, opacity: successful > 40 ? 0.6 : 0.9,
      marker: { size: successful > 40 ? 5 : 7, color: pageColor("text"), line: { color: pageColor("panel"), width: 1 } },
      x: measurements.map(([value]) => value),
      y: measurements.map(([, number], index) => row - 0.24 + (0.48 * (number - 0.5 + ((index % 5) - 2) * 0.12)) / machineSets),
      customdata: measurements.map(([, number, input]) => [number, input]),
      hovertemplate: `<b>%{x:.4g} ${metric.unit}</b><br>${tools[row].name}<br>machine set %{customdata[0]}, input %{customdata[1]}<extra></extra>`,
    }],
  );
  drawGraph(
    place("measurements"), [bars, ...dots],
    {
      annotations: summaries.map(({ text, highest }, row) => ({ x: highest, y: row, xanchor: "left", xshift: 8, text: `<b>${text.median}</b>`, showarrow: false, font: { size: 15 } })),
      margin: { l: 4, r: 64, t: 8, b: 52 },
      xaxis: { title: axisTitle(metric.unit), range: [0, Math.max(...summaries.map((summary) => summary.highest))], nticks: 7 },
      yaxis: rowAxis(tools.map((tool) => tool.name)),
    },
    64 + 58 * tools.length, `${caption}. ${tools.map((tool, row) => `${tool.name}: ${summaries[row].text.median} ${metric.unit}`).join(", ")}`,
  );
}

function formatToolRatio(ratio) {
  return `${ratio < 0.1 ? ratio.toPrecision(2) : ratio.toFixed(ratio < 100 ? 2 : 0)}×`;
}

function drawRatios(metric) {
  const shown = pairsOfSelectedTools(metric).filter((item) => item.interval);
  place("ratio-figure").hidden = !shown.length;
  if (!shown.length) return;
  const limit = Math.max(...shown.map((item) => item.requiredRatio));
  const furthest = Math.max(limit ** 3, ...shown.flatMap((item) => [item.ratio, ...item.interval]).map((value) => Math.max(value, 1 / value)));
  const range = Math.log10(furthest) * 1.12;
  const ticks = [1];
  for (const value of [1e6, 1e4, 1000, 100, 30, 10, 5, 3, 2, 1.5, 1.2, 1.1, 1.05, 1e-6, 1e-4, 0.001, 0.01, 0.03, 0.1, 0.2, 0.3, 0.5, 0.7, 0.8, 0.9, 0.95]) {
    const position = Math.log10(value);
    if (Math.abs(position) < range * 0.93 && ticks.every((tick) => Math.abs(Math.log10(tick) - position) > range * 0.3)) ticks.push(value);
  }
  const color = pageColor("text");
  const traces = shown.map(({ ratio, interval }, row) => {
    return {
      type: "scatter", mode: "lines+markers", x: [interval[0], ratio, interval[1]], y: [row, row, row], line: { color, width: 3 },
      marker: { size: [0, 12, 0], opacity: 1, color, line: { color, width: 2.5 } },
      hovertemplate: `<b>${formatToolRatio(ratio)}</b><br>95% interval ${interval.map(formatToolRatio).join(" to ")}<extra></extra>`,
    };
  });
  const rows = shown.map((item) => item.tools.join(" / "));
  const isNarrow = place("ratios").clientWidth < 500;
  drawGraph(
    place("ratios"), traces,
    {
      annotations: shown.flatMap(({ ratio, interval }, row) => {
        const label = { xref: "paper", y: row, yanchor: "bottom", yshift: 9, showarrow: false, bgcolor: pageColor("panel") };
        const intervalText = isNarrow ? "" : ` (${interval.map(formatToolRatio).join(" to ")})`;
        return [
          { ...label, x: 0, xanchor: "left", text: rows[row] },
          { ...label, x: 1, xanchor: "right", text: `<b>${formatToolRatio(ratio)}</b>${intervalText}` },
        ];
      }),
      shapes: [
        { type: "rect", xref: "x", yref: "paper", x0: 1 / limit, x1: limit, y0: 0, y1: 1, fillcolor: pageColor("band"), line: { width: 0 }, layer: "below" },
        { type: "line", xref: "x", yref: "paper", x0: 1, x1: 1, y0: 0, y1: 1, line: { color: pageColor("quiet"), width: 1.5 }, layer: "below" },
      ],
      margin: { l: 4, r: 4, t: 8, b: 48 },
      xaxis: { type: "log", range: [-range, range], tickvals: ticks, ticktext: ticks.map(formatToolRatio), title: axisTitle("shaded: too small to count") },
      yaxis: { range: [shown.length - 0.6, -0.75], showticklabels: false, showgrid: false },
    },
    64 + 64 * shown.length, `Ratios with 95% interval. ${shown.map((item, row) => `${rows[row]}: ${formatToolRatio(item.ratio)}`).join(", ")}`,
  );
}

function drawMachineSets(metric) {
  const tools = selectedTools();
  const hasSeveral = tools.some((tool) => metric.tools[tool.name].machineSets.length > 1);
  place("machine-set-figure").hidden = !hasSeveral;
  if (!hasSeveral) return;
  const caption = "Median per machine set";
  place("machine-set-caption").textContent = caption;
  const traces = tools.map((tool, position) => {
    const points = metric.tools[tool.name].machineSets;
    const shift = (position - (tools.length - 1) / 2) * 0.12;
    return {
      type: "scatter", mode: "markers", x: points.map(([number]) => number + shift), customdata: points.map(([number]) => number), y: points.map(([, value]) => value), cliponaxis: false,
      marker: toolMarker(tool, 10),
      hovertemplate: `<b>%{y:.4g} ${metric.unit}</b><br>${tool.name}<br>machine set %{customdata}<extra></extra>`,
    };
  });
  const highest = Math.max(...traces.flatMap((trace) => trace.y));
  const last = Math.max(...traces.flatMap((trace) => trace.customdata));
  drawGraph(
    place("machine-sets"), traces,
    {
      margin: { l: 4, r: 4, t: 8, b: 48 },
      xaxis: { range: [0.5, last + 0.5], tick0: 1, dtick: Math.ceil(last / 12), showgrid: false, title: axisTitle("machine set (one full repetition)") },
      yaxis: { title: axisTitle(metric.unit), range: [-highest * 0.01, highest * 1.08], nticks: 6 },
    },
    300, caption,
  );
}

function showTable(metric) {
  place("unit").textContent = `(${metric.unit})`;
  place("table").replaceChildren(
    ...selectedToolsByMedian(metric).map((tool) => {
      const { text, successful, failed } = metric.tools[tool.name];
      const numbers = [text.median, successful ? `${text.lowest} to ${text.highest}` : "-", `${failed} of ${successful + failed}`].map((value) => element("td", { className: "number", textContent: value }));
      return element("tr", {}, element("td", {}, markerElement(tool), tool.name, ...warningElements(tool)), ...numbers, element("td", { textContent: tool.version }));
    }),
  );
}

function update() {
  const metric = run.metrics[metricName];
  const sentence = comparisonSentence(metric);
  place("comparison").hidden = !sentence;
  place("comparison").textContent = sentence && `${sentence}.`;
  showNoiseCheck(metric);
  showRelevance(metric);
  const hasSelectedTools = selectedTools().length > 0;
  place("result").hidden = !hasSelectedTools;
  if (!hasSelectedTools) return;
  showTable(metric);
  drawToolMeasurements(metric);
  drawRatios(metric);
  drawMachineSets(metric);
}

place("metric").addEventListener("change", (event) => {
  metricName = chosenMetricName = event.target.value;
  writeSelectionToLink();
  update();
});
publishedOnlySwitch?.addEventListener("change", drawPublishedResults);
drawPublishedResults();
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", update);
document.fonts.load("16px Inter").finally(update);
