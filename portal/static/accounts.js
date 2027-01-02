// BATMAN portal: the Accounts page. Loaded after now.js and before app.js, uses app.js helpers at run time.
// In: /api/accounts. Out: the list of MT5 accounts, the progress of a switch and the form for a new account.
// A password goes to the server once and is never sent back.
'use strict';

const AC_TYPE = { demo: ['Demo', 'green'], contest: ['Contest', 'amber'], real: ['Real money', 'red'] };
const AC_WARN = 'MT5 closes and opens again. This takes about a minute. If Algo Trading is on, the EA trades on that account from then on.';
let acState = null, acHtml = '', acTimer = null, acSeen = null;
const acTyping = () => $('#acForm').contains(document.activeElement) || [...$('#acForm').elements].some((i) => i.value);

function acRow(a, s) {
  const [type, tone] = AC_TYPE[a.type] || ['Type not known yet', ''], off = !s.available || s.blocked || s.job?.status === 'running';
  const money2 = a.balance == null ? '' : `${money(a.balance)} ${esc(a.currency || '')}`;
  return `<div class="ac-row ${a.current ? 'on' : ''}" data-login="${esc(a.login)}">
    <div class="ac-who"><b>${esc(a.name || a.server || 'MT5 account')}</b><span class="sub">${esc(a.login)} · ${esc(a.server)}</span></div>
    <div class="ac-bal"><b>${money2}</b><span class="sub">${money2 ? (a.current && s.connected ? 'balance now' : 'last known balance') : ''}</span></div>
    <div class="ac-tags"><span class="tag ${tone}">${type}</span></div>
    <div class="ac-act">${a.current ? `<span class="tag ${s.connected ? 'green' : 'amber'}">${s.connected ? '● In use' : 'In use, EA offline'}</span>`
      : `<button class="btn go small" data-ac="use" ${off ? 'disabled' : ''}>Switch to this</button><button class="btn ghost small" data-ac="remove" aria-label="Remove ${esc(a.name || a.login)}">Remove</button>`}</div></div>`;
}

function acJobHtml(j) {
  const head = { running: 'Changing the account…', done: 'Account changed', failed: 'The account was not changed' }[j.status];
  return `<div class="panel-h"><h2>${head}</h2><span class="sub">${esc(j.login)} · ${esc(j.server)}</span></div>
    <div class="pipe">${j.steps.map((s) => `<div class="step ${s.state}"><i>${STEP_ICON[s.state]}</i><span>${esc(s.label)}</span><small></small></div>`).join('')}</div>
    ${j.error ? `<p class="ac-note neg">${esc(j.error)}</p>` : ''}${j.note ? `<p class="ac-note">${esc(j.note)}</p>` : ''}`;
}

async function renderAccounts() {
  clearTimeout(acTimer);
  const r = await api('/api/accounts');
  if (!r.ok) { $('#acState').textContent = 'Could not read the accounts'; return; }
  const s = acState = r.body, j = s.job, running = j?.status === 'running';
  $('#acJob').classList.toggle('hidden', !j);
  if (j) $('#acJob').innerHTML = acJobHtml(j);
  if (acSeen === 'running' && j?.status === 'done') toast('MT5 now uses account ' + j.login);
  acSeen = j?.status;
  const why = !s.available ? 'Accounts can be changed only on the server.' : running ? '' : s.blocked;
  $('#acBlocked').textContent = why || ''; $('#acBlocked').classList.toggle('hidden', !why);
  $('#acState').textContent = s.connected && s.algo_on === false ? 'Algo Trading is off in MT5' : '';
  const html = s.accounts.map((a) => acRow(a, s)).join('') || '<div class="none">No account yet. Add one below.</div>';
  if (html !== acHtml) $('#acList').innerHTML = acHtml = html;       // polling must not steal focus
  $('#acForm button').disabled = !s.available || !!s.blocked || running;
  if (running && view === 'accounts' && pollH) acTimer = setTimeout(renderAccounts, 1000);
}

async function acUse(body) {
  const r = await api('/api/accounts/use', { method: 'POST', body: JSON.stringify(body) });
  await renderAccounts();
  if (r.ok) $('#acJob').scrollIntoView({ behavior: 'smooth', block: 'center' });
  return r;
}

// Called once by app.js, when its helpers exist
function initAccounts() {
  const form = $('#acForm'), offline = () => acState?.connected ? '' : '\n\nThe EA is offline, so the portal cannot see if a trade is open. Check that first.';
  form.addEventListener('input', () => { $('#acErr').textContent = ''; });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(form));
    if (!confirm(`Switch MT5 to account ${body.login}?\n\n${AC_WARN}${offline()}`)) return;
    const r = await acUse(body);
    form.elements.password.value = '';
    if (r.ok) { form.reset(); document.activeElement?.blur(); } else $('#acErr').textContent = r.body?.error || 'Failed';
  });
  $('#acList').addEventListener('click', async (e) => {
    const b = e.target.closest('[data-ac]'); if (!b) return;
    const login = b.closest('[data-login]').dataset.login;
    if (b.dataset.ac === 'use') {
      if (!confirm(`Switch MT5 to account ${login}?\n\n${AC_WARN}${offline()}`)) return;
      const r = await acUse({ login });
      if (!r.ok) toast(r.body?.error || 'Failed');
    } else if (confirm(`Remove account ${login} from this list? The account itself stays at your broker, and MT5 may still remember its login.`)) {
      const r = await api('/api/accounts/' + encodeURIComponent(login), { method: 'DELETE' });
      if (!r.ok) toast(r.body?.error || 'Failed');
      renderAccounts();
    }
  });
}
