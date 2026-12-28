// BATMAN portal: live news for gold. Loaded before app.js, uses its helpers at run time.
// In: the answer of /api/news (see portal/news.py). Times are shown in the viewer's own time zone.
// Out: the News page, the news panel of the home page and the badge in the menu.
'use strict';

const news = { data: null, readAt: 0 };
const SOON_SEC = 3600;          // a big event this close shows in the menu
const JUST_OUT_SEC = 900;       // this long after its time an event counts as "now"

// The server reads the sources every few minutes, so asking it once a minute is enough
async function loadNews() {
  if (Date.now() - news.readAt < 60000) return;
  news.readAt = Date.now();
  try {
    const r = await api('/api/news');
    if (r.ok) news.data = r.body;
  } catch (e) { news.readAt = 0; throw e; }
}

const nowSec = () => Date.now() / 1000;
const dayName = (d) => d.toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });
const clockTime = (unix) => new Date(unix * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
// a holiday is a whole US date: do not let the viewer's time zone move it
const eventDay = (e) => dayName(e.impact === 'holiday' ? new Date(e.day + 'T12:00') : new Date(e.at * 1000));
function timeLeft(sec) {
  const m = Math.max(1, Math.round(sec / 60)), h = Math.floor(m / 60);
  return m < 60 ? `${m} min` : h < 24 ? `${h} h ${m % 60} min` : `${plural(Math.floor(h / 24), 'day')} ${h % 24} h`;
}
const lateSource = (key) => news.data.sources.find((s) => s.key === key).late;
const nextBig = () => news.data?.events.find((e) => e.impact === 'high' && e.at > nowSec() - JUST_OUT_SEC);

function describeNextBig() {
  const e = nextBig();
  if (!e) return lateSource('calendar')
    ? { tone: 'bad', title: 'No calendar right now', text: 'The calendar source does not answer. The portal keeps trying.' }
    : { tone: 'wait', title: 'No more big US news this week', text: 'The list for the next week comes by itself when the new week starts.' };
  const left = e.at - nowSec(), same = news.data.events.filter((x) => x.impact === 'high' && x.at === e.at).map((x) => esc(x.title)).join(' + ');
  return { tone: left < SOON_SEC ? 'hold' : 'wait', title: left > 0 ? `${same} in ${timeLeft(left)}` : `${same} is out now`,
    text: `${eventDay(e)}, ${clockTime(e.at)} your time. Gold can jump fast around this time.` };
}

const TOPIC = { gold: 'Gold', usd: 'US dollar' };
const headlineList = (items) => items.map((h) => `<li class="${h.topic === 'gold' ? 'hold' : 'wait'}"><a href="${esc(h.url)}" target="_blank" rel="noopener noreferrer"><i></i>
  <span class="h-t">${esc(h.title)}<small>${TOPIC[h.topic]} · ${esc(h.source)}</small></span><time>${ago(h.at)}</time></a></li>`).join('');

function renderNews() {
  const D = news.data; if (!D) return;
  const next = describeNextBig();
  $('#newsNext').className = 'verdict ' + next.tone;
  $('#newsNext').innerHTML = `<b>${next.title}</b><span>${next.text}</span>`;
  $('#newsSources').innerHTML = D.sources.map((s) => `<span class="tag ${s.late ? 'red' : 'green'}">${esc(s.name)}: ${s.ok_at ? ago(s.ok_at) : 'no answer yet'}</span>`).join('');

  const last = Math.max(...D.sources.map((s) => s.ok_at || 0));
  $('#newsLast').innerHTML = `${last ? `Last refreshed ${clockTime(last)} (${ago(last)})` : 'Not loaded yet'}<br>By itself: headlines every 5 min, events every hour`;

  let day = '';
  $('#newsEvents').innerHTML = D.events.map((e) => {
    const d = eventDay(e), head = d === day ? '' : `<li class="ev-day">${d}</li>`; day = d;
    const past = e.impact === 'holiday' ? new Date(e.day + 'T23:59') < new Date() : e.at < nowSec() - JUST_OUT_SEC;
    const numbers = [e.forecast && `expected ${esc(e.forecast)}`, e.previous && `last time ${esc(e.previous)}`].filter(Boolean).join(' · ');
    return `${head}<li class="ev ${e.impact}${past ? ' past' : ''}"><time>${e.impact === 'holiday' ? 'All day' : clockTime(e.at)}</time>
      <span class="h-t">${esc(e.title)}${numbers ? `<small>${numbers}</small>` : ''}</span><span class="tag ${e.impact === 'high' ? 'red' : ''}">${{ high: 'Big', medium: 'Medium', holiday: 'Holiday' }[e.impact]}</span></li>`;
  }).join('') || '<li class="none">No events loaded yet</li>';

  const only = $('#newsTopic').value, items = D.headlines.filter((h) => !only || h.topic === only);
  $('#newsHeadlines').innerHTML = headlineList(items) || '<li class="none">No headlines right now</li>';
}
document.getElementById('newsTopic').addEventListener('change', renderNews);

document.getElementById('newsRefresh').addEventListener('click', async (e) => {
  const b = e.currentTarget;
  b.disabled = true; b.textContent = '↻ Refreshing…';
  try {
    const r = await api('/api/news/refresh', { method: 'POST', body: '{}' });
    if (!r.ok) return toast('Could not refresh. Try again in a minute.');
    news.data = r.body.news; news.readAt = Date.now();
    renderNews(); renderNewsBadge();
    const res = r.body.result, failed = news.data.sources.filter((s) => res[s.key] === 'failed').map((s) => s.name);
    toast(failed.length ? `No answer from ${failed.join(' and ')}. The older news stays.`
      : Object.values(res).includes('ok') ? 'News refreshed' : 'The news is already fresh');
  } catch (err) { if (err.message !== 'auth') toast('Could not refresh. Is the portal reachable?'); }
  finally { b.disabled = false; b.textContent = '↻ Refresh now'; }
});

function renderHomeNews() {
  if (!news.data) return;
  const next = describeNextBig(), gold = news.data.headlines.filter((h) => h.topic === 'gold');
  $('#homeNext').className = 'verdict ' + next.tone;
  $('#homeNext').innerHTML = `<b>${next.title}</b><span>${next.text}</span>`;
  $('#homeHeadlines').innerHTML = headlineList((gold.length ? gold : news.data.headlines).slice(0, 4)) || '<li class="none">No headlines right now</li>';
}

function renderNewsBadge() {
  const e = nextBig(), left = e ? e.at - nowSec() : Infinity;
  $('#newsBadge').textContent = left > SOON_SEC ? '' : left > 0 ? `${Math.ceil(left / 60)}m` : 'now';
}
