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
const aiTyping = () => $$('#aiKeys input').some((i) => i.value) || $('#aiKeys').contains(document.activeElement);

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

function aiKeyForm(name, j, providers) {
  const p = providers[j.provider || (name === 'news' ? 'gemini' : 'openai')];
  // method=post: if the script ever fails, the browser must not put the key into the address
  return `<form class="ai-key" method="post" data-job="${name}" autocomplete="off">
    <div class="panel-h"><h3>${esc(j.label)}</h3><span class="tag ${j.has_key ? 'green' : ''}">${j.has_key ? '✓ key saved' : name === 'news' ? 'optional' : 'no key'}</span></div>
    <p class="sub">${esc(j.hint)}</p>
    <div class="btform">
      <label class="span2">Service<select name="provider">${Object.entries(providers).map(([id, x]) => `<option value="${id}" ${x === p ? 'selected' : ''}>${esc(x.label)}</option>`).join('')}</select></label>
      ${j.has_key ? `<label class="span2" data-model>Model<select name="model">${j.models.map((m) => `<option ${m === j.model ? 'selected' : ''}>${esc(m)}</option>`).join('')}</select></label>` : ''}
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
  form.querySelector('[data-model]')?.classList.toggle('hidden', id !== aiState.jobs[form.dataset.job].provider);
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
  $('#aiKeys').addEventListener('submit', async (e) => {
    e.preventDefault();
    const f = e.target, b = f.querySelector('[type=submit]'), err = f.querySelector('[role=alert]');
    b.disabled = true; b.textContent = 'Checking the key…'; err.textContent = '';
    const r = await api('/api/ai/jobs/' + f.dataset.job, { method: 'PUT', body: JSON.stringify({ provider: f.provider.value, key: f.key.value, model: f.model?.value }) });
    b.disabled = false; b.textContent = 'Save';
    if (!r.ok) { err.textContent = r.body?.error || 'Could not save'; return; }
    f.key.value = ''; document.activeElement?.blur(); aiKeysHtml = ''; toast('Saved, the key works'); renderAi();
  });
  $('#aiKeys').addEventListener('click', async (e) => {
    if (!e.target.closest('[data-remove]') || !confirm('Remove this key from the server?')) return;
    const form = e.target.closest('form'); form.key.value = ''; e.target.blur(); aiKeysHtml = '';
    aiSend('jobs/' + form.dataset.job, 'DELETE');
  });
}
