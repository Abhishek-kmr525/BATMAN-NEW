// BATMAN portal: the AI page. Loaded after now.js and before app.js, uses app.js helpers at run time.
// In: /api/ai. Out: the latest idea, the switches, the API key forms and the list of earlier ideas.
// A saved key never comes back from the server; the page only knows that there is one.
'use strict';

const AI_SIDE = { buy: ['▲ BUY', 'good'], sell: ['▼ SELL', 'bad'], wait: ['Wait', 'wait'] };
// How the idea went on real prices, traded or not
const AI_RESULT = { waiting: 'Waiting for the entry price', open: 'Entry reached, still running', tp: 'Target hit', sl: 'Stop hit', expired: 'Entry not reached in time',
  missed: 'Price moved away before the entry', unknown: 'Not known, MT5 was off too long' };
const AI_EA = { sent: 'Sent to MT5', waiting: 'MT5 waits for the entry price', traded: 'Traded on the demo account', cancelled: 'Not traded' };
const aiTime = (t) => new Date(t * 1000).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
let aiState = null, aiKeysHtml = '';
const aiTyping = () => $$('#aiKeys input[name=key]').some((i) => i.value) || $('#aiKeys').contains(document.activeElement);

function aiIdeaHtml(i) {
  const [side, tone] = AI_SIDE[i.decision], list = (t, v) => v.length ? `<div><h3>${t}</h3><ul>${v.map((x) => `<li>${esc(x)}</li>`).join('')}</ul></div>` : '';
  const status = i.problem ? `<div class="ai-line neg">Do not trade this: ${esc(i.problem)}</div>`
    : i.decision === 'wait' ? '' : `<div class="ai-line">On the chart: <b>${AI_RESULT[i.result]}</b>${i.result === 'waiting' ? `, until ${aiTime(i.expires)}` : ''}</div>
      <div class="ai-line">In MT5: <b>${i.ea ? AI_EA[i.ea.state] : 'Not sent, automatic trading was off'}</b>${i.ea?.note ? ` (${esc(i.ea.note)})` : ''}</div>`;
  return `<div class="panel-h"><h2>Latest idea</h2><span class="sub">${ago(i.at)} · ${esc(i.model)}</span></div>
    <div class="ai-top ${tone}"><b>${side}</b><p>${esc(i.summary)}</p></div>
    ${i.entry == null ? '' : `<div class="kpis ai-nums">${kpi('Entry', i.entry)}${kpi('Stop-loss', i.sl, 'neg')}${kpi('Take-profit', i.tp, 'pos')}${kpi('Reward / risk', i.rr == null ? '—' : `${i.rr} : 1`)}${kpi('AI is sure', `${i.confidence}%`)}</div>`}
    ${status}
    <div class="ai-why">${list('Why', i.reasons)}${list('What can go wrong', i.risks)}</div>
    <div class="sub">${i.news ? `News for gold: ${esc(i.news.bias)}. ${esc(i.news.summary)}` : i.headlines ? `${plural(i.headlines, 'headline')} used.` : 'No news was used, only prices.'}${i.note ? ' ' + esc(i.note) : ''}</div>`;
}

// One bar for each key: how much is used and how much is left
function aiUsageHtml(s) {
  const rows = ['research', 'news'].filter((n) => s.jobs[n].usage && !s.jobs[n].shares).map((n) => {
    const j = s.jobs[n], u = j.usage, p = s.providers[j.provider], both = Object.values(s.jobs).some((o) => o.shares === n);
    const money = u.kind === 'money', show = (v) => money ? '$' + (v && v < 0.01 ? v.toFixed(4) : v.toFixed(2)) : v;
    const left = u.limit == null ? null : Math.max(0, u.limit - u.used), pct = u.limit ? Math.min(100, u.used / u.limit * 100) : 0;
    const what = money ? 'of your credit' : 'requests today';
    const note = money ? (u.empty ? 'OpenAI says the credit is used up. Add credit there, then type the new total below.'
        : u.unpriced ? 'The price of this model is not known here, so its use is not counted.' : 'Estimate: only what BATMAN used. OpenAI does not tell the real balance.')
      : `Starts again ${aiTime(u.reset_at)}. ` + (u.limit == null ? 'The limit of this model is not known.' : u.estimate ? 'The limit is an estimate for the free plan. Only what BATMAN used is counted.' : 'Google named this limit. Only what BATMAN used is counted.');
    return `<div class="ai-use ${pct >= 90 ? 'full' : pct >= 70 ? 'high' : ''}"><div class="row"><span><b>${esc(p.label)}</b> · ${both ? 'Research and news' : esc(j.label)} · ${esc(j.model)}</span>
      <span>${left == null ? '' : `<b>${show(left)} left</b>`}</span></div>
      <div class="bar" role="progressbar" aria-label="${esc(j.label)}: limit used" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(pct)}"><i style="width:${pct}%"></i></div>
      <div class="row sub"><span>${show(u.used)}${u.limit == null ? '' : ' of ' + show(u.limit)} ${what} used${u.limit ? ` (${pct > 0 && pct < 1 ? 'under 1' : Math.round(pct)}%)` : ''}</span><a href="${esc(p.usage_url)}" target="_blank" rel="noopener">Real numbers →</a></div>
      <p class="sub">${note}</p></div>`;
  });
  return rows.join('');
}

function aiKeyForm(name, j, providers) {
  const p = providers[j.provider || (name === 'news' ? 'gemini' : 'openai')];
  // method=post: if the script ever fails, the browser must not put the key into the address
  return `<form class="ai-key" method="post" data-job="${name}" autocomplete="off">
    <div class="panel-h"><h3>${esc(j.label)}</h3><span class="tag ${j.has_key ? 'green' : ''}">${j.has_key ? '✓ key saved' : name === 'news' ? 'optional' : 'no key'}</span></div>
    <p class="sub">${esc(j.hint)}</p>
    <div class="btform">
      <label class="span2">Service<select name="provider">${Object.entries(providers).map(([id, x]) => `<option value="${id}" ${x === p ? 'selected' : ''}>${esc(x.label)}</option>`).join('')}</select></label>
      ${j.has_key ? `<label class="span2" data-model>Model<select name="model">${j.models.map((m) => `<option ${m === j.model ? 'selected' : ''}>${esc(m)}</option>`).join('')}</select></label>` : ''}
      ${j.usage?.kind === 'money' ? `<label class="span2" data-model>Credit you added in total ($)<input name="credit" type="number" min="1" max="10000" step="0.01" value="${j.usage.limit}" required></label>` : ''}
      <label class="all">API key<input name="key" type="password" maxlength="300" autocomplete="new-password" spellcheck="false" placeholder="${j.has_key ? 'Saved. Paste a new key to change it.' : 'Paste the key here'}"></label>
    </div>
    <p class="sub" data-cost></p>
    <div class="st-err neg" role="alert"></div>
    <div class="st-actions"><button class="btn go" type="submit">Save</button>${j.has_key ? '<button class="btn ghost" type="button" data-remove>Remove key</button>' : ''}</div></form>`;
}
// The cost line and the model list belong to the chosen service
function aiSyncForm(form) {
  const id = form.provider.value, p = aiState.providers[id];
  form.querySelector('[data-cost]').innerHTML = `${esc(p.cost)} <a href="${esc(p.key_url)}" target="_blank" rel="noopener">Get a key →</a>`;
  form.querySelectorAll('[data-model]').forEach((el) => {
    const off = id !== aiState.jobs[form.dataset.job].provider;
    el.classList.toggle('hidden', off); el.querySelector('input,select').disabled = off;
  });
}

async function renderAi() {
  const r = await api('/api/ai');
  if (!r.ok) { $('#aiMsg').textContent = 'Could not read the AI settings.'; $('#aiMsg').className = 'panel ai-msg neg'; return; }
  const s = aiState = r.body, msg = s.busy ? 'The AI is thinking. This takes up to a few minutes.' : s.error || s.not_ready;
  $('#aiRun').disabled = s.busy || !!s.not_ready;
  $('#aiRun').textContent = s.busy ? 'Working…' : 'Research now';
  $('#aiMsg').className = 'panel ai-msg' + (msg ? '' : ' hidden') + (!s.busy && s.error ? ' neg' : '');
  $('#aiMsg').textContent = msg || '';
  $('#view-ai').classList.toggle('no-key', !s.jobs.research.has_key);

  const [latest, ...older] = s.ideas;
  $('#aiLatest').innerHTML = latest ? aiIdeaHtml(latest) : '<div class="panel-h"><h2>Latest idea</h2></div><div class="none">No idea yet. Add a key, then press Research now.</div>';
  $('#aiScore').textContent = s.score.done ? `${s.score.wins} of ${s.score.done} hit the target · ${signed(s.score.r)} R in total` : 'no finished idea yet';
  $('#aiList').innerHTML = older.length ? '<tr><th>Time</th><th>Idea</th><th>Entry</th><th>Stop</th><th>Target</th><th>On the chart</th><th>MT5</th></tr>' + older.map((i) =>
    `<tr title="${esc(i.summary)}"><td>${aiTime(i.at)}</td><td class="${{ buy: 'side-l', sell: 'side-s' }[i.decision] || ''}">${AI_SIDE[i.decision][0]}</td><td>${i.entry ?? '—'}</td><td>${i.sl ?? '—'}</td><td>${i.tp ?? '—'}</td>
      <td class="${{ tp: 'pos', sl: 'neg' }[i.result] || ''}">${i.problem ? 'Refused by the check' : AI_RESULT[i.result] || '—'}</td><td>${i.ea ? AI_EA[i.ea.state] : '—'}</td></tr>`).join('') : '<tr><td class="none">Nothing yet</td></tr>';

  const use = aiUsageHtml(s);
  $('#aiUse').innerHTML = use; $('#aiUsePanel').classList.toggle('hidden', !use);

  const every = $('#aiEvery');
  if (document.activeElement !== every) {
    every.innerHTML = s.every_choices.map((h) => `<option value="${h}">${h ? `Every ${h === 1 ? 'hour' : h + ' hours'}` : 'Only when I press the button'}</option>`).join('');
    every.value = s.every_hours;
  }
  $('#aiAuto').textContent = s.auto ? 'Switch off' : 'Switch on';
  $('#aiAuto').className = 'btn ' + (s.auto ? 'danger' : 'go');
  $('#aiAuto').disabled = !s.auto && !!s.auto_problem;
  $('#aiAutoTxt').innerHTML = s.auto ? `<b class="pos">On</b> for demo account ${esc(s.auto.login)} @ ${esc(s.auto.server)}. New ideas are traded by themselves.`
    : `<b>Off.</b> Ideas are only shown.${s.auto_problem ? ` ${esc(s.auto_problem)}.`.replace('..', '.') : ''}`;

  const html = ['research', 'news'].map((n) => aiKeyForm(n, s.jobs[n], s.providers)).join('');
  if (html !== aiKeysHtml && !aiTyping()) { $('#aiKeys').innerHTML = aiKeysHtml = html; $$('#aiKeys form').forEach(aiSyncForm); }
}

async function aiSend(path, method, body) {
  const r = await api('/api/ai/' + path, { method, body: JSON.stringify(body || {}) });
  if (!r.ok) toast(r.body?.error || 'Failed');
  await renderAi();
  return r;
}
// Called once by app.js, when its helpers exist
function initAi() {
  $('#aiRun').addEventListener('click', () => { $('#aiRun').disabled = true; aiSend('research', 'POST'); });
  $('#aiEvery').addEventListener('change', async (e) => { e.target.blur(); await aiSend('settings', 'PUT', { every_hours: Number(e.target.value) }); });
  $('#aiAuto').addEventListener('click', () => {
    if (!aiState.auto && !confirm('Trade new AI ideas by themselves on this demo account?\n\nThe EA keeps its own limits: lot size, risk per trade, trades per day, daily stop and trading hours. The AI can be wrong and lose.')) return;
    aiSend('settings', 'PUT', { auto: !aiState.auto });
  });
  $('#aiKeys').addEventListener('change', (e) => { if (e.target.name === 'provider') aiSyncForm(e.target.form); });
  // a key says itself which service it is for
  $('#aiKeys').addEventListener('input', (e) => {
    if (e.target.name !== 'key') return;
    const k = e.target.value.trim(), id = k.startsWith('sk-') ? 'openai' : /^(AIza|AQ\.)/.test(k) ? 'gemini' : null, f = e.target.form;
    if (id && f.provider.value !== id) { f.provider.value = id; aiSyncForm(f); }
  });
  $('#aiKeys').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target, b = f.querySelector('[type=submit]'), err = f.querySelector('[role=alert]');
    b.disabled = true; b.textContent = 'Checking the key…'; err.textContent = '';
    const r = await api('/api/ai/jobs/' + f.dataset.job, { method: 'PUT', body: JSON.stringify({ provider: f.provider.value, key: f.key.value, model: f.model?.value,
      credit: f.credit && !f.credit.disabled ? Number(f.credit.value) : undefined }) });
    b.disabled = false; b.textContent = 'Save';
    if (!r.ok) { err.textContent = r.body?.error || 'Could not save'; return; }
    f.key.value = ''; document.activeElement?.blur(); aiKeysHtml = ''; toast('Key works and is saved. Now press Research now.'); renderAi();
  });
  $('#aiKeys').addEventListener('click', async (e) => {
    if (!e.target.closest('[data-remove]') || !confirm('Remove this key from the server?')) return;
    const form = e.target.closest('form'); form.key.value = ''; e.target.blur(); aiKeysHtml = '';
    aiSend('jobs/' + form.dataset.job, 'DELETE');
  });
}
