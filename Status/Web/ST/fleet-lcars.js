// fleet-lcars.js - layout, live data and the lower panels shared by msd.html (the ship)
// and stellar.html (the star map). Created 2027-01-02.
//
// Data comes from the address that served the page, as in tiles-ipad.html, so the same
// file works on fleet and fleet-bkp. ?api=http://amsterdamdesktop:5010 reads another checker.

// ── LAYOUT: edit here when a machine is added or moves ─────────────
// name: short label. site: a key of SITES. room: a key of ROOMS in msd.html.
// show: which reading to put on the display (see reading() below).
// A machine missing from this list still appears in the details list as "Uncharted".
const SITES = {
  home: 'Amsterdam', spui: 'Spui', gc: 'Gran Canaria', pa: 'Pennsylvania', bekah: 'Philadelphia',
};
const LAYOUT = {
  'fleetdev':                { name: 'FleetDev',       site: 'home',  room: 'bridge',   show: 'services' },
  'mathes-mac-mini':         { name: 'Plex AMS',       site: 'home',  room: 'holo1',    show: 'plex' },
  'macminigc':               { name: 'Plex GC Mini',   site: 'home',  room: 'holo2',    show: 'plex' },  // to 'gc' once it is installed there
  'surface3-gc':             { name: 'Plex GC',        site: 'gc',    room: 'holo3',    show: 'plex' },
  'remotews':                { name: 'Plex Bekah',     site: 'bekah', room: 'holo4',    show: 'plex' },
  'workbenchunix':           { name: 'Workbench',      site: 'home',  room: 'lab1',     show: 'photos' },
  'chatworkhorseunix':       { name: 'CWH Unix',       site: 'home',  room: 'lab2',     show: 'photos' },
  'spuiraspberry':           { name: 'pi400',          site: 'spui',  room: 'sensors',  show: 'services' },
  'amsterdamdesktop':        { name: 'Amsterdam',      site: 'home',  room: 'ops',      show: 'services' },
  'chatworkhorse':           { name: 'ChatWorkhorse',  site: 'home',  room: 'eng1',     show: 'gpu' },
  'imagebeast':              { name: 'ImageBeast',     site: 'home',  room: 'eng2',     show: 'gpu' },
  '192.168.178.123':         { name: 'FleetNAS',       site: 'home',  room: 'cargo1',   show: 'storage' },
  '9046unix':                { name: '9046unix',       site: 'pa',    room: 'cargo2',   show: 'storage' },
  'travelbeast':             { name: 'TravelBeast',    site: 'home',  room: 'shuttle1', show: 'cpu' },
  'denniss-macbook-air':     { name: 'MacBook Prime',  site: 'home',  room: 'shuttle2', show: 'cpu' },
  'denniss-2nd-macbook-air': { name: 'MacBook Air 2',  site: 'spui',  room: 'shuttle3', show: 'cpu' },
};

const REFRESH_MS = 30 * 1000;
const STALE_S    = 360;              // same as tiles.html
const API = (new URLSearchParams(location.search).get('api') || '').replace(/\/$/, '');

const fleet = { data: null, log: [], error: null, selected: null, describe: () => '', draw: () => {} };
const $   = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// ── STATUS ─────────────────────────────────────────────────────────
const machines   = () => fleet.data?.machines || [];
const hostOf     = m => m.machine.tailscale_name;
const place      = m => LAYOUT[hostOf(m)] || { name: m.machine.display_name, site: null, room: null, show: 'cpu' };
const svcStatus  = s => s.tailscale_check?.status || 'unknown';
const failing    = m => m.services.filter(s => svcStatus(s) !== 'up' || s.public_check?.status === 'down');
// Marked with `fleet-status -offline HOST`. Only matters while the machine is down.
const isPlanned  = m => !!m.host.marked_offline && m.host.status !== 'up';
// planned | down (host or a primary service, as on the tiles) | warn (secondary or public) | ok
function status(m) {
  if (isPlanned(m)) return 'planned';
  if (m.host.status !== 'up' || m.services.some(s => s.priority === 'P' && svcStatus(s) !== 'up')) return 'down';
  return failing(m).length ? 'warn' : 'ok';
}

// ── READINGS ───────────────────────────────────────────────────────
const level = pct => pct >= 90 ? 'down' : pct >= 75 ? 'warn' : '';
const disks = m => (m.machine_info?.disks || []).filter(d => d.total_gb > 0)
  .map(d => ({ name: d.drive, total: d.total_gb, pct: Math.round(100 * d.used_gb / d.total_gb) }));
function meters(m) {
  const i = m.machine_info;
  if (!i || m.host.status !== 'up') return [];
  const ram = i.ram_free_pct != null ? 100 - i.ram_free_pct : i.ram_total_gb ? 100 * i.ram_used_gb / i.ram_total_gb : null;
  const fullest = disks(m).sort((a, b) => b.pct - a.pct)[0];
  return [['CPU', i.cpu_percent], ['Memory', ram], [fullest ? `Disk ${fullest.name}` : 'Disk', fullest?.pct]]
    .filter(([, v]) => v != null).map(([label, v]) => ({ label, pct: Math.round(v) }));
}
function reading(m) {
  const st = status(m), all = m.services.map(s => s.tailscale_check?.detail || '').join('\n');
  if (st === 'planned') return 'Away (planned)';
  if (m.host.status !== 'up') return 'No contact';
  if (failing(m).length) return failing(m).map(s => s.name + (svcStatus(s) !== 'up' ? ' down' : ' link down')).join(', ');
  const show = place(m).show;
  if (show === 'gpu') {
    const v = all.match(/VRAM:\s*([\d.]+)GB\s*\/\s*([\d.]+)GB/);
    if (v) return `GPU ${Math.round(v[1])} of ${Math.round(v[2])} GB`;
  }
  if (show === 'plex') {
    const n = +(all.match(/(\d+)\s+active\s+stream/i)?.[1] || 0);
    return n ? `${n} playing` : 'Plex idle';
  }
  if (show === 'photos' && m.machine_info?.immich_photos) return `${m.machine_info.immich_photos.toLocaleString('en')} photos`;
  if (show === 'storage') {
    const big = disks(m).sort((a, b) => b.total - a.total)[0];
    if (big) return `${big.pct}% of ${(big.total / 1000).toFixed(1)} TB`;
  }
  if (show === 'services') return `${m.services.length} services up`;
  return m.machine_info?.cpu_percent != null ? `CPU ${Math.round(m.machine_info.cpu_percent)}%` : 'Online';
}

// ── LOWER PANELS ───────────────────────────────────────────────────
function drawDetail() {
  const list = machines(); if (!list.length) return;
  const rank = { down: 0, warn: 1, ok: 2, planned: 3 };
  const m = list.find(x => hostOf(x) === fleet.selected)
    || [...list].sort((a, b) => rank[status(a)] - rank[status(b)])[0];
  const st = status(m), ping = m.host.status === 'up' ? `, ping ${m.host.response_time_ms} ms` : '';
  const word = { ok: 'Online', warn: 'Online, with a fault', down: m.host.status === 'up' ? 'Service down' : 'No contact', planned: 'Offline (planned)' }[st];
  const svc = m.services.map(s => {
    const c = isPlanned(m) ? 'planned' : svcStatus(s) !== 'up' ? (s.priority === 'P' ? 'down' : 'warn') : s.public_check?.status === 'down' ? 'warn' : '';
    const ms = s.tailscale_check?.response_time_ms;
    const txt = c === 'planned' ? '' : svcStatus(s) !== 'up' ? svcStatus(s) : s.public_check?.status === 'down' ? 'public link down' : ms != null ? `${ms} ms` : 'up';
    return `<div class="row"><span><i class="${c}"></i>${esc(s.name)}</span><span>${esc(txt)}</span></div>`;
  }).join('');
  const bars = meters(m).map(x => `<div class="row"><span style="width:38%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(x.label)}</span><div class="meter"><div class="${x.label === 'CPU' ? '' : level(x.pct)}" style="width:${Math.min(100, x.pct)}%"></div></div><span>${x.pct}%</span></div>`).join('');
  const marked = m.host.marked_offline && m.host.status === 'up' ? '<div class="row">Still marked offline: run fleet-status -online</div>' : '';
  $('detail').innerHTML = `<h2>${esc(m.machine.display_name)}</h2>
    <p class="where">${esc(fleet.describe(m))}. ${word}${ping}.</p>
    <div class="cols"><div>${svc}</div><div>${bars}${marked}</div></div>`;
}
function drawLog() {
  const when = t => new Date(t).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  const rows = [...fleet.log].reverse().slice(0, 30).map(e => {
    const who = LAYOUT[e.host]?.name || e.host, what = e.service ? `, ${e.service}` : '';
    const txt = e.event === 'missing' ? 'expected nightly pause did not happen' : e.to === 'up' ? 'restored' : e.to === 'down' ? 'lost' : `now ${e.to}`;
    return `<li><time>${esc(when(e.ts))}</time><span>${esc(who + what)} <span class="${e.to === 'up' ? 'up' : e.to === 'down' ? 'down' : ''}">${esc(txt)}</span></span></li>`;
  }).join('');
  $('log').innerHTML = `<h2>Ship's log</h2><ol>${rows || '<li>No entries yet.</li>'}</ol>`;
}
function setCount(id, up, total) {
  $(id).querySelector('b').textContent = `${up}/${total}`;
  $(id).classList.toggle('bad', up < total);
}
// Runs every second. A checker that stops leaves everything frozen green, so old data dims the display.
function tick() {
  const d = fleet.data, c = $('condition');
  const age = d ? Math.max(0, Math.floor((Date.now() - new Date(d.meta.timestamp_utc)) / 1000)) : null;
  const stale = age !== null && age >= STALE_S;
  document.body.classList.toggle('stale', stale);
  $('source').classList.toggle('bad', stale || !!fleet.error);
  $('source').innerHTML = `<b>${age === null ? '-' : age < 600 ? age + ' s' : Math.round(age / 60) + ' min'}</b>${esc(fleet.error || (stale ? 'Old data' : 'since last scan'))}`;
  const all = machines().map(status);
  const worst = all.includes('down') ? 'down' : all.includes('warn') ? 'warn' : d ? 'ok' : '';
  c.className = stale ? 'warn' : worst;
  c.innerHTML = `<b>${stale ? 'No signal' : { down: 'Red alert', warn: 'Yellow alert', ok: 'Condition green' }[worst] || 'Scanning'}</b>` +
    (all.includes('planned') ? `${all.filter(s => s === 'planned').length} away, planned` : '');
}
function drawAll() {
  if (!fleet.data) return;
  const s = fleet.data.summary;
  setCount('c-hosts', s.machines_up, s.machines_total);
  setCount('c-svc', s.services_up, s.services_total);
  setCount('c-pub', s.public_endpoints_up, s.public_endpoints_total);
  const focus = document.activeElement?.closest?.('[data-host]')?.dataset.host;
  fleet.draw(); drawDetail(); drawLog(); tick();
  if (focus) document.querySelector(`[data-host="${CSS.escape(focus)}"]`)?.focus();
}

// ── DATA ───────────────────────────────────────────────────────────
async function get(path) {
  const r = await fetch(API + path, { cache: 'no-store', signal: AbortSignal.timeout(10000) });
  if (!r.ok) throw new Error(`HTTP ${r.status}`);
  return r.json();
}
async function refresh() {
  try {
    const [d, log] = await Promise.all([get('/api/status'), get('/api/transitions?limit=30').catch(() => null)]);
    if (!d.summary) throw new Error('unexpected data');
    fleet.data = d; fleet.error = null; if (Array.isArray(log)) fleet.log = log;
    drawAll();
  } catch (e) {
    // An expired Cloudflare login also lands here: reloading the page logs in again.
    console.warn(e); fleet.error = 'No reply, reload'; tick();
  }
  setTimeout(refresh, REFRESH_MS);
}
function start({ draw, describe, page }) {
  Object.assign(fleet, { draw, describe });
  const bkp = location.hostname.startsWith('fleet-bkp');
  $('other').href = `https://fleet${bkp ? '' : '-bkp'}.ldmathes.cc/ST/${page}`;
  $('other').textContent = bkp ? 'Main' : 'Backup';
  const pick = e => { const n = e.target.closest('[data-host]'); if (n) { fleet.selected = n.dataset.host; drawAll(); } };
  $('view').addEventListener('click', pick);
  $('view').addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(e); } });
  setInterval(tick, 1000); refresh();
}
