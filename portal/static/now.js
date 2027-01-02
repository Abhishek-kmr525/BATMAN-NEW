// BATMAN portal: says in plain words what is going on. Loaded before app.js, uses its helpers at run time.
// In: the answers of /api/live, /api/tester/jobs, /api/live/trades and /api/backtests.
// Out: the "Right now" cards and "What happened" list of the dashboard, the state shown in the menu on
// every page, and the one-sentence verdict of a backtest.
'use strict';

const HOUR = 3600;
const EXIT_TXT = { tp: 'Target hit', sl: 'Stop hit', time: 'Closed by time', rule: 'Closed by a safety rule', signal: 'Opposite signal' };
const exitText = (r) => EXIT_TXT[r] || r || '';
const signedMoney = (v, cur = '$') => (v == null || isNaN(v)) ? '—' : (v > 0 ? '+' : '') + money(v, cur);
const plural = (n, word) => `${n} ${word}${Number(n) === 1 ? '' : 's'}`;

// Gold trades from Sunday 18:00 to Friday 17:00 New York time. The broker's own clock stands still
// while the market is closed, so it cannot tell us this.
function goldMarketOpen(now = new Date()) {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', weekday: 'short', hour: 'numeric', hourCycle: 'h23' })
    .formatToParts(now).map((x) => [x.type, x.value]));
  const h = Number(p.hour);
  return p.weekday === 'Sat' ? false : p.weekday === 'Sun' ? h >= 18 : p.weekday === 'Fri' ? h < 17 : true;
}

// Seconds the broker's clock is ahead of UTC. Exact while prices move, else the usual +2 h.
function brokerOffset(live) {
  const st = live?.status, diff = st ? Date.parse(st.updated + 'Z') / 1000 - st.gmt_unix : NaN;
  return live?.online && goldMarketOpen() && Math.abs(diff) < 15 * HOUR ? Math.round(diff / 1800) * 1800 : 2 * HOUR;
}

function ago(unix) {
  const s = Math.max(0, Date.now() / 1000 - unix);
  if (s < 60) return 'just now';
  if (s < HOUR) return `${Math.floor(s / 60)} min ago`;
  if (s < 24 * HOUR) return `${Math.floor(s / HOUR)} h ago`;
  return plural(Math.floor(s / 24 / HOUR), 'day') + ' ago';
}

// ------------------------------------------------------------ one state, in words
// tone: good (all fine), busy (a backtest runs), wait (nothing to do now), hold (stopped on purpose), bad (needs you)

const runningJob = (tester) => tester?.jobs.find((j) => j.status === 'running');
const mt5IsBusy = (tester) => ['waiting', 'running'].includes(tester?.reopen);

// market: gold or btc, the chart this EA runs on
function describeLive(live, tester, market = 'gold') {
  const btc = market === 'btc';
  if (!live?.online && (runningJob(tester) || mt5IsBusy(tester)))
    return { tone: 'busy', short: 'Backtest runs', title: 'Paused while a backtest runs', text: 'MT5 can do only one thing at a time. Live trading comes back by itself after the backtest.' };
  if (!live?.found) return { tone: 'bad', short: 'Not connected', title: 'Not connected yet', text: btc ? 'BTC needs a broker that offers BTC/USD. The MetaQuotes demo does not. With one that does, put BatmanGold on its BTCUSD chart in MT5.'
    : 'In MT5, put BatmanGold on the XAUUSD chart and turn on Algo Trading.' };
  if (!live.online) return { tone: 'bad', short: 'Offline', title: 'Offline', text: `No news from MT5 for ${ago(Date.now() / 1000 - live.age_sec).replace(' ago', '').replace('just now', 'a few seconds')}. Check that MT5 is open.` };

  const st = live.status, L = st.limits, open = st.positions.length;
  if (st.state === 'hardstop') return { tone: 'bad', short: 'Safety stop', title: 'Stopped to protect the account', text: `The account fell ${L.ea_max_stop_pct}% in total. It trades again only after you reset the stop on the Live page.` };
  if (!st.algo_trading_on) return { tone: 'bad', short: 'Blocked in MT5', title: 'MT5 is not letting it trade', text: 'Turn on the Algo Trading button in MT5.' };
  if (open) {
    const pnl = st.positions.reduce((sum, p) => sum + p.profit, 0), cur = st.account.currency === 'USD' ? '$' : '';
    const sides = [...new Set(st.positions.map((p) => p.side === 'long' ? 'buy' : 'sell'))].join(' and ');
    const paused = st.state === 'paused' ? ' Paused: no new trades after this.' : '';
    return { tone: 'good', short: 'In a trade', title: `In a ${sides} trade`, text: `${plural(open, 'trade')} open, now <b class="${cls(pnl)}">${signedMoney(pnl, cur)}</b>.${paused}` };
  }
  if (st.state === 'paused') return { tone: 'hold', short: 'Paused', title: 'Paused by you', text: 'No new trades until you press Resume on the Live page.' };
  if (st.state === 'daystop') return { tone: 'hold', short: 'Day stop', title: 'Stopped for today', text: `Today's loss reached ${L.ea_daily_stop_pct}%. It starts again tomorrow.` };
  // BTC has prices at the weekend too, so there the broker's own date is right
  if (btc && [0, 6].includes(new Date(st.updated + 'Z').getUTCDay())) return { tone: 'wait', short: 'Weekend', title: 'On, but not at the weekend', text: 'BTC follows the same rules as gold: no new trades on Saturday and Sunday, broker time.' };
  if (!btc && !goldMarketOpen()) return { tone: 'wait', short: 'Market closed', title: 'On, but the market is closed', text: 'Gold does not trade at the weekend. It goes on by itself when the market opens.' };
  if (st.trades_today >= L.max_trades_day) return { tone: 'wait', short: 'Done for today', title: 'Done for today', text: `It made its ${plural(L.max_trades_day, 'trade')} for today.` };
  const [from, to] = L.session.split('-').map((x) => parseInt(x, 10)), hour = Number(st.updated.slice(11, 13));
  if (hour < from || hour >= to) return { tone: 'wait', short: 'Outside hours', title: 'On, waiting for its trading hours', text: `It opens trades only from ${esc(L.session.replace('-', ' to '))}, broker time.` };
  return { tone: 'good', short: 'Running', title: 'On, waiting for a signal', text: `${st.trades_today} of ${plural(L.max_trades_day, 'trade')} used today.` };
}

function describeTest(tester) {
  const jobs = tester?.jobs || [], job = runningJob(tester), queued = jobs.filter((j) => j.status === 'queued').length;
  const more = queued ? ` ${queued} more in the queue.` : '';
  const name = (j) => `${esc(j.strategy ? j.strategy.name : 'Default settings')} on ${esc(j.timeframe)}`;
  if (job) {
    const p = job.step === 'test' ? job.progress : null, step = job.steps.find((s) => s.state === 'running');
    return { tone: 'busy', percent: p ? p.percent : null, short: p ? Math.floor(p.percent) + '%' : 'running',
      title: p ? `Testing, ${Math.floor(p.percent)}% done` : `${esc(step ? step.label : 'Starting')}…`,
      text: `${name(job)}.${p ? ` ${plural(p.trades, 'trade')} so far.` : ''}${job.left != null ? ` About ${fmtSec(job.left)} left.` : ''}${more}` };
  }
  if (queued) return { tone: 'busy', percent: null, short: 'queued', title: 'Starting…', text: `${plural(queued, 'backtest')} in the queue.` };
  if (tester?.reopen === 'running') return { tone: 'busy', percent: null, short: '', title: 'Finished, opening MT5 again', text: 'Live trading starts again in a moment.' };
  if (tester?.reopen === 'failed') return { tone: 'bad', short: '!', title: 'MT5 did not open again', text: 'Open MT5 yourself, or live trading stays off.' };
  const last = jobs[0];
  if (last?.status === 'failed') return { tone: 'bad', short: '!', title: 'The last backtest failed', text: `${name(last)}: ${esc(last.error)}` };
  return { tone: 'wait', short: '', title: 'No backtest running', text: 'Pick a strategy and test it on old prices.' };
}

// A backtest result in one sentence, e.g. "Made +19.58% with 123 trades and kept the account rules."
function verdict(run) {
  const m = run.metrics || {}, pc = run.prop_check || {}, pct = m.net_profit_pct;
  if (!m.trades) return { tone: 'wait', title: 'No trades', text: 'The strategy opened no trade in this period.' };
  const title = pct > 0 ? `Made ${pct.toFixed(2)}%` : pct < 0 ? `Lost ${Math.abs(pct).toFixed(2)}%` : 'Made nothing, lost nothing';
  const text = `${plural(m.trades, 'trade')}. ` + (pc.passed
    ? `Stayed inside the account's loss limits${pc.profit_target_reached ? ' and reached the profit target' : ', but did not reach the profit target'}.`
    : "Broke the account's loss limits, so a prop account would have been lost.");
  return { tone: !pc.passed || pct < 0 ? 'bad' : 'good', title, text };
}

// ------------------------------------------------------------ drawing
const card = (label, d, link, extra = '') => `<article class="now ${d.tone}"><div class="now-l"><i></i>${label}</div>
  <h2>${d.title}</h2><p>${d.text}</p>${extra}<a href="${link[0]}"${link[2] ? ` data-run="${esc(link[2])}"` : ''}>${link[1]} →</a></article>`;

function renderNow(live, tester, latest) {
  const test = describeTest(tester);
  const bar = test.percent === undefined ? '' : `<div class="now-bar">${test.percent === null ? '<i></i>' : `<b style="width:${test.percent}%"></b>`}</div>`;
  const result = latest ? verdict(latest) : { tone: 'wait', title: 'No result yet', text: 'The first backtest you run shows up here.' };
  if (latest) result.text = `${esc(stratName(latest))} on ${esc(runTf(latest))}. ${result.text}`;
  $('#nowCards').innerHTML = card('Live trading', describeLive(live, tester), ['#live', 'Open Live']) +
    card('Backtest', test, ['#backtest', runningJob(tester) ? 'See every step' : 'Open Backtest'], bar) +
    card('Latest result', result, ['#backtest', latest ? 'See the details' : 'Run a backtest', latest?._id]);
}

// Trades and backtests in one list, newest first
function renderHappened(live, tester, trades, runs) {
  const off = brokerOffset(live), cur = live?.status?.account.currency === 'USD' ? '$' : '', rows = [];
  trades.slice(0, 15).forEach((t) => {
    const at = Date.parse(t.exit_time + 'Z') / 1000 - off, pnl = +t.pnl;
    if (at) rows.push({ at, tone: pnl > 0 ? 'good' : pnl < 0 ? 'bad' : 'wait', title: `${t.side === 'long' ? 'Buy' : 'Sell'} trade closed, <b class="${cls(pnl)}">${signedMoney(pnl, cur)}</b>`, text: esc(exitText(t.exit_reason)), href: '#live' });
  });
  runs.slice(0, 15).forEach((r) => {
    const v = verdict(r);
    rows.push({ at: r._mtime, tone: v.tone, title: `Backtest finished: ${v.title.toLowerCase()}`, text: `${esc(stratName(r))} on ${esc(runTf(r))}`, href: '#backtest', run: r._id });
  });
  (tester?.jobs || []).filter((j) => j.status === 'failed').forEach((j) =>
    rows.push({ at: j.finished_at, tone: 'bad', title: 'Backtest failed', text: esc(j.error), href: '#backtest' }));
  rows.sort((a, b) => b.at - a.at);
  $('#happened').innerHTML = rows.slice(0, 7).map((r) => `<li class="${r.tone}"><a href="${r.href}"${r.run ? ` data-run="${esc(r.run)}"` : ''}><i></i>
    <span class="h-t">${r.title}<small>${r.text}</small></span><time>${ago(r.at)}</time></a></li>`).join('') || '<li class="none">Nothing yet. Trades and backtests show up here.</li>';
}

// The menu shows the live state and a running backtest on every page
function renderMenuState(live, tester) {
  const d = describeLive(live, tester), t = describeTest(tester), pill = $('#connPill'), badge = $('#btBadge');
  pill.className = 'conn ' + d.tone;
  pill.title = d.title;
  pill.querySelector('span').textContent = d.short;
  badge.textContent = t.tone === 'busy' || t.tone === 'bad' ? t.short : '';
  badge.className = 'nav-badge ' + t.tone;
}
