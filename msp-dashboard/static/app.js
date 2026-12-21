/* Zero-Friction Triage wallboard.
   - Polls the backend every REFRESH seconds (backend serves a cache, so this is cheap).
   - Ages and countdowns tick locally every second from server timestamps. */
(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const WIDE_QUERY = window.matchMedia('(min-width: 2400px)');
  const VIEWS = ['wallboard', 'gaps', 'split'];

  let meta = {
    refresh_seconds: 60,
    thresholds: { fire_warn_minutes: 10, fire_crit_minutes: 15, sla_warn_minutes: 30, stale_days: 3 },
  };
  let clockOffset = 0;        // server time minus browser time, in ms
  let lastPollStart = 0;
  let inflight = false;
  let offline = false;
  let lastSyncMs = null;

  const nowMs = () => Date.now() + clockOffset;
  const pad = (n) => String(n).padStart(2, '0');

  /* ---------- DOM helper ---------------------------------------------------------- */
  function h(tag, attrs = {}, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (v === null || v === undefined || v === false) continue;
      if (k === 'hidden') el.hidden = true;
      else el.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat()) {
      if (kid === null || kid === undefined || kid === false) continue;
      el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }

  /* ---------- Formatting ---------------------------------------------------------- */
  function fmtAge(ms) {
    const s = Math.max(0, Math.floor(ms / 1000));
    const m = Math.floor(s / 60);
    if (m >= 2880) return `${Math.floor(m / 1440)}d ${Math.floor((m % 1440) / 60)}h`;
    if (m >= 60) return `${Math.floor(m / 60)}h ${pad(m % 60)}m`;
    return `${m}m ${pad(s % 60)}s`;
  }
  function fmtLeft(ms) {
    const mins = Math.floor(ms / 60000);
    return `${Math.floor(mins / 60)}h ${mins % 60}m left`;
  }
  function fmtOver(ms) {
    const mins = Math.max(0, Math.floor(ms / 60000));
    return mins >= 60 ? `BREACHED by ${Math.floor(mins / 60)}h ${mins % 60}m` : `BREACHED by ${mins}m`;
  }
  function fmtDate(ms) {
    return ms ? new Date(ms).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }) : 'None';
  }
  function prioClass(name) {
    return /critical|urgent|priority 1/i.test(name) ? 'p-crit' : /high|priority 2/i.test(name) ? 'p-high' : 'p-norm';
  }
  function priorityBadge(name) {
    return h('span', { class: `badge ${prioClass(name)}` }, name || 'No priority');
  }
  function ticketLink(t) {
    return h('a', { class: 'ticket-id', href: t.url, target: '_blank', rel: 'noopener', title: 'Open in ConnectWise' }, `#${t.id}`);
  }

  /* ---------- Keyed list update: only touch cards that actually changed ------------ */
  function reconcile(container, items, sigOf, build) {
    const existing = new Map();
    for (const node of container.children) existing.set(node.dataset.key, node);

    const wanted = [];
    for (const item of items) {
      const key = String(item.id);
      const sig = JSON.stringify(sigOf(item));
      let node = existing.get(key);
      if (!node || node.dataset.sig !== sig) {
        if (node) node.remove();
        node = build(item);
        node.dataset.key = key;
        node.dataset.sig = sig;
      }
      existing.delete(key);
      wanted.push(node);
    }
    for (const node of existing.values()) node.remove();

    let cursor = container.firstElementChild;
    for (const node of wanted) {
      if (node === cursor) cursor = cursor.nextElementSibling;
      else container.insertBefore(node, cursor);
    }
  }

  /* ---------- Card builders ---------------------------------------------------------- */
  function buildFire(t) {
    return h('article', { class: 'card fire-card tier-normal', 'data-entered': t.entered_ms, 'data-tier': 'normal' },
      h('div', { class: 'top' }, ticketLink(t), h('span', { class: 'badge tier-badge', hidden: true })),
      h('p', { class: 'summary' }, t.summary),
      h('div', { class: 'age' }),
      h('div', { class: 'meta' },
        h('span', { class: 'company' }, t.company || 'No company'),
        priorityBadge(t.priority),
        t.screenconnect_url && h('a', { class: 'sc-btn', href: t.screenconnect_url, target: '_blank', rel: 'noopener' }, 'Launch ScreenConnect')),
      h('div', { class: 'heat' }, h('i')));
  }

  function buildSla(t) {
    return h('article', { class: 'card sla-card tier-normal', 'data-due': t.sla_due_ms, 'data-tier': 'normal' },
      h('div', { class: 'clock' }, h('span', { class: 'remain' }),
        h('small', {}, t.sla_source === 'estimated' ? 'Estimated target' : 'SLA target')),
      h('div', { class: 'info' },
        h('div', { class: 'top' }, ticketLink(t), priorityBadge(t.priority)),
        h('p', { class: 'summary', title: t.summary }, t.summary),
        h('div', { class: 'meta' },
          h('span', { class: 'company' }, t.company || 'No company'),
          h('span', {}, t.tech ? `Owner: ${t.tech}` : 'Unassigned'))));
  }

  function buildEmpCard(t) {
    return h('article', { class: `card emp-card ${prioClass(t.priority)}`, 'data-entered': t.entered_ms },
      h('div', { class: 'top' }, ticketLink(t), priorityBadge(t.priority),
        h('span', { class: 'since', title: 'Time since the ticket was entered' })),
      h('p', { class: 'summary', title: t.summary }, t.summary),
      h('div', { class: 'meta' },
        h('span', { class: 'company' }, t.company || 'No company'),
        h('span', { class: 'status-tag' }, t.status || 'No status'),
        t.screenconnect_url && h('a', { class: 'sc-btn', href: t.screenconnect_url, target: '_blank', rel: 'noopener', title: 'Launch ScreenConnect' }, 'ScreenConnect')));
  }

  function buildLane(e) {
    const id = `lane-${e.owner_id.replace(/[^a-z0-9_-]/gi, '_')}`;
    return h('section', { class: 'panel lane', 'aria-labelledby': `${id}-h` },
      h('header', { class: 'panel-head' },
        h('h2', { id: `${id}-h`, title: e.owner_name }, e.owner_name),
        h('span', { class: 'count-badge', title: 'Open tickets' }, e.ticket_count)),
      h('div', { class: 'list' }));
  }

  function buildStale(t) {
    return h('article', { class: 'card stale-card', 'data-updated': t.last_updated_ms },
      h('div', { class: 'top' }, ticketLink(t), h('p', { class: 'summary', title: t.summary }, t.summary)),
      h('div', { class: 'meta' },
        h('span', { class: 'company' }, t.company || 'No company'),
        h('span', {}, t.tech ? `Tech: ${t.tech}` : 'No tech assigned'),
        h('span', {}, t.status)),
      h('span', { class: 'badge amber', title: 'No update. Follow up with the customer.' }));
  }

  /* ---------- Live ticking (every second, no network) ---------------------------------- */
  function setTier(el, tier) {
    if (el.dataset.tier === tier) return false;
    el.classList.remove('tier-normal', 'tier-warn', 'tier-crit');
    el.classList.add(`tier-${tier}`);
    el.dataset.tier = tier;
    return true;
  }

  function tick() {
    const now = nowMs();
    const th = meta.thresholds;

    let critical = 0;
    for (const el of $('fire').children) {
      const age = now - Number(el.dataset.entered);
      const mins = age / 60000;
      const tier = mins >= th.fire_crit_minutes ? 'crit' : mins >= th.fire_warn_minutes ? 'warn' : 'normal';
      if (setTier(el, tier)) {
        const badge = el.querySelector('.tier-badge');
        badge.hidden = tier === 'normal';
        badge.className = `badge tier-badge ${tier}`;
        badge.textContent = `Over ${tier === 'crit' ? th.fire_crit_minutes : th.fire_warn_minutes} min`;
      }
      if (tier === 'crit') critical++;
      el.querySelector('.age').textContent = fmtAge(age);
      el.querySelector('.heat i').style.width = `${Math.min(100, (mins / th.fire_crit_minutes) * 100)}%`;
    }
    $('c-fire').classList.toggle('hot', critical > 0);

    for (const el of $('employees').querySelectorAll('.emp-card')) {
      el.querySelector('.since').textContent = fmtAge(now - Number(el.dataset.entered));
    }

    let breached = 0;
    for (const el of $('sla').children) {
      const left = Number(el.dataset.due) - now;
      const tier = left < 0 ? 'crit' : left < th.sla_warn_minutes * 60000 ? 'warn' : 'normal';
      setTier(el, tier);
      if (tier === 'crit') breached++;
      el.querySelector('.remain').textContent = left < 0 ? fmtOver(-left) : fmtLeft(left);
    }
    $('c-sla').classList.toggle('hot', breached > 0);

    for (const el of $('stale').children) {
      const days = Math.floor((now - Number(el.dataset.updated)) / 86400000);
      el.querySelector('.badge').textContent = `${days} ${days === 1 ? 'day' : 'days'} waiting`;
    }
  }

  /* ---------- Rendering ------------------------------------------------------------------ */
  function renderDashboard(d) {
    meta = { ...meta, ...d.meta };
    clockOffset = d.meta.server_time_ms - Date.now();
    lastSyncMs = d.meta.synced_ms;

    applyBranding(d.meta);

    const unassigned = d.unassigned || d.fire_queue || [];
    const employees = d.employees || [];
    const sig = (t) => [t.summary, t.company, t.priority, t.tech, t.status, t.url, t.screenconnect_url, t.sla_due_ms, t.sla_source];
    reconcile($('fire'), unassigned, sig, buildFire);
    reconcile($('sla'), d.sla, sig, buildSla);
    reconcile($('stale'), d.stale, sig, buildStale);

    // One column per employee: keep each column node, refresh its count and cards.
    const lanes = employees.map((e) => ({ ...e, id: e.owner_id }));
    reconcile($('employees'), lanes, (e) => [e.owner_name], buildLane);
    for (const e of lanes) {
      const lane = $('employees').querySelector(`[data-key="${CSS.escape(e.id)}"]`);
      const badge = lane.querySelector('.count-badge');
      badge.textContent = e.ticket_count;
      badge.title = `${e.ticket_count} open${e.critical_count ? `, ${e.critical_count} critical` : ''}`;
      reconcile(lane.querySelector('.list'), e.tickets, sig, buildEmpCard);
    }

    for (const [key, list] of [['fire', unassigned], ['sla', d.sla], ['stale', d.stale]]) {
      $(`c-${key}`).textContent = list.length;
      $(`e-${key}`).hidden = list.length > 0;
    }
    const days = meta.thresholds.stale_days;
    $('e-stale').textContent = `No tickets have been waiting on a customer for ${days} days or more.`;
    tick();
  }

  /* ---------- Branding: optional company name and logo in the header ------------------ */
  let brandKey = null;
  function applyBranding(m) {
    const name = (m.company_name || '').trim();
    const logo = (m.company_logo_url || '').trim();
    const key = `${name}|${logo}`;
    if (key === brandKey) return;
    brandKey = key;

    const nameEl = $('company-name');
    nameEl.textContent = name;
    nameEl.hidden = !name;
    document.title = name ? `${name} | Zero-Friction Triage` : 'Zero-Friction Triage';

    const wrap = $('logo-wrap');
    const img = $('logo');
    if (!logo) {
      wrap.hidden = true;
      img.removeAttribute('src');
      return;
    }
    img.alt = name ? `${name} logo` : 'Company logo';
    img.onload = () => { wrap.hidden = false; };
    img.onerror = () => { wrap.hidden = true; img.removeAttribute('src'); };
    img.src = logo;
  }

  function renderGaps(g) {
    $('gap-month').textContent = g.month_label;
    const s = g.stats;
    const stat = (label, value, cls = '') => h('div', {}, h('dt', {}, label), h('dd', { class: cls }, value));
    $('gap-stats').replaceChildren(
      stat('Tickets closed', s.closed_tickets),
      stat('Issue categories', s.categories),
      stat('No doc found', s.no_doc, s.no_doc ? 'bad' : ''),
      stat('Outdated', s.outdated, s.outdated ? 'warn' : ''),
      stat('Documented', s.coverage_pct === null ? 'None' : `${s.coverage_pct}%`, s.coverage_pct === null ? '' : 'good'),
    );

    const top = Math.max(1, ...g.leaderboard.map((r) => r.count));
    $('gap-rows').replaceChildren(...g.leaderboard.map((r) => {
      const note = r.status === 'outdated' && r.article_title ? `Closest article: ${r.article_title}`
        : r.examples && r.examples[0] ? `For example: ${r.examples[0]}` : '';
      return h('tr', {},
        h('td', { class: 'c-rank' }, r.rank),
        h('td', {}, h('span', { class: 'cat' }, r.category), note && h('small', { class: 'note' }, note)),
        h('td', { class: 'num' }, h('b', {}, r.count), h('div', { class: 'bar-track' }, h('i', { style: `width:${(r.count / top) * 100}%` }))),
        h('td', {}, h('span', { class: `badge ${r.status === 'no_doc' ? 'crit' : 'warn'}` }, r.status === 'no_doc' ? 'No Doc' : 'Outdated')),
        h('td', {}, r.last_updated_ms ? fmtDate(r.last_updated_ms) : 'None'),
        h('td', {}, r.link
          ? h('a', { href: r.link, target: '_blank', rel: 'noopener' }, r.link_kind === 'article' ? 'Open article' : 'Open Hudu KB')
          : 'Not configured'));
    }));
    const empty = $('e-gaps');
    empty.hidden = g.leaderboard.length > 0;
    empty.textContent = s.closed_tickets === 0
      ? 'No tickets have been closed this month yet.'
      : 'Every issue category closed this month has a current Hudu article.';
  }

  function renderStatus(dashErrors) {
    const pill = $('mode');
    const errors = dashErrors || [];
    const mock = meta.mode === 'mock';
    let text = mock ? 'MOCK DATA' : 'LIVE';
    let cls = mock ? 'pill-mock' : 'pill-live';
    let title = mock ? 'Showing generated sample data (USE_MOCK_DATA=true)' : 'Connected to live APIs';

    if (offline) {
      text = 'OFFLINE'; cls = 'pill-bad'; title = 'The dashboard server is not responding';
    } else if (errors.length) {
      const names = [...new Set(errors.map((e) => e.source))].join(', ');
      text = `${text}: ${names} error`; cls = 'pill-warn';
      title = errors.map((e) => `${e.source}: ${e.message}`).join('\n');
    }
    pill.className = `pill ${cls}`;
    pill.textContent = text;
    pill.title = title;

    $('updated').textContent = lastSyncMs ? `Updated ${new Date(lastSyncMs).toLocaleTimeString()}` : 'Not synced yet';

    const banner = $('banner');
    if (offline) {
      banner.className = 'banner bad';
      banner.textContent = `Can't reach the dashboard server. Showing the last data received${lastSyncMs ? ` at ${new Date(lastSyncMs).toLocaleTimeString()}` : ''}. Retrying every ${meta.refresh_seconds} seconds.`;
      banner.hidden = false;
    } else if (errors.length) {
      banner.className = 'banner';
      banner.textContent = `${errors.map((e) => `${e.source} (${e.panel}): ${e.message}`).join('  ')} Showing the last good data.`;
      banner.hidden = false;
    } else {
      banner.hidden = true;
    }
  }

  /* ---------- Polling ---------------------------------------------------------------------- */
  async function getJSON(url) {
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 15000);
    try {
      const resp = await fetch(url, { signal: ctl.signal, cache: 'no-store' });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      return await resp.json();
    } finally {
      clearTimeout(timer);
    }
  }

  async function load(force = false) {
    if (inflight) return;
    inflight = true;
    lastPollStart = Date.now();
    $('refresh').disabled = true;
    const q = force ? '?force=true' : '';

    const [dash, gaps] = await Promise.allSettled([
      getJSON(`/api/dashboard${q}`), getJSON(`/api/knowledge-gaps${q}`),
    ]);

    let errors = [];
    if (dash.status === 'fulfilled') {
      offline = false;
      renderDashboard(dash.value);
      errors = dash.value.meta.errors;
    } else {
      offline = true;
    }
    if (gaps.status === 'fulfilled') {
      renderGaps(gaps.value);
      const seen = new Set(errors.map((e) => `${e.source}|${e.message}`));
      errors = errors.concat(gaps.value.meta.errors.filter((e) => !seen.has(`${e.source}|${e.message}`)));
    }
    renderStatus(errors);

    inflight = false;
    $('refresh').disabled = false;
  }

  function driveProgress() {
    const interval = meta.refresh_seconds * 1000;
    const done = Math.min(1, (Date.now() - lastPollStart) / interval);
    $('bar').style.width = `${done * 100}%`;
    if (done >= 1 && !inflight) load();
  }

  /* ---------- Views --------------------------------------------------------------------------- */
  function setView(view, updateHash) {
    if (!VIEWS.includes(view)) view = 'wallboard';
    if (view === 'split' && !WIDE_QUERY.matches) view = 'wallboard';
    $('app').dataset.view = view;
    for (const tab of document.querySelectorAll('.views button')) {
      tab.setAttribute('aria-selected', String(tab.dataset.view === view));
    }
    if (updateHash) history.replaceState(null, '', `#${view}`);
  }

  for (const tab of document.querySelectorAll('.views button')) {
    tab.addEventListener('click', () => setView(tab.dataset.view, true));
  }
  window.addEventListener('hashchange', () => setView(location.hash.slice(1), false));
  WIDE_QUERY.addEventListener('change', () => setView($('app').dataset.view, false));
  $('refresh').addEventListener('click', () => load(true));

  /* ---------- Start ------------------------------------------------------------------------------ */
  setView(location.hash.slice(1), false);
  load();
  setInterval(tick, 1000);
  setInterval(driveProgress, 250);
})();
