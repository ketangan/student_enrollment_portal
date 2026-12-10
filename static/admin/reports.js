/* Reports: draws the applications / enrollments (/ leads) time series into #rp-ts-chart.
   Colours and line styles come from classes in reports.css, never from this script. */
(function () {
  var source = document.getElementById("rp-ts-data");
  var svg = document.getElementById("rp-ts-chart");
  if (!source || !svg) return;
  var payload = JSON.parse(source.textContent);
  var data = payload.data;
  var max = payload.max_y;
  if (!data.length) return;

  var H = 200, PL = 36, PR = 10, PT = 10, PB = 26;

  // Drawn at the chart's real width (not a stretched viewBox) so text and lines keep their shape.
  function draw() {
    var W = Math.max(Math.round(svg.getBoundingClientRect().width), 240);
    var cw = W - PL - PR, ch = H - PT - PB, n = data.length;
    function px(i) { return PL + (i / Math.max(n - 1, 1)) * cw; }
    function py(v) { return PT + ch * (1 - v / max); }
    function el(tag, attrs, cls) {
      var node = document.createElementNS("http://www.w3.org/2000/svg", tag);
      for (var k in attrs) node.setAttribute(k, attrs[k]);
      if (cls) node.setAttribute("class", cls);
      svg.appendChild(node);
      return node;
    }
    svg.replaceChildren();
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);

    // Grid lines with their y-axis values; the zero line is the baseline.
    [max, Math.round(max / 2), 0].forEach(function (v) {
      var y = py(v);
      el("line", { x1: PL, y1: y, x2: W - PR, y2: y }, v === 0 ? "rp-axis" : "rp-grid");
      el("text", { x: PL - 4, y: y + 3.5, "text-anchor": "end" }, "rp-tick").textContent = v;
    });
    // X-axis labels: first, middle and last bucket (the outer ones anchored inside the plot).
    [0, Math.floor((n - 1) / 2), n - 1].forEach(function (i, k) {
      var anchor = n === 1 || k === 1 ? "middle" : k === 0 ? "start" : "end";
      el("text", { x: px(i).toFixed(1), y: H - 4, "text-anchor": anchor }, "rp-tick").textContent = data[i].date;
    });

    function series(key, cls) {
      var points = data.map(function (row, i) { return px(i).toFixed(1) + "," + py(row[key]).toFixed(1); });
      el("polyline", { points: points.join(" ") }, "rp-line " + cls);
    }
    if (payload.leads_enabled) series("leads", "rp-line--leads");
    series("apps", "rp-line--apps");
    series("enrolled", "rp-line--enrolled");
  }

  draw();
  var frame = 0, width = svg.getBoundingClientRect().width;
  window.addEventListener("resize", function () {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(function () {
      var now = svg.getBoundingClientRect().width;
      if (Math.abs(now - width) >= 1) { width = now; draw(); }
    });
  });
})();
