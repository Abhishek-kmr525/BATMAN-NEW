// BATMAN portal: live gold order flow, buyers against sellers. Loaded before app.js, uses its helpers at run time.
// In: the answer of /api/flow (see portal/flow.py), one row per minute for the last 4 hours.
// Out: the Order flow page. It only shows numbers and never trades.
'use strict';

const flow = { data: null };
const FLOW_WINDOWS = [[5, 'Last 5 min'], [15, 'Last 15 min'], [60, 'Last hour'], [240, 'Last 4 hours']];
const FLOW_CLEAR = 55;          // from this % on, one side counts as stronger

const ounces = (v) => Math.round(Math.abs(v)).toLocaleString('en-US') + ' oz';

// Bought and sold in the last `min` minutes; null when nothing traded
function flowSum(min) {
  const rows = flow.data.minutes, from = rows.length ? rows[rows.length - 1].at - (min - 1) * 60 : 0;
  let bought = 0, sold = 0;
  for (const r of rows) if (r.at >= from) { bought += r.bought; sold += r.sold; }
  return bought + sold > 0 ? { bought, sold, net: bought - sold, pct: bought / (bought + sold) * 100 } : null;
}

function describeFlow() {
  const D = flow.data, s = flowSum(15);
  if (D.late || !s) return D.problem === 'refused'
    ? { tone: 'bad', title: 'Binance refused the request', text: 'The free data may not be allowed from where the portal runs. It tries again every 15 minutes.' }
    : { tone: 'bad', title: 'No live order flow right now', text: `The source does not answer. The portal keeps trying.${D.ok_at ? ` Last numbers: ${ago(D.ok_at)}.` : ''}` };
  const buy = Math.round(s.pct), text = `In the last 15 minutes ${buy}% was bought and ${100 - buy}% was sold.`;
  if (buy >= FLOW_CLEAR) return { tone: 'good', title: 'Buyers are stronger', text };
  if (buy <= 100 - FLOW_CLEAR) return { tone: 'bad', title: 'Sellers are stronger', text };
  return { tone: 'wait', title: 'Buyers and sellers are about even', text };
}

// Minutes joined into bars of `size` minutes, for the last `span` minutes
function flowBars(span, size) {
  const rows = flow.data.minutes, out = [];
  if (!rows.length) return out;
  const from = rows[rows.length - 1].at - (span - 1) * 60;
  for (const r of rows) {
    if (r.at < from) continue;
    const at = Math.floor(r.at / (size * 60)) * size * 60, last = out[out.length - 1];
    if (last && last.at === at) { last.net += r.bought - r.sold; last.price = r.price; }
    else out.push({ at, net: r.bought - r.sold, price: r.price });
  }
  return out;
}

function flowChart(id, type, labels, values, dataset, tip) {
  if (charts[id]) { const c = charts[id]; c.data.labels = labels; Object.assign(c.data.datasets[0], dataset, { data: values }); c.update('none'); return; }
  charts[id] = new Chart($('#' + id), {
    type, data: { labels, datasets: [{ data: values, ...dataset }] },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: 'index', intersect: false },
      plugins: { legend: { display: false }, tooltip: { displayColors: false, backgroundColor: '#161a23', borderColor: '#232837', borderWidth: 1, callbacks: { label: (c) => tip(c.parsed.y) } } },
      // the same width for the numbers on the left keeps both charts in line
      scales: { x: { offset: true, ticks: { maxTicksLimit: 6, maxRotation: 0 }, grid: { display: false } },
                y: { afterFit(a) { a.width = 62; }, grid: { color: (c) => c.tick.value === 0 ? '#5b6276' : '#1a1e2a' }, ticks: { maxTicksLimit: 5 } } },
    },
  });
}

function drawFlow() {
  if (!flow.data) return;
  const [span, size] = $('#flowSpan').value.split('/').map(Number), bars = flowBars(span, size);
  const labels = bars.map((b) => clockTime(b.at)), net = bars.map((b) => Math.round(b.net * 10) / 10);
  $('#flowBarSize').textContent = `one bar = ${size} min`;
  flowChart('cFlowPrice', 'line', labels, bars.map((b) => b.price), { borderColor: '#f5c518', borderWidth: 2, pointRadius: 0 }, (v) => 'Price ' + money(v));
  flowChart('cFlowNet', 'bar', labels, net, { backgroundColor: net.map((v) => v >= 0 ? '#22d38a' : '#ff4d6a'), borderRadius: 2 },
    (v) => v === 0 ? 'Even' : `${ounces(v)} more ${v > 0 ? 'bought' : 'sold'}`);
}
document.getElementById('flowSpan').addEventListener('change', drawFlow);

async function renderFlow() {
  const r = await api('/api/flow');
  if (!r.ok) return;
  flow.data = r.body;
  const now = describeFlow(), D = flow.data;
  $('#flowNow').className = 'verdict ' + now.tone;
  $('#flowNow').innerHTML = `<b>${now.title}</b><span>${now.text}</span>`;
  $('#flowState').className = 'tag ' + (D.late ? 'red' : 'green');
  $('#flowState').textContent = D.late ? 'Not live' : 'Live';
  $('#flowKpis').innerHTML = FLOW_WINDOWS.map(([min, label]) => {
    const s = D.late ? null : flowSum(min), buy = s && Math.round(s.pct);
    return `<div class="kpi"><div class="l">${label}</div><div class="v">${s ? `${buy}% bought` : '—'}</div>
      ${s ? `<div class="flow-bar"><i style="width:${s.pct}%"></i></div><div class="h">${ounces(s.net)} more ${s.net >= 0 ? 'bought' : 'sold'}</div>` : ''}</div>`;
  }).join('');
  $('#flowCharts').classList.toggle('hidden', !D.minutes.length);
  drawFlow();
}
