// BATMAN portal front-end. Plain JS, no build step.
'use strict';

const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];

// ------------------------------------------------------------ helpers
let pageVersion = null, outdated = false, btTouched = 0;   // btTouched: when the backtest form was last changed
async function api(path, opts = {}) {
  const r = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    credentials: 'same-origin', ...opts,
  });
  const v = r.headers.get('X-Page-Version');
  if (v) { outdated = pageVersion !== null && v !== pageVersion; pageVersion = pageVersion ?? v; }
  if (r.status === 401 && !path.startsWith('/api/auth/')) { showVault(); throw new Error('auth'); }
  let body = null;
  try { body = await r.json(); } catch (_) { /* empty */ }
  return { status: r.status, ok: r.ok, body };
}
const money = (v, cur = '') => (v == null || isNaN(v)) ? '—' :
  (Number(v) < 0 ? '-' : '') + cur + Math.abs(Number(v)).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const signed = (v, suffix = '') => (v == null || isNaN(v)) ? '—' : (v > 0 ? '+' : '') + Number(v).toFixed(2) + suffix;
const cls = (v) => v > 0 ? 'pos' : v < 0 ? 'neg' : '';
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
function toast(msg) { const t = $('#toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove('show'), 2600); }
// What each number means, shown small below it
const KPI_HINT = {
  'Balance': 'closed trades only', 'Equity': 'with open trades', 'Today': 'since the day started', 'Total': 'since the account started',
  'Trades today': 'made / allowed', 'Win rate': 'trades that made money', 'Profit factor': 'won ÷ lost, above 1 is good',
  'Biggest drop': 'from the highest point', 'Worst day': 'biggest loss in one day', 'Average R': 'profit per 1 risked',
};
const kpi = (label, value, c = '') => `<div class="kpi"><div class="l">${label}</div><div class="v ${c}">${value}</div>${KPI_HINT[label] ? `<div class="h">${KPI_HINT[label]}</div>` : ''}</div>`;

// ------------------------------------------------------------ vault login
const vault = { code: '', mode: 'login', first: '', busy: false };

async function showVault() {
  stopPolling();
  $('#app').classList.add('hidden');
  const v = $('#vault'); v.classList.remove('hidden', 'opening');
  const st = (await api('/api/auth/state')).body || {};
  vault.mode = st.has_passcode ? 'login' : 'setup1';
  vault.code = ''; vault.first = '';
  setVaultText();
  if (st.locked_for > 0) lockCountdown(st.locked_for);
  renderPins();
}

function setVaultText(msg = '', err = false) {
  $('#vaultTitle').textContent =
    vault.mode === 'login' ? 'Enter passcode' : vault.mode === 'setup1' ? 'Set a 4-digit passcode' : 'Confirm passcode';
  const m = $('#vaultMsg'); m.textContent = msg || '\u00a0'; m.classList.toggle('err', err);
}

function renderPins(state = '') {
  const p = $('#pins'); p.className = 'pins ' + state;
  [...p.children].forEach((s, i) => s.classList.toggle('on', i < vault.code.length));
}

function spinDial(dir = 1) {
  const d = $('#dialRing'); d._a = (d._a || 0) + dir * 36; d.style.transform = `rotate(${d._a}deg)`;
}

function failVault(msg) {
  renderPins('bad');
  const door = $('#vaultDoor'); door.classList.remove('shake'); void door.offsetWidth; door.classList.add('shake');
  setVaultText(msg, true);
  setTimeout(() => { vault.code = ''; renderPins(); vault.busy = false; }, 650);
}

function lockCountdown(sec) {
  vault.busy = true;
  const tick = () => {
    if (sec <= 0) { vault.busy = false; setVaultText(); return; }
    setVaultText(`Too many tries. Wait ${sec}s`, true); sec--; setTimeout(tick, 1000);
  };
  tick();
}

async function submitVault() {
  vault.busy = true;
  const code = vault.code;
  if (vault.mode === 'setup1') {
    vault.first = code; vault.mode = 'setup2'; vault.code = '';
    setTimeout(() => { renderPins(); setVaultText(); vault.busy = false; }, 250);
    return;
  }
  if (vault.mode === 'setup2') {
    if (code !== vault.first) { vault.mode = 'setup1'; vault.first = ''; return failVault("Didn't match, start again"); }
    const r = await api('/api/auth/setup', { method: 'POST', body: JSON.stringify({ code }) });
    return r.ok ? openVault() : failVault('Could not save');
  }
  const r = await api('/api/auth/login', { method: 'POST', body: JSON.stringify({ code }) });
  if (r.ok) return openVault();
  if (r.body && r.body.locked_for) { vault.code = ''; renderPins('bad'); setTimeout(() => renderPins(), 600); return lockCountdown(r.body.locked_for); }
  failVault(r.body && r.body.tries_left != null ? `Wrong code · ${r.body.tries_left} tries left` : 'Wrong code');
}

function openVault() {
  renderPins('ok'); setVaultText('Unlocked');
  const d = $('#dialRing'); d._a = (d._a || 0) + 360; d.style.transform = `rotate(${d._a}deg)`;
  setTimeout(() => $('#vault').classList.add('opening'), 450);
  setTimeout(() => { $('#vault').classList.add('hidden'); vault.busy = false; startApp(); }, 1300);
}

function pressKey(k) {
  if (vault.busy || $('#vault').classList.contains('hidden')) return;
  const btn = document.querySelector(`.keypad [data-k="${k}"]`);
  if (btn) { btn.classList.add('press'); setTimeout(() => btn.classList.remove('press'), 120); }
  if (k === 'clear') { vault.code = ''; spinDial(-3); }
  else if (k === 'back') { vault.code = vault.code.slice(0, -1); spinDial(-1); }
  else if (/^\d$/.test(k) && vault.code.length < 4) { vault.code += k; spinDial(1); }
  setVaultText(); renderPins();
  if (vault.code.length === 4) setTimeout(submitVault, 160);
}
$('#keypad').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) pressKey(b.dataset.k); });
document.addEventListener('keydown', (e) => {
  if ($('#vault').classList.contains('hidden')) return;
  if (/^\d$/.test(e.key)) pressKey(e.key);
  else if (e.key === 'Backspace') pressKey('back');
  else if (e.key === 'Escape') pressKey('clear');
});
$('#lockBtn').addEventListener('click', async () => { await api('/api/auth/logout', { method: 'POST' }); showVault(); });

// ------------------------------------------------------------ routing
let view = 'dashboard';
function go(v) {
  view = ['dashboard', 'live', 'accounts', 'strategies', 'backtest', 'flow', 'news', 'ai'].includes(v) ? v : 'dashboard';
  $$('.view').forEach((el) => el.classList.toggle('hidden', el.id !== 'view-' + view));
  $$('nav a').forEach((a) => a.classList.toggle('active', a.dataset.view === view));
  refresh();
}
// a link to one backtest result: the link itself opens the page
document.addEventListener('click', (e) => { const a = e.target.closest('a[data-run]'); if (a) selectedRun = a.dataset.run; });
window.addEventListener('hashchange', () => go(location.hash.slice(1)));

// ------------------------------------------------------------ charts
Chart.defaults.color = '#8a91a6';
Chart.defaults.font.family = "'Space Grotesk', system-ui";
const charts = {};
// date under a chart, or date and time when the whole chart covers only a few days
function axisLabel(t, labels) {
  if (!t) return '';
  const days = (Date.parse(labels[labels.length - 1].slice(0, 10)) - Date.parse(labels[0].slice(0, 10))) / 864e5;
  const day = new Date(t.slice(0, 10) + 'T12:00').toLocaleDateString([], { day: 'numeric', month: 'short' });
  return days < 5 ? [t.slice(11, 16), day] : day;
}
function lineChart(id, rows, color, emptyId) {
  const has = rows && rows.length > 1;
  if (emptyId) $('#' + emptyId).classList.toggle('hidden', has);
  const ctx = $('#' + id);
  const labels = has ? rows.map((r) => (r.time || '').replace('T', ' ').slice(0, 16)) : [];
  const eq = has ? rows.map((r) => +r.equity) : [];
  const bal = has ? rows.map((r) => +r.balance) : [];
  if (charts[id]) {
    const c = charts[id]; c.data.labels = labels; c.data.datasets[0].data = eq; c.data.datasets[1].data = bal; c.update('none'); return;
  }
  const g = ctx.getContext('2d').createLinearGradient(0, 0, 0, 240);
  g.addColorStop(0, color + '55'); g.addColorStop(1, color + '00');
  charts[id] = new Chart(ctx, {
    type: 'line',
    data: { labels, datasets: [
      { label: 'Equity', data: eq, borderColor: color, backgroundColor: g, fill: true, borderWidth: 2, pointRadius: 0, tension: .25 },
      { label: 'Balance', data: bal, borderColor: '#5b6276', borderDash: [4, 4], borderWidth: 1.2, pointRadius: 0, fill: false },
    ] },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: 'index', intersect: false },
      plugins: { legend: { display: false }, tooltip: { backgroundColor: '#161a23', borderColor: '#232837', borderWidth: 1 } },
      scales: { x: { ticks: { maxTicksLimit: 5, maxRotation: 0, callback(v) { return axisLabel(this.getLabelForValue(v), this.chart.data.labels); } }, grid: { display: false } },
                y: { grid: { color: '#1a1e2a' }, ticks: { maxTicksLimit: 6 } } },
    },
  });
}

// ------------------------------------------------------------ tables
function tradesTable(el, trades, limit = 200) {
  const rows = (trades || []).slice(0, limit);
  if (!rows.length) { el.innerHTML = '<tr><td class="none">No trades yet</td></tr>'; return; }
  el.className = 'trades';
  el.innerHTML = '<tr><th>Trade</th><th>Result</th><th>Why it closed</th><th>Opened</th><th>Closed</th><th>Lot</th><th>Price in</th><th>Price out</th><th title="Profit compared with the money risked">R</th></tr>' +
    rows.map((t) => `<tr><td class="${t.side === 'long' ? 'side-l' : 'side-s'}">${t.side === 'long' ? '▲ BUY' : '▼ SELL'}</td>
      <td class="${cls(+t.pnl)}">${signed(+t.pnl)}</td><td class="why">${esc(exitText(t.exit_reason))}</td>
      <td>${esc((t.entry_time || '').replace('T', ' ').slice(0, 16))}</td><td>${esc((t.exit_time || '').replace('T', ' ').slice(0, 16))}</td>
      <td>${esc(t.volume)}</td><td>${esc(t.entry_price)}</td><td>${esc(t.exit_price)}</td><td class="${cls(+t.r_multiple)}">${signed(+t.r_multiple)}</td></tr>`).join('');
}

// ------------------------------------------------------------ live helpers
function riskNumbers(st) {
  const a = st.account, L = st.limits, ib = a.initial_balance || a.balance;
  const dayLossPct = Math.max(0, (a.day_start_balance - a.equity) / ib * 100);
  const ddPct = Math.max(0, (ib - a.equity) / ib * 100);
  return { dayLossPct, ddPct, L, dayPnl: a.equity - a.day_start_balance, totalPnl: a.equity - ib };
}
function meter(label, used, eaLimit, firmLimit) {
  const max = firmLimit || 1;
  const w = Math.min(100, used / max * 100);
  return `<div class="meter"><div class="row"><span>${label}</span><span><b>${used.toFixed(2)}%</b> · algo stops at ${eaLimit}% · account lost at ${firmLimit}%</span></div>
    <div class="bar"><div class="fill" style="width:${w}%"></div><div class="mark ea" style="left:${eaLimit / max * 100}%"></div><div class="mark" style="left:calc(100% - 2px)"></div></div></div>`;
}
// ------------------------------------------------------------ views
async function renderDashboard(live, tester) {
  const [ov, eq, tr, bt] = await Promise.all([api('/api/overview'), api('/api/live/equity'), api('/api/live/trades'), api('/api/backtests')]);
  const o = ov.body, b = o.latest_backtest;
  renderNow(live, tester, b);
  renderHappened(live, tester, tr.body.trades, bt.body);

  if (live.found && live.status) {
    const st = live.status, a = st.account, rn = riskNumbers(st), cur = a.currency === 'USD' ? '$' : '';
    $('#dLiveKpis').innerHTML =
      kpi('Balance', money(a.balance, cur)) + kpi('Equity', money(a.equity, cur)) +
      kpi('Today', signedMoney(rn.dayPnl, cur), cls(rn.dayPnl)) + kpi('Total', signedMoney(rn.totalPnl, cur), cls(rn.totalPnl)) +
      kpi('Trades today', `${st.trades_today} / ${rn.L.max_trades_day}`) + kpi('Win rate', o.live_stats.trades ? o.live_stats.win_rate + '%' : '—');
    $('#dLiveMeters').innerHTML = meter('Loss today', rn.dayLossPct, rn.L.ea_daily_stop_pct, rn.L.firm_daily_pct) +
      meter('Loss in total', rn.ddPct, rn.L.ea_max_stop_pct, rn.L.firm_max_pct);
  } else {
    $('#dLiveKpis').innerHTML = kpi('Balance', '—') + kpi('Equity', '—') + kpi('Today', '—');
    $('#dLiveMeters').innerHTML = `<div class="bt-meta">The numbers appear when MT5 is connected.${live.data_dir ? '<br>Looking in: ' + esc(live.data_dir) : ''}</div>`;
  }
  lineChart('cBtEq', b ? (await api('/api/backtests/' + encodeURIComponent(b._id))).body.equity : [], '#a78bfa', 'eBtEq');
  lineChart('cLiveEq', eq.body, '#22d38a', 'eLiveEq');
  tradesTable($('#dTrades'), tr.body.trades, 10);
}

// The Live page has one tab per market. gold is what the rest of the portal shows.
const MARKET_NAME = { gold: 'Gold', btc: 'BTC' };
let market = localStorage.getItem('market') === 'btc' ? 'btc' : 'gold';
$('#marketTabs').addEventListener('click', (e) => {
  const b = e.target.closest('button'); if (!b || b.dataset.market === market) return;
  market = b.dataset.market; localStorage.setItem('market', market);
  markTabs(); refresh();
});
// tones: the state of each market, shown as a dot on its tab
function markTabs(tones = {}) {
  $$('#marketTabs button').forEach((b) => {
    b.setAttribute('aria-pressed', b.dataset.market === market);
    if (tones[b.dataset.market]) b.className = tones[b.dataset.market];
  });
}
markTabs();

async function renderLive(gold, tester) {
  const shown = market;
  const [btc, tr] = await Promise.all([api('/api/live?market=btc'), api('/api/live/trades?market=' + shown)]);
  if (shown !== market) return;            // the other tab was picked meanwhile: its own answer follows
  const live = shown === 'btc' ? btc.body : gold;
  markTabs({ gold: describeLive(gold, tester).tone, btc: describeLive(btc.body, tester, 'btc').tone });
  const now = describeLive(live, tester, shown);
  $('#stateOrb').className = 'state-orb ' + now.tone;
  $('#stateTxt').textContent = now.short;
  $('#liveNow').innerHTML = `<b>${now.title}</b><span>${now.text}</span>`;

  if (live.found && live.status) {
    const st = live.status, a = st.account, rn = riskNumbers(st), cur = a.currency === 'USD' ? '$' : '';
    $('#liveLine').innerHTML = `<b>${esc(st.symbol)}</b> · ${esc(st.timeframe.replace('PERIOD_', ''))} · account ${esc(a.login)} @ ${esc(a.server)}` +
      (st.block_reason ? ` · <span style="color:var(--amber)">last block: ${esc(st.block_reason)}</span>` : '');
    const ch = [
      [live.online, live.online ? 'MT5 is connected' : `No update for ${Math.round(live.age_sec)}s`],
      [st.algo_trading_on, st.algo_trading_on ? 'Algo Trading ON' : 'Algo Trading OFF in MT5'],
      [!st.block_reason, 'Last signal: ' + st.last_signal, true],
      [true, 'Session ' + st.limits.session + ' (server)'],
      [true, 'Lot: ' + st.limits.lot_mode],
      [st.trades_today < st.limits.max_trades_day, `Trades today ${st.trades_today}/${st.limits.max_trades_day}`, true],
    ];
    $('#checks').innerHTML = ch.map(([ok, t, soft]) => `<li class="${ok ? 'ok' : soft ? 'warn' : 'bad'}">${esc(t)}</li>`).join('');
    $('#liveKpis').innerHTML = kpi('Balance', money(a.balance, cur)) + kpi('Equity', money(a.equity, cur)) +
      kpi('Today', signedMoney(rn.dayPnl, cur), cls(rn.dayPnl)) + kpi('Loss today', rn.dayLossPct.toFixed(2) + '%', rn.dayLossPct > 0 ? 'neg' : '') +
      kpi('Loss in total', rn.ddPct.toFixed(2) + '%', rn.ddPct > 0 ? 'neg' : '') + kpi('Open trades', st.positions.length);
    const P = st.positions;
    $('#posTable').innerHTML = P.length ? '<tr><th>Ticket</th><th>Side</th><th>Lot</th><th>Open</th><th>SL</th><th>TP</th><th>P&amp;L</th></tr>' +
      P.map((p) => `<tr><td>${p.ticket}</td><td class="${p.side === 'long' ? 'side-l' : 'side-s'}">${p.side === 'long' ? '▲ BUY' : '▼ SELL'}</td><td>${p.volume}</td><td>${p.open_price}</td><td>${p.sl}</td><td>${p.tp}</td><td class="${cls(p.profit)}">${signed(p.profit)}</td></tr>`).join('')
      : '<tr><td class="none">No open trades</td></tr>';
    const con = $('#console'); const atBottom = con.scrollTop + con.clientHeight >= con.scrollHeight - 10;
    con.textContent = (st.log || []).join('\n') || 'No log yet';
    if (atBottom) con.scrollTop = con.scrollHeight;
  } else {
    $('#liveLine').innerHTML = '';
    $('#checks').innerHTML = `<li class="bad">No data from MT5</li>` + (live.data_dir
      ? `<li title="${esc(live.data_dir)}">Looking in …/${esc(live.data_dir.split(/[\\/]/).slice(-3).join('/'))}</li>` : '<li class="bad">MT5 data folder not found</li>');
    $('#liveKpis').innerHTML = ''; $('#posTable').innerHTML = '<tr><td class="none">—</td></tr>'; $('#console').textContent = '';
  }
  const S = tr.body.stats;
  $('#liveStatsLine').textContent = S.trades ? `${S.trades} trades · net ${signed(S.net_profit)} · win ${S.win_rate}% · profit factor ${S.profit_factor}` : '';
  tradesTable($('#liveTrades'), tr.body.trades);
}

let selectedRun = null, runsCache = [], knownRuns = null;
// a run started from a saved strategy carries its name and version; others only the EA's own name
const stratName = (x) => x.saved_strategy ? `${x.saved_strategy.name} v${x.saved_strategy.version}` : x.strategy?.name;
// entry and exit rules in a few words, from a saved strategy's or a run's settings
const rulesText = (p) => p.entry === 2
  ? `EMA ${p.fast_ema}/${p.slow_ema} trend · up to ${p.max_entries} small entries · basket stop ${p.basket_stop_pct}%, target ${p.basket_target_pct}% of the active ${p.active_pct}%`
  : p.entry === 1
  ? `Bollinger middle ${p.bb_period} · swing ${p.pivot_bars} bars · target ${p.custom_rr ? `${p.rizzy_rr}R` : 'swing size'}${p.early_exit ? `, exit at ${p.early_exit_pct}% of it` : ''}`
  : `EMA ${p.fast_ema}/${p.slow_ema} · SL ${p.sl_atr_mult}×ATR · RR ${p.rr}`;
const runTf = (x) => x.timeframe || String(x.strategy?.params?.timeframe || '').replace('PERIOD_', '');
async function renderBacktest() {
  renderJobs();
  const r = await api('/api/backtests'); runsCache = r.body || [];
  // a run that just finished (portal or MT5 Strategy Tester) gets selected automatically
  const ids = new Set(runsCache.map((x) => x._id));
  if (knownRuns) {
    const fresh = runsCache.find((x) => !knownRuns.has(x._id));
    if (fresh) { selectedRun = fresh._id; toast('New backtest result: ' + runTf(fresh)); }
  }
  knownRuns = ids;
  $('#runCount').textContent = runsCache.length ? runsCache.length + ' runs' : '';
  if (!runsCache.length) { $('#runList').innerHTML = '<div class="sub">No runs yet</div>'; return; }
  if (!selectedRun || !runsCache.find((x) => x._id === selectedRun)) selectedRun = runsCache[0]._id;
  $('#runList').innerHTML = runsCache.map((x) => {
    const m = x.metrics || {}, pc = x.prop_check || {};
    return `<div class="run ${x._id === selectedRun ? 'active' : ''}" data-id="${esc(x._id)}">
      <div class="t"><span><span class="tfb">${esc(runTf(x))}</span>${esc(stratName(x))}</span><span class="${cls(m.net_profit)}">${signed(m.net_profit_pct, '%')}</span></div>
      <div class="m">${esc((x.symbols || []).join(','))} · ${esc(x.period?.from)} → ${esc(x.period?.to)}<br>${plural(m.trades ?? 0, 'trade')} · ${pc.passed ? '✓ limits kept' : '✕ limits broken'}</div></div>`;
  }).join('');
  await renderRun(selectedRun);
}
$('#runList').addEventListener('click', (e) => { const el = e.target.closest('.run'); if (!el) return; selectedRun = el.dataset.id; renderBacktest(); });
$('#howBtn').addEventListener('click', () => $('#howPanel').classList.toggle('hidden'));

let lastRunRendered = null;
async function renderRun(id) {
  if (lastRunRendered === id) return;      // runs don't change; avoid re-render on polling
  const d = (await api('/api/backtests/' + encodeURIComponent(id))).body;
  lastRunRendered = id;
  const run = d.run, m = run.metrics || {}, pc = run.prop_check || {}, pr = run.prop_rules || {}, sp = run.strategy?.params || {};
  const rule = (ok, t) => `<span class="tag ${ok ? 'green' : 'red'}">${ok ? '✓' : '✕'} ${esc(t)}</span>`;
  const breaches = pc.breaches || [], v = verdict(run);
  $('#btDetail').innerHTML = `
    <div class="panel"><div class="panel-h"><h2><span class="dot bt"></span>${esc(stratName(run))} on ${esc(runTf(run))}</h2><span class="sub">${esc(run.period?.from)} → ${esc(run.period?.to)}</span></div>
      <div class="verdict ${v.tone}"><b>${v.title}</b><span>${v.text}</span></div>
      <div class="kpis wide">
        ${kpi('Profit', signedMoney(m.net_profit), cls(m.net_profit))}${kpi('Return', signed(m.net_profit_pct, '%'), cls(m.net_profit_pct))}
        ${kpi('Trades', m.trades ?? 0)}${kpi('Win rate', (m.win_rate ?? 0) + '%')}${kpi('Profit factor', m.profit_factor ?? '—')}${kpi('Average R', signed(m.avg_r))}
        ${kpi('Biggest drop', (m.max_drawdown_pct ?? 0) + '%', 'neg')}${kpi('Worst day', (m.worst_day_pct ?? 0) + '%', 'neg')}${kpi('Trades a day', m.avg_trades_per_day ?? '—')}
        ${kpi('Average win', signedMoney(d.stats.avg_win), 'pos')}${kpi('Average loss', signedMoney(-d.stats.avg_loss), 'neg')}${kpi('Started with', money(run.initial_balance, '$'))}
      </div>
      <div class="rules" style="margin-top:14px">
        ${rule(!breaches.some((b) => b.rule === 'max_daily_loss'), `Loss in a day under ${pr.max_daily_loss_pct}%`)}
        ${rule(!breaches.some((b) => b.rule === 'max_total_loss'), `Total loss under ${pr.max_drawdown_pct}%`)}
        ${rule(!!pc.profit_target_reached, `Profit target ${pr.profit_target_pct ?? ''}%`)}
        <span class="tag">${esc(sp.timeframe || '')} · ${esc(rulesText(sp))}</span>
        <span class="sub">${esc(run.run_id || run._id)}</span>
      </div>
      ${breaches.length ? `<div class="bt-meta">Limits broken: ${breaches.map((b) => `${esc({ max_daily_loss: 'daily loss', max_total_loss: 'total loss' }[b.rule] || b.rule)} on ${esc(b.date)} (${b.value}%)`).join(' · ')}</div>` : ''}
    </div>
    <div class="panel"><div class="panel-h"><h3>Equity curve</h3></div><div class="chart" style="height:300px"><canvas id="cRunEq"></canvas></div></div>
    <div class="panel"><div class="panel-h"><h3>Trades</h3></div><div class="table-wrap tall"><table id="runTrades"></table></div></div>`;
  delete charts.cRunEq;
  lineChart('cRunEq', d.equity, '#a78bfa');
  tradesTable($('#runTrades'), d.trades, 1000);
}

// ------------------------------------------------------------ new backtest (portal -> MT5 Strategy Tester)
let testerCfg = null;
async function initBtForm() {
  if (testerCfg) return;
  const c = (await api('/api/tester/config')).body; if (!c) return;
  testerCfg = c; const d = c.defaults;
  if (c.mt5_always_on) $('#fClose').closest('label').classList.add('hidden');   // the server does it for every run
  $('#fSymbol').value = d.symbol; $('#fFrom').value = d.from; $('#fTo').value = d.to; $('#fTo').max = d.to;
  $('#fModel').value = d.model; $('#fDeposit').value = d.deposit;
  $('#fLev').innerHTML = c.leverages.map((l) => `<option ${l === d.leverage ? 'selected' : ''}>${l}</option>`).join('');
  $('#fTfs').innerHTML = tfChips(c.timeframes, d.timeframes);
}
const fmtSec = (s) => s == null ? '' : s < 60 ? s + 's' : Math.floor(s / 60) + 'm ' + (s % 60) + 's';
const MODEL_TXT = { real_ticks: 'real ticks', every_tick: 'every tick', ohlc_m1: '1-min OHLC', open_prices: 'open prices' };
const STEP_ICON = { waiting: '', running: '', done: '✓', failed: '✕' };
const REOPEN_TXT = { waiting: '○ MT5 and the live EA open again when the queue is empty', running: '● Opening MT5 and the live EA again…',
  done: '✓ MT5 is open again', failed: '✕ MT5 did not open again. Open it yourself.' };
let mt5Open = false;

// The pipeline of a job: every step with its state and time, and for the test itself how far it is
function jobProgress(j) {
  const p = j.progress, testing = p && j.step === 'test' && j.status === 'running';
  return `<div class="pipe">${j.steps.map((s) => `<div class="step ${s.state}"><i>${STEP_ICON[s.state]}</i><span>${esc(s.label)}</span><small>${
    s.seconds != null ? fmtSec(s.seconds) : s.state === 'waiting' ? 'waiting' : ''}</small></div>`).join('')}</div>` +
    (testing ? `<div class="bar"><b style="width:${p.percent}%"></b></div>
      <div class="jinfo"><b>${Math.floor(p.percent)}%</b> · at ${esc(p.sim_date)} · ${p.trades} trades closed · balance ${money(p.balance, '$')}${j.left != null ? ` · about ${fmtSec(j.left)} left` : ''}</div>`
      : j.status === 'running' ? '<div class="bar"><i></i></div>' : '');
}

let jobsTimer = null;
async function renderJobs() {
  clearTimeout(jobsTimer);
  await initBtForm();
  await fillStrategySelect();
  const r = (await api('/api/tester/jobs')).body; if (!r) return;
  mt5Open = r.mt5_running;
  $('#mt5State').innerHTML = !testerCfg?.mt5_found ? '<span class="neg">MT5 not found</span>' : testerCfg.mt5_always_on ? 'MT5 closes for the test and opens again after it' : r.mt5_running ? 'MT5 is open' : 'MT5 closed · ready';
  const queue = r.jobs.filter((j) => j.status === 'queued').map((j) => j.id);
  const reopen = r.reopen ? `<div class="reopen ${r.reopen}">${REOPEN_TXT[r.reopen]}</div>` : '';
  const active = r.jobs.filter((j) => ['running', 'queued'].includes(j.status)).length;
  // steps can take only a few seconds, so look more often than the rest of the page while something runs
  if ((active || r.reopen === 'running') && view === 'backtest' && pollH) jobsTimer = setTimeout(renderJobs, 1000);
  $('#pipePanel').classList.toggle('hidden', !r.jobs.length);
  $('#pipePanel').classList.toggle('first', active > 0 || r.reopen === 'running');   // what runs now goes above the form
  $('#pipeSub').textContent = active ? `${active} to go` : 'nothing running';
  const rows = r.jobs.map((j, i) => {
    const open = i < active || j.status === 'failed' || (i === active && j.status === 'done');   // older results stay one line
    const tag = { queued: '', running: 'amber', done: 'green', failed: 'red', cancelled: '' }[j.status];
    const right = j.status === 'done' && j.run_id ? `<a data-open="${esc(j.run_id)}">view result →</a>`
      : '';
    const x = { running: 'Stop this test', queued: 'Take out of the queue' }[j.status] || 'Remove from this list';
    return `<div class="job"><span class="tf">${esc(j.timeframe)}</span>
      <span>${j.strategy ? esc(`${j.strategy.name} v${j.strategy.version}`) + ' · ' : ''}${esc(j.symbol)} · ${esc(j.from)} → ${esc(j.to)} · ${esc(MODEL_TXT[j.model] || j.model)} · $${Number(j.deposit).toLocaleString('en-US')}${j.note ? ' · <span class="sub">' + esc(j.note) + '</span>' : ''}</span>
      <span class="sub">${fmtSec(j.elapsed)}</span><span><span class="tag ${tag}">${j.status === 'queued' ? `in queue #${queue.indexOf(j.id) + 1}` : esc(j.status)}</span> ${right}
        <button type="button" class="x" data-close="${esc(j.id)}" data-running="${j.status === 'running' ? 1 : ''}" title="${x}" aria-label="${x}" ${j.stop && j.status === 'running' ? 'disabled' : ''}>×</button></span>
      ${open ? jobProgress(j) : ''}${j.error ? `<div class="err">${esc(j.error)}</div>` : ''}</div>`;
  });
  $('#jobList').innerHTML = [...rows.slice(0, active), ...(rows.length ? [reopen] : []), ...rows.slice(active)].join('');
}
$('#jobList').addEventListener('click', async (e) => {
  const o = e.target.closest('[data-open]'), c = e.target.closest('[data-close]');
  if (o) { selectedRun = o.dataset.open; renderBacktest(); }
  if (c) {
    if (c.dataset.running && !confirm('Stop this test? It gives no result. The next test in the queue starts, or MT5 and the live EA open again.')) return;
    const r = await api(`/api/tester/jobs/${encodeURIComponent(c.dataset.close)}/close`, { method: 'POST', body: '{}' });
    if (!r.ok) toast(r.body?.error || 'Failed');
    renderJobs();
  }
});
// a wrong value inside the folded part would block Run without a word
$('#btForm').addEventListener('invalid', () => { $('#moreSet').open = true; }, true);
$('#btForm').addEventListener('input', () => { btTouched = Date.now(); });
$('#btForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const tfs = $$('#fTfs input:checked').map((i) => i.value);
  if (!tfs.length) return toast('Pick at least one timeframe');
  // MT5 runs one copy at a time, so an open MT5 has to be closed for the test: ask instead of failing
  // (on the server it always closes by itself: ask only when the EA has open positions)
  if (mt5Open && !$('#fClose').checked) {
    const lives = await Promise.all(['gold', 'btc'].map((m) => api('/api/live?market=' + m)));
    const open = lives.reduce((n, { body }) => n + (body?.online ? body.status.positions.length : 0), 0);
    if ((open || !testerCfg?.mt5_always_on) && !confirm('MT5 is open. It will be closed for the backtest and opened again after it.\n\nThe live EA is interrupted during that time.' +
      (open ? `\n\n${open} position${open > 1 ? 's are' : ' is'} open now. The EA will not look after ${open > 1 ? 'them' : 'it'} in that time; only the stop-loss and take-profit at the broker stay.` : '') + '\n\nStart?')) return;
    if (!testerCfg?.mt5_always_on) $('#fClose').checked = true;
  }
  const body = { strategy_id: $('#fStrategy').value, symbol: $('#fSymbol').value.trim(), timeframes: tfs, from: $('#fFrom').value, to: $('#fTo').value,
    model: $('#fModel').value, deposit: Number($('#fDeposit').value), leverage: $('#fLev').value, close_mt5: $('#fClose').checked };
  $('#runBtn').disabled = true;
  try {
    const r = await api('/api/tester/run', { method: 'POST', body: JSON.stringify(body) });
    toast(r.ok ? `Queued ${tfs.length} run${tfs.length > 1 ? 's' : ''}: ${tfs.join(', ')}` : (r.body && r.body.error) || 'Failed');
    if (r.ok) btTouched = 0;
    await renderJobs();
    if (r.ok) $('#pipePanel').scrollIntoView({ behavior: 'smooth', block: 'start' });
  } finally { $('#runBtn').disabled = false; }
});

// ------------------------------------------------------------ strategies
const strat = { list: [], fields: [], timeframes: [], editing: null, html: '' };

async function loadStrategies() {
  const r = await api('/api/strategies');
  if (r.ok) { strat.list = r.body.strategies; strat.fields = r.body.fields; strat.timeframes = r.body.timeframes; }
  return r.ok;
}

async function renderStrategies() {
  if (!await loadStrategies()) { $('#stList').innerHTML = '<div class="panel neg">Could not read the saved strategies. Check portal/store/strategies.json.</div>'; strat.html = ''; return; }
  const html = strat.list.map((s) => {
    const p = s.params, r = s.last_run, m = r?.metrics || {};
    const lot = p.entry === 2 ? `max ${p.max_lot} lot in total` : p.use_fixed_lot ? `${p.fixed_lot} lot` : `${p.risk_pct}% risk`;
    return `<div class="panel st-card">
      <div class="panel-h"><h2>${esc(s.name)}</h2><span class="tag">v${s.version}</span></div>
      ${s.description ? `<p class="st-desc">${esc(s.description)}</p>` : ''}
      <div class="rules"><span class="tag">${esc(s.symbol)}</span>${s.timeframes.map((t) => `<span class="tag">${esc(t)}</span>`).join('')}</div>
      <div class="bt-meta"><b>${esc(rulesText(p))}</b> · <b>${lot}</b><br>
        max <b>${p.max_trades_day}</b> ${p.entry === 2 ? 'baskets' : 'trades'} a day · <b>${p.start_hour}:00–${p.end_hour}:00</b> · daily stop <b>${p.daily_stop_pct}%</b></div>
      <div class="st-result">${r ? `Last backtest (${esc(runTf(r))}, v${r.saved_strategy.version}): <b class="${cls(m.net_profit)}">${signed(m.net_profit_pct, '%')}</b> · ${m.trades ?? 0} trades · ${r.prop_check?.passed ? '✓ limits kept' : '✕ limits broken'}
        · <a data-act="result" data-run="${esc(r._id)}" href="#backtest">view →</a> <span class="sub">${s.run_count} in total</span>` : '<span class="sub">No backtest started from this card yet</span>'}</div>
      <div class="st-actions" data-id="${esc(s.id)}">
        <button class="btn go small" data-act="test">▶ Start backtest</button><button class="btn small" data-act="edit">Edit</button>
        <button class="btn small" data-act="copy">Duplicate</button><button class="btn danger small" data-act="delete">Delete</button></div></div>`;
  }).join('') || '<div class="panel empty-big">No strategies yet. Press New strategy to add one.</div>';
  if (html !== strat.html) { $('#stList').innerHTML = html; strat.html = html; }   // polling must not steal focus
}

const tfChips = (all, on) => all.map((t) => `<label><input type="checkbox" value="${t}" ${on.includes(t) ? 'checked' : ''}><span>${t}</span></label>`).join('');

// Open the form. `id` null = new strategy, `src` = values to start from.
function openStrategyForm(id, src) {
  strat.editing = id;
  $('#stTitle').textContent = id ? `Edit ${src.name}` : 'New strategy';
  $('#stName').value = id ? src.name : src.name ? `${src.name} copy`.slice(0, 60) : '';
  $('#stSymbol').value = src.symbol || 'XAUUSD'; $('#stDesc').value = src.description || '';
  $('#stTfs').innerHTML = tfChips(strat.timeframes, src.timeframes || ['M15']);
  const groups = [...new Set(strat.fields.map((f) => f.group))];
  $('#stFields').innerHTML = groups.map((g) => `<h3 class="st-group">${esc(g)}</h3><div class="btform">` + strat.fields.filter((f) => f.group === g).map((f) => {
    const v = src.params?.[f.key] ?? f.default;
    if (f.type === 'choice') return `<label data-field="${f.key}">${esc(f.label)}<select id="p_${f.key}">${f.options.map(([n, t]) => `<option value="${n}" ${n === v ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select></label>`;
    return f.type === 'bool'
      ? `<label class="check one" data-field="${f.key}"><input type="checkbox" id="p_${f.key}" ${v ? 'checked' : ''}> ${esc(f.label)}</label>`
      : `<label data-field="${f.key}">${esc(f.label)}<input type="number" id="p_${f.key}" value="${v}" min="${f.min}" max="${f.max}" step="${f.type === 'int' ? 1 : 0.01}" required></label>`;
  }).join('') + '</div>').join('');
  $('#stErr').textContent = '';
  syncStrategyFields();
  $('#stForm').classList.remove('hidden'); $('#stForm').scrollIntoView({ block: 'start' }); $('#stName').focus();
}

// Hide settings that do not apply (e.g. risk % while a fixed lot is used). A hidden
// field is disabled so the browser does not block saving on it; its value is still sent.
function fieldValue(f) {
  const el = $('#p_' + f.key);
  return f.type === 'bool' ? el.checked : el.value === '' ? f.default : Number(el.value);
}
function syncStrategyFields() {
  const now = Object.fromEntries(strat.fields.map((f) => [f.key, fieldValue(f)]));
  strat.fields.filter((f) => f.show_if).forEach((f) => {
    const on = Object.entries(f.show_if).every(([k, v]) => [].concat(v).includes(now[k]));
    document.querySelector(`[data-field="${f.key}"]`).classList.toggle('hidden', !on);
    $('#p_' + f.key).disabled = !on;
  });
}
function closeStrategyForm() { strat.editing = null; $('#stForm').classList.add('hidden'); }

$('#stFields').addEventListener('change', syncStrategyFields);
$('#stForm').addEventListener('input', () => { $('#stErr').textContent = ''; });
$('#stNew').addEventListener('click', async () => { if (strat.fields.length || await loadStrategies()) openStrategyForm(null, {}); });
$('#stCancel').addEventListener('click', closeStrategyForm);
$('#stForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const params = Object.fromEntries(strat.fields.map((f) => [f.key, fieldValue(f)]));
  const body = { name: $('#stName').value, symbol: $('#stSymbol').value, description: $('#stDesc').value,
    timeframes: $$('#stTfs input:checked').map((i) => i.value), params };
  const id = strat.editing;
  const r = await api('/api/strategies' + (id ? '/' + encodeURIComponent(id) : ''), { method: id ? 'PUT' : 'POST', body: JSON.stringify(body) });
  if (!r.ok) { $('#stErr').textContent = r.body?.error || 'Could not save'; return; }
  closeStrategyForm(); toast(`Saved ${r.body.strategy.name}`); renderStrategies();
});
$('#stList').addEventListener('click', async (e) => {
  const b = e.target.closest('[data-act]'); if (!b) return;
  if (b.dataset.act === 'result') return;
  const s = strat.list.find((x) => x.id === b.parentElement.dataset.id); if (!s) return;
  if (b.dataset.act === 'edit') openStrategyForm(s.id, s);
  if (b.dataset.act === 'copy') openStrategyForm(null, s);
  if (b.dataset.act === 'test') { await initBtForm(); await fillStrategySelect(s.id); location.hash = 'backtest'; }
  if (b.dataset.act === 'delete' && confirm(`Delete the strategy "${s.name}"? Its backtest results stay.`)) {
    const r = await api('/api/strategies/' + encodeURIComponent(s.id), { method: 'DELETE' });
    if (strat.editing === s.id) closeStrategyForm();
    toast(r.ok ? `Deleted ${s.name}` : r.body?.error || 'Could not delete'); renderStrategies();
  }
});

// Strategy list in the New backtest form. Picking one fills in its symbol and timeframes.
let selectHtml = '';
async function fillStrategySelect(pick) {
  await loadStrategies();
  const el = $('#fStrategy'), was = pick || el.value, first = !selectHtml;
  const html = strat.list.map((s) => `<option value="${esc(s.id)}">${esc(s.name)} (v${s.version})</option>`).join('') || '<option value="">EA default settings</option>';
  if (html !== selectHtml) { el.innerHTML = selectHtml = html; if (strat.list.some((s) => s.id === was)) el.value = was; }
  if (pick) el.value = pick;
  if (pick || first || el.value !== was) applyStrategy();
}
function applyStrategy() {
  const s = strat.list.find((x) => x.id === $('#fStrategy').value); if (!s) return;
  $('#fSymbol').value = s.symbol; $$('#fTfs input').forEach((i) => { i.checked = s.timeframes.includes(i.value); });
}
$('#fStrategy').addEventListener('change', applyStrategy);

// ------------------------------------------------------------ controls
$$('.controls [data-cmd]').forEach((b) => b.addEventListener('click', async () => {
  const cmd = b.dataset.cmd, on = market, name = MARKET_NAME[on];
  if (cmd === 'CLOSEALL' && !confirm(`Close ALL open ${name} trades of the EA and pause ${name}?`)) return;
  if (cmd === 'RESETSTOP' && !confirm('Reset the max-drawdown stop so the EA can trade again? It counts for the whole account, so Gold and BTC both start again.')) return;
  const r = await api('/api/live/command?market=' + on, { method: 'POST', body: JSON.stringify({ cmd }) });
  toast(r.ok ? `Sent ${cmd} to ${name} - EA picks it up within 2s` : (r.body && r.body.error) || 'Failed');
  setTimeout(refresh, 2500);
}));

// ------------------------------------------------------------ polling
let pollH = null;
async function refresh() {
  // the portal was updated while this page was open: load the new page, unless something is being filled in
  if (outdated && Date.now() - btTouched > 120000 && $('#stForm').classList.contains('hidden') && !aiTyping() && !acTyping()) return location.reload();
  try {
    const [live, tester] = (await Promise.all([api('/api/live'), api('/api/tester/jobs')])).map((r) => r.body);
    renderMenuState(live, tester);
    await loadNews();
    renderNewsBadge();
    if (view === 'dashboard') { renderHomeNews(); await renderDashboard(live, tester); }
    else if (view === 'news') renderNews();
    else if (view === 'flow') await renderFlow();
    else if (view === 'live') await renderLive(live, tester);
    else if (view === 'strategies') await renderStrategies();
    else if (view === 'ai') await renderAi();
    else if (view === 'accounts') await renderAccounts();
    else await renderBacktest();
  } catch (e) { if (e.message !== 'auth') console.error(e); }
}
// a tab in the background is slowed down by the browser: catch up at once when it is looked at again
document.addEventListener('visibilitychange', () => { if (!document.hidden && pollH) refresh(); });
function startPolling() { stopPolling(); pollH = setInterval(refresh, 3000); }
function stopPolling() { if (pollH) clearInterval(pollH); pollH = null; }
setInterval(() => { $('#clock').textContent = new Date().toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); }, 1000);

function startApp() {
  $('#app').classList.remove('hidden');
  go(location.hash.slice(1) || 'dashboard');
  startPolling();
}

// ------------------------------------------------------------ boot
initAi();
initAccounts();
(async () => {
  const st = (await api('/api/auth/state')).body || {};
  if (st.authed) startApp(); else showVault();
})();
