// Copyright (c) 2026 LindeCode S.A.S. y sus autores. SPDX-License-Identifier: MIT
// LindeCode MD Reader — Navegación multi-proyecto con índice al vuelo, búsqueda y tema.
import { renderMarkdown } from './markdown.js';

const THEME_KEY = 'lindecode-md-reader-scheme';
const CSRF_HEADER = { 'X-Requested-With': 'LindeCode-MD-Reader' };
const shell = document.getElementById('lc-shell');
const view = document.getElementById('lc-view');
const projectSelect = document.getElementById('project-select');
const sidebarNav = document.getElementById('lc-sidebar-nav');
const activeRootsList = document.getElementById('active-roots-list');
const pickRootBtn = document.getElementById('pick-root-btn');
const addRootBtn = document.getElementById('add-root-btn');
const headerPickRootBtn = document.getElementById('header-pick-root');
const tocAside = document.getElementById('lc-toc-aside');
const tocNav = document.getElementById('lc-toc-nav');
const searchDialog = document.getElementById('search-dialog');
const searchInput = document.getElementById('search-input');
const searchResults = document.getElementById('search-results');
const backdrop = document.getElementById('lc-backdrop');
const menuToggle = document.getElementById('menu-toggle');

let projects = [];
let activeRoots = [];
let canPickNative = true;
let isPickingRoot = false;
let currentProjectId = null;
const contentCache = new Map();

function applyTheme() {
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (!meta) return;
  try {
    const saved = localStorage.getItem(THEME_KEY);
    meta.content = saved === 'light' || saved === 'dark' ? saved : 'light dark';
  } catch { meta.content = 'light dark'; }
}

document.getElementById('theme-toggle')?.addEventListener('click', () => {
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (!meta) return;
  const sysDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  const curr = meta.content === 'dark' ? 'dark' : meta.content === 'light' ? 'light' : (sysDark ? 'dark' : 'light');
  const next = curr === 'dark' ? 'light' : 'dark';
  meta.content = next;
  try { localStorage.setItem(THEME_KEY, next); } catch { /* ignore */ }
});

function setMobileNav(open) {
  shell.classList.toggle('nav-open', open);
  menuToggle?.setAttribute('aria-expanded', String(open));
  backdrop.hidden = !open;
}
menuToggle?.addEventListener('click', () => setMobileNav(!shell.classList.contains('nav-open')));
backdrop?.addEventListener('click', () => setMobileNav(false));

function findProject(id) {
  return projects.find((p) => p.id === id) || projects[0] || null;
}

async function fetchRoots() {
  try {
    const res = await fetch('/api/roots');
    if (!res.ok) return;
    const data = await res.json();
    activeRoots = data.roots || [];
    canPickNative = data.canPickNative !== false;
    renderActiveRoots();
  } catch { /* ignore */ }
}

function setPickingState(busy) {
  isPickingRoot = busy;
  for (const btn of [pickRootBtn, addRootBtn, headerPickRootBtn]) {
    if (btn) btn.disabled = busy;
  }
}

function renderActiveRoots() {
  if (!activeRootsList) return;
  activeRootsList.replaceChildren();
  if (!activeRoots.length) {
    const empty = document.createElement('div');
    empty.className = 'lc-root-chip';
    empty.textContent = 'Sin carpeta seleccionada';
    activeRootsList.append(empty);
    return;
  }
  for (const rootPath of activeRoots) {
    const chip = document.createElement('div');
    chip.className = 'lc-root-chip';
    const pathEl = document.createElement('span');
    pathEl.className = 'lc-root-chip-path';
    pathEl.textContent = rootPath;
    pathEl.title = rootPath;
    chip.append(pathEl);
    if (activeRoots.length > 1) {
      const rm = document.createElement('button');
      rm.type = 'button';
      rm.className = 'lc-root-remove';
      rm.textContent = '×';
      rm.title = `Quitar ${rootPath}`;
      rm.setAttribute('aria-label', `Quitar ${rootPath}`);
      rm.addEventListener('click', () => removeRoot(rootPath));
      chip.append(rm);
    }
    activeRootsList.append(chip);
  }
}

async function pickRoot(mode = 'replace') {
  if (isPickingRoot) return;
  if (!canPickNative) {
    const entered = window.prompt('Ruta completa de la carpeta de proyectos:', activeRoots[0] || '');
    if (!entered || !entered.trim()) return;
    const nextRoots = mode === 'add' ? [...activeRoots, entered.trim()] : [entered.trim()];
    await updateRoots(nextRoots);
    return;
  }
  setPickingState(true);
  try {
    const res = await fetch('/api/roots/pick', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...CSRF_HEADER },
      body: JSON.stringify({ mode }),
    });
    if (!res.ok) return;
    const data = await res.json();
    if (data.cancelled) return;
    activeRoots = data.roots || activeRoots;
    projects = (data.index && data.index.projects) || [];
    currentProjectId = projects[0]?.id || null;
    contentCache.clear();
    renderActiveRoots();
    renderProjectSelector();
    if (window.location.hash && window.location.hash !== '#/') {
      window.location.hash = '#/';
    } else {
      handleRoute();
    }
  } finally {
    setPickingState(false);
  }
}

async function updateRoots(nextRoots) {
  setPickingState(true);
  try {
    const res = await fetch('/api/roots', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...CSRF_HEADER },
      body: JSON.stringify({ roots: nextRoots }),
    });
    if (!res.ok) return;
    const data = await res.json();
    activeRoots = data.roots || activeRoots;
    projects = (data.index && data.index.projects) || [];
    currentProjectId = projects[0]?.id || null;
    contentCache.clear();
    renderActiveRoots();
    renderProjectSelector();
    if (window.location.hash && window.location.hash !== '#/') {
      window.location.hash = '#/';
    } else {
      handleRoute();
    }
  } finally {
    setPickingState(false);
  }
}

async function removeRoot(rootToRemove) {
  const remaining = activeRoots.filter((r) => r !== rootToRemove);
  if (!remaining.length) return;
  await updateRoots(remaining);
}

async function fetchIndex() {
  const res = await fetch('/api/index');
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const data = await res.json();
  projects = data.projects || [];
  contentCache.clear();
  renderProjectSelector();
}

function renderProjectSelector() {
  projectSelect.replaceChildren();
  for (const p of projects) {
    const opt = document.createElement('option');
    opt.value = p.id;
    opt.textContent = `${p.name} (${p.count})`;
    projectSelect.append(opt);
  }
  if (projects.length && (!currentProjectId || !projects.some((p) => p.id === currentProjectId))) {
    currentProjectId = projects[0].id;
  }
  if (currentProjectId) projectSelect.value = currentProjectId;
  renderSidebar(null);
}

function renderSidebar(activePath) {
  sidebarNav.replaceChildren();
  const project = findProject(currentProjectId);
  if (!project) return;

  // Resumen compacto del proyecto en la barra lateral con enlace al tablero de avance
  const summary = project.summary || {};
  const totalTasks = (summary.tasksDone || 0) + (summary.tasksPending || 0);
  const sideCard = document.createElement('a');
  sideCard.className = 'lc-side-summary' + (activePath === '__summary__' ? ' is-active' : '');
  sideCard.href = `#/project/${encodeURIComponent(project.id)}`;
  sideCard.addEventListener('click', () => setMobileNav(false));
  const top = document.createElement('div');
  top.className = 'lc-side-summary-top';
  const lbl = document.createElement('span');
  lbl.textContent = 'Resumen y avance';
  const pct = document.createElement('span');
  pct.textContent = totalTasks > 0 ? `${summary.progressPct}%` : `${project.count} docs`;
  top.append(lbl, pct);
  sideCard.append(top);
  if (totalTasks > 0) {
    const bar = document.createElement('progress');
    bar.className = 'lc-progress'; bar.max = 100; bar.value = summary.progressPct;
    sideCard.append(bar);
  }
  const meta = document.createElement('div');
  meta.className = 'lc-side-summary-meta';
  const parts = [];
  if (totalTasks > 0) parts.push(`${summary.tasksDone}/${totalTasks} · ${summary.tasksPending} pend.`);
  if (summary.openFindings > 0) parts.push(`${summary.openFindings} hallazgos`);
  meta.textContent = parts.length ? parts.join(' · ') : 'Ver tablero del proyecto →';
  sideCard.append(meta);
  sidebarNav.append(sideCard);

  const byGroup = new Map();
  for (const doc of project.docs) {
    if (!byGroup.has(doc.group)) byGroup.set(doc.group, []);
    byGroup.get(doc.group).push(doc);
  }
  for (const [group, docs] of byGroup) {
    const wrap = document.createElement('div');
    wrap.className = 'lc-nav-group';
    const title = document.createElement('p');
    title.className = 'lc-nav-group-title';
    title.textContent = group;
    const ul = document.createElement('ul');
    ul.className = 'lc-nav-list';
    for (const doc of docs) {
      const a = document.createElement('a');
      a.className = 'lc-nav-link' + (doc.path === activePath ? ' is-active' : '');
      a.href = `#/project/${encodeURIComponent(project.id)}/doc/${encodeURIComponent(doc.path)}`;
      const label = document.createElement('span');
      label.textContent = doc.title;
      a.append(label);
      if (doc.tasksPending > 0) {
        const pill = document.createElement('span');
        pill.className = 'lc-nav-pill';
        pill.textContent = `${doc.tasksPending}`;
        pill.title = `${doc.tasksPending} pendientes`;
        a.append(pill);
      }
      a.addEventListener('click', () => setMobileNav(false));
      const li = document.createElement('li');
      li.append(a);
      ul.append(li);
    }
    wrap.append(title, ul);
    sidebarNav.append(wrap);
  }
}

async function loadDoc(projectId, path) {
  const key = `${projectId}::${path}`;
  if (contentCache.has(key)) return contentCache.get(key);
  const res = await fetch(`/api/doc?project=${encodeURIComponent(projectId)}&path=${encodeURIComponent(path)}`);
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const text = await res.text();
  contentCache.set(key, text);
  return text;
}

function renderHome() {
  shell.classList.add('is-home');
  tocAside.hidden = true;
  document.title = 'LindeCode MD Reader';
  renderSidebar(null);

  const hero = document.createElement('section');
  hero.className = 'lc-hero';
  const eyebrow = document.createElement('p');
  eyebrow.className = 'lc-hero-eyebrow';
  eyebrow.textContent = 'LindeCode · Documentación viva';
  const h1 = document.createElement('h1');
  h1.textContent = 'Explorador de proyectos Markdown';
  const p = document.createElement('p');
  p.textContent = 'Índice generado al vuelo desde los proyectos autorizados. Selecciona un proyecto o presiona Ctrl+K para buscar.';
  hero.append(eyebrow, h1, p);

  if (!projects.length) {
    const empty = document.createElement('section');
    empty.className = 'lc-empty-state';
    const eh2 = document.createElement('h2');
    eh2.textContent = 'No se encontraron archivos Markdown (.md) en la carpeta actual';
    const ep = document.createElement('p');
    ep.textContent = activeRoots.length
      ? `Carpeta actual: ${activeRoots.join(', ')}. Elige otra carpeta que contenga tus proyectos.`
      : 'Selecciona una carpeta raíz para explorar su documentación Markdown.';
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'lc-btn-primary';
    btn.textContent = 'Seleccionar carpeta de proyectos…';
    btn.addEventListener('click', () => pickRoot('replace'));
    empty.append(eh2, ep, btn);
    view.replaceChildren(hero, empty);
    return;
  }

  // Resumen global de avance, pendientes y hallazgos abiertos con enlaces directos
  let totalDocs = 0;
  let totalDone = 0;
  let totalPending = 0;
  let totalOpenFindings = 0;
  const topPending = [];
  for (const proj of projects) {
    totalDocs += proj.count || 0;
    const s = proj.summary || {};
    totalDone += s.tasksDone || 0;
    totalPending += s.tasksPending || 0;
    totalOpenFindings += s.openFindings || 0;
    for (const pf of s.pendingFiles || []) {
      topPending.push({ projectId: proj.id, projectName: proj.name, ...pf });
    }
  }
  topPending.sort((a, b) => b.pending - a.pending || a.projectName.localeCompare(b.projectName));

  const overview = document.createElement('section');
  overview.className = 'lc-overview';
  overview.setAttribute('aria-label', 'Resumen global de proyectos');

  const makeStat = (label, value, sub, pct = null) => {
    const box = document.createElement('div');
    box.className = 'lc-stat';
    const l = document.createElement('span'); l.className = 'lc-stat-label'; l.textContent = label;
    const v = document.createElement('span'); v.className = 'lc-stat-value'; v.textContent = value;
    const s = document.createElement('span'); s.className = 'lc-stat-sub'; s.textContent = sub;
    box.append(l, v);
    if (pct !== null) {
      const bar = document.createElement('progress');
      bar.className = 'lc-progress'; bar.max = 100; bar.value = pct;
      bar.setAttribute('aria-label', `Avance global ${pct}%`);
      box.append(bar);
    }
    box.append(s);
    return box;
  };

  const globalTotal = totalDone + totalPending;
  const globalPct = globalTotal > 0 ? Math.round((totalDone / globalTotal) * 100) : 0;
  overview.append(
    makeStat('Proyectos', String(projects.length), `${totalDocs} documentos Markdown`),
    makeStat('Avance global', globalTotal > 0 ? `${globalPct}%` : '—', `${totalDone} hechas · ${totalPending} pendientes`, globalTotal > 0 ? globalPct : null),
    makeStat('Pendientes', String(totalPending), `${topPending.length} archivos con tareas abiertas`),
    makeStat('Hallazgos abiertos', String(totalOpenFindings), totalOpenFindings > 0 ? 'Revisar docs de seguridad' : 'Sin hallazgos abiertos'),
  );

  let quickSection = null;
  if (topPending.length) {
    quickSection = document.createElement('section');
    quickSection.className = 'lc-quick-pending';
    const qHead = document.createElement('div');
    qHead.className = 'lc-quick-head';
    const qTitle = document.createElement('h2');
    qTitle.textContent = 'Pendientes por proyecto (acceso directo)';
    const qSub = document.createElement('span');
    qSub.className = 'lc-card-badge';
    qSub.textContent = `Top ${Math.min(topPending.length, 8)}`;
    qHead.append(qTitle, qSub);

    const wrap = document.createElement('div');
    wrap.className = 'lc-table-wrap';
    const table = document.createElement('table');
    table.className = 'lc-quick-table';
    const thead = document.createElement('thead');
    const htr = document.createElement('tr');
    for (const col of ['Proyecto', 'Documento', 'Avance', 'Pendientes']) {
      const th = document.createElement('th'); th.textContent = col; htr.append(th);
    }
    thead.append(htr);
    const tbody = document.createElement('tbody');
    for (const item of topPending.slice(0, 8)) {
      const tr = document.createElement('tr');
      const tdProj = document.createElement('td'); tdProj.textContent = item.projectName;
      const tdDoc = document.createElement('td');
      const a = document.createElement('a');
      a.href = `#/project/${encodeURIComponent(item.projectId)}/doc/${encodeURIComponent(item.path)}`;
      a.textContent = item.title;
      tdDoc.append(a);
      const tdProg = document.createElement('td');
      const tot = item.done + item.pending;
      tdProg.textContent = `${item.done}/${tot} (${Math.round((item.done / tot) * 100)}%)`;
      const tdPend = document.createElement('td');
      const pill = document.createElement('span');
      pill.className = 'lc-nav-pill';
      pill.textContent = `${item.pending} pend.`;
      tdPend.append(pill);
      tr.append(tdProj, tdDoc, tdProg, tdPend);
      tbody.append(tr);
    }
    table.append(thead, tbody);
    wrap.append(table);
    quickSection.append(qHead, wrap);
  }

  const CAT_LABELS = { plan: 'Planes', req: 'REQ', decision: 'Decisiones', process: 'Procesos', finding: 'Hallazgos' };
  const grid = document.createElement('section');
  grid.className = 'lc-grid';
  for (const proj of projects) {
    const first = proj.docs.find((d) => d.path.toLowerCase() === 'readme.md') || proj.docs[0];
    const summary = proj.summary || {};
    const card = document.createElement('article');
    card.className = 'lc-card';

    const head = document.createElement('div');
    head.className = 'lc-card-head';
    const badge = document.createElement('span');
    badge.className = 'lc-card-badge';
    badge.textContent = `${proj.count} docs`;
    head.append(badge);

    if (summary.openFindings > 0) {
      const fb = document.createElement('span');
      fb.className = 'lc-card-badge lc-card-badge-warn';
      fb.textContent = `${summary.openFindings} hallazgos abiertos`;
      head.append(fb);
    }

    const titleLink = document.createElement('a');
    titleLink.className = 'lc-card-title';
    titleLink.href = `#/project/${encodeURIComponent(proj.id)}`;
    const h2 = document.createElement('h2');
    h2.textContent = proj.name;
    titleLink.append(h2);

    card.append(head, titleLink);

    const totalTasks = (summary.tasksDone || 0) + (summary.tasksPending || 0);
    if (totalTasks > 0) {
      const wrap = document.createElement('div');
      wrap.className = 'lc-progress-wrap';
      const lbl = document.createElement('div');
      lbl.className = 'lc-progress-label';
      const left = document.createElement('span');
      left.textContent = `Avance: ${summary.tasksDone}/${totalTasks} (${summary.progressPct}%)`;
      const right = document.createElement('span');
      right.textContent = `${summary.tasksPending} pendientes`;
      lbl.append(left, right);
      const progress = document.createElement('progress');
      progress.className = 'lc-progress';
      progress.max = 100;
      progress.value = summary.progressPct;
      progress.setAttribute('aria-label', `Avance ${summary.progressPct}%`);
      wrap.append(lbl, progress);
      card.append(wrap);
    } else {
      const desc = document.createElement('p');
      desc.textContent = `Inicio: ${first.title}`;
      card.append(desc);
    }

    const cats = summary.categories || {};
    const catKeys = Object.keys(cats);
    if (catKeys.length) {
      const row = document.createElement('div');
      row.className = 'lc-chip-row';
      for (const k of catKeys) {
        const chip = document.createElement('span');
        chip.className = 'lc-chip';
        chip.textContent = `${CAT_LABELS[k] || k}: ${cats[k]}`;
        row.append(chip);
      }
      card.append(row);
    }

    const pendingFiles = summary.pendingFiles || [];
    if (pendingFiles.length) {
      const ul = document.createElement('ul');
      ul.className = 'lc-pending-list';
      for (const pf of pendingFiles.slice(0, 3)) {
        const li = document.createElement('li');
        const a = document.createElement('a');
        a.href = `#/project/${encodeURIComponent(proj.id)}/doc/${encodeURIComponent(pf.path)}`;
        const nameSpan = document.createElement('span');
        nameSpan.textContent = pf.title;
        const countSpan = document.createElement('span');
        countSpan.textContent = `${pf.pending} pend.`;
        a.append(nameSpan, countSpan);
        li.append(a);
        ul.append(li);
      }
      card.append(ul);
    }

    grid.append(card);
  }
  const sections = [hero, overview];
  if (quickSection) sections.push(quickSection);
  sections.push(grid);
  view.replaceChildren(...sections);
}

function renderProjectDashboard(projectId) {
  const project = findProject(projectId);
  if (!project) { renderHome(); return; }
  currentProjectId = project.id;
  projectSelect.value = project.id;
  renderSidebar('__summary__');
  shell.classList.add('is-home');
  tocAside.hidden = true;
  document.title = `${project.name} · Avance — LindeCode MD Reader`;

  const s = project.summary || {};
  const totalTasks = (s.tasksDone || 0) + (s.tasksPending || 0);
  const CAT_LABELS = { plan: 'Planes', req: 'REQ', decision: 'Decisiones', process: 'Procesos', finding: 'Hallazgos' };

  const crumb = document.createElement('div');
  crumb.className = 'lc-breadcrumb';
  const home = document.createElement('a'); home.href = '#/'; home.textContent = 'Proyectos';
  crumb.append(home, document.createTextNode(` / ${project.name}`));

  const hero = document.createElement('section');
  hero.className = 'lc-hero';
  const eyebrow = document.createElement('p');
  eyebrow.className = 'lc-hero-eyebrow';
  eyebrow.textContent = 'Tablero de avance del proyecto';
  const h1 = document.createElement('h1');
  h1.textContent = project.name;
  const p = document.createElement('p');
  p.textContent = `${project.count} documentos Markdown indexados al vuelo.`;
  hero.append(eyebrow, h1, p);

  const overview = document.createElement('section');
  overview.className = 'lc-overview';
  const makeStat = (label, value, sub, pct = null) => {
    const box = document.createElement('div'); box.className = 'lc-stat';
    const l = document.createElement('span'); l.className = 'lc-stat-label'; l.textContent = label;
    const v = document.createElement('span'); v.className = 'lc-stat-value'; v.textContent = value;
    const subEl = document.createElement('span'); subEl.className = 'lc-stat-sub'; subEl.textContent = sub;
    box.append(l, v);
    if (pct !== null) {
      const bar = document.createElement('progress');
      bar.className = 'lc-progress'; bar.max = 100; bar.value = pct;
      box.append(bar);
    }
    box.append(subEl);
    return box;
  };
  overview.append(
    makeStat('Avance', totalTasks > 0 ? `${s.progressPct}%` : '—', totalTasks > 0 ? `${s.tasksDone} hechas de ${totalTasks}` : 'Sin checklists detectados', totalTasks > 0 ? s.progressPct : null),
    makeStat('Pendientes', String(s.tasksPending || 0), `${project.docs.filter((d) => d.tasksPending > 0).length} archivos con tareas abiertas`),
    makeStat('Hallazgos abiertos', String(s.openFindings || 0), s.inProgressFindings ? `${s.inProgressFindings} en curso` : 'En documentos de seguridad'),
    makeStat('Documentos', String(project.count), Object.entries(s.categories || {}).map(([k, v]) => `${CAT_LABELS[k] || k}: ${v}`).join(' · ') || 'Generales'),
  );

  const sections = [crumb, hero, overview];

  const allPending = project.docs.filter((d) => d.tasksPending > 0).sort((a, b) => b.tasksPending - a.tasksPending);
  if (allPending.length) {
    const sec = document.createElement('section');
    sec.className = 'lc-quick-pending';
    const head = document.createElement('div'); head.className = 'lc-quick-head';
    const title = document.createElement('h2'); title.textContent = 'Documentos con pendientes';
    const badge = document.createElement('span'); badge.className = 'lc-card-badge'; badge.textContent = `${allPending.length} archivos`;
    head.append(title, badge);
    const wrap = document.createElement('div'); wrap.className = 'lc-table-wrap';
    const table = document.createElement('table'); table.className = 'lc-quick-table';
    const thead = document.createElement('thead');
    const htr = document.createElement('tr');
    for (const c of ['Documento', 'Ruta', 'Avance', 'Pendientes']) {
      const th = document.createElement('th'); th.textContent = c; htr.append(th);
    }
    thead.append(htr);
    const tbody = document.createElement('tbody');
    for (const doc of allPending) {
      const tr = document.createElement('tr');
      const tdTitle = document.createElement('td');
      const a = document.createElement('a');
      a.href = `#/project/${encodeURIComponent(project.id)}/doc/${encodeURIComponent(doc.path)}`;
      a.textContent = doc.title;
      tdTitle.append(a);
      const tdPath = document.createElement('td'); tdPath.textContent = doc.path;
      const tot = doc.tasksDone + doc.tasksPending;
      const tdProg = document.createElement('td'); tdProg.textContent = `${doc.tasksDone}/${tot} (${Math.round((doc.tasksDone / tot) * 100)}%)`;
      const tdPend = document.createElement('td');
      const pill = document.createElement('span'); pill.className = 'lc-nav-pill'; pill.textContent = `${doc.tasksPending} pend.`;
      tdPend.append(pill);
      tr.append(tdTitle, tdPath, tdProg, tdPend);
      tbody.append(tr);
    }
    table.append(thead, tbody); wrap.append(table); sec.append(head, wrap);
    sections.push(sec);
  }

  // Documentos clave clasificados (Planes, REQ, Decisiones, Procesos, Hallazgos)
  const keyDocs = project.docs.filter((d) => d.kind && d.kind !== 'general');
  if (keyDocs.length) {
    const sec = document.createElement('section');
    sec.className = 'lc-quick-pending';
    const head = document.createElement('div'); head.className = 'lc-quick-head';
    const title = document.createElement('h2'); title.textContent = 'Documentos clave detectados (Planes, REQ, Decisiones, Procesos y Hallazgos)';
    head.append(title);
    const wrap = document.createElement('div'); wrap.className = 'lc-table-wrap';
    const table = document.createElement('table'); table.className = 'lc-quick-table';
    const thead = document.createElement('thead');
    const htr = document.createElement('tr');
    for (const c of ['Tipo', 'Documento', 'Ruta']) {
      const th = document.createElement('th'); th.textContent = c; htr.append(th);
    }
    thead.append(htr);
    const tbody = document.createElement('tbody');
    for (const doc of keyDocs.slice(0, 40)) {
      const tr = document.createElement('tr');
      const tdKind = document.createElement('td');
      const chip = document.createElement('span'); chip.className = 'lc-chip'; chip.textContent = CAT_LABELS[doc.kind] || doc.kind;
      tdKind.append(chip);
      const tdTitle = document.createElement('td');
      const a = document.createElement('a');
      a.href = `#/project/${encodeURIComponent(project.id)}/doc/${encodeURIComponent(doc.path)}`;
      a.textContent = doc.title;
      tdTitle.append(a);
      const tdPath = document.createElement('td'); tdPath.textContent = doc.path;
      tr.append(tdKind, tdTitle, tdPath);
      tbody.append(tr);
    }
    table.append(thead, tbody); wrap.append(table); sec.append(head, wrap);
    sections.push(sec);
  }

  view.replaceChildren(...sections);
  window.scrollTo({ top: 0 });
}

async function renderDocument(projectId, path) {
  const project = findProject(projectId);
  if (!project) { renderHome(); return; }
  currentProjectId = project.id;
  projectSelect.value = project.id;
  renderSidebar(path);
  shell.classList.remove('is-home');

  const docMeta = project.docs.find((d) => d.path === path);
  document.title = `${docMeta?.title || path} — LindeCode MD Reader`;

  try {
    const md = await loadDoc(project.id, path);
    const knownPaths = new Set(project.docs.map((d) => d.path));
    const { fragment, headings } = renderMarkdown(md, { projectId: project.id, currentPath: path, knownPaths });
    const article = document.createElement('article');
    article.className = 'lc-doc';
    const crumb = document.createElement('div');
    crumb.className = 'lc-breadcrumb';
    const home = document.createElement('a');
    home.href = '#/';
    home.textContent = 'Proyectos';
    const projLink = document.createElement('a');
    projLink.href = `#/project/${encodeURIComponent(project.id)}`;
    projLink.textContent = project.name;
    crumb.append(home, document.createTextNode(' / '), projLink, document.createTextNode(` / ${path}`));
    article.append(crumb, fragment);
    view.replaceChildren(article);

    tocNav.replaceChildren();
    tocAside.hidden = headings.length === 0;
    for (const h of headings) {
      const a = document.createElement('a');
      a.href = `#${h.id}`;
      a.className = `level-${h.level}`;
      a.textContent = h.text;
      tocNav.append(a);
    }
    window.scrollTo({ top: 0 });
  } catch {
    tocAside.hidden = true;
    const p = document.createElement('p');
    p.textContent = 'No se pudo cargar el documento solicitado.';
    view.replaceChildren(p);
  }
}

function handleRoute() {
  const hash = window.location.hash || '';
  const docMatch = /^#\/project\/([^/]+)\/doc\/(.+)$/.exec(hash);
  if (docMatch) {
    renderDocument(decodeURIComponent(docMatch[1]), decodeURIComponent(docMatch[2]));
    return;
  }
  const projMatch = /^#\/project\/([^/]+)$/.exec(hash);
  if (projMatch) {
    renderProjectDashboard(decodeURIComponent(projMatch[1]));
    return;
  }
  renderHome();
}

projectSelect.addEventListener('change', () => {
  currentProjectId = projectSelect.value;
  const proj = findProject(currentProjectId);
  if (proj) {
    window.location.hash = `#/project/${encodeURIComponent(proj.id)}`;
  }
});

pickRootBtn?.addEventListener('click', () => pickRoot('replace'));
addRootBtn?.addEventListener('click', () => pickRoot('add'));
headerPickRootBtn?.addEventListener('click', () => pickRoot('replace'));

document.getElementById('reload-index')?.addEventListener('click', async () => {
  await Promise.all([fetchRoots(), fetchIndex()]);
  handleRoute();
});

document.getElementById('search-open')?.addEventListener('click', () => {
  searchDialog.showModal();
  searchInput.focus();
});
document.getElementById('search-close')?.addEventListener('click', () => searchDialog.close());
window.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    searchDialog.showModal();
    searchInput.focus();
  }
});

searchInput.addEventListener('input', async () => {
  const q = searchInput.value.trim().toLowerCase();
  searchResults.replaceChildren();
  const project = findProject(currentProjectId);
  if (!project || q.length < 2) return;
  const hits = [];
  await Promise.all(project.docs.map(async (doc) => {
    try {
      const text = await loadDoc(project.id, doc.path);
      const idx = text.toLowerCase().indexOf(q);
      if (doc.title.toLowerCase().includes(q) || idx !== -1) {
        const snippet = text.slice(Math.max(0, idx - 45), (idx === -1 ? 0 : idx) + 100).replace(/\s+/g, ' ').trim();
        hits.push({ doc, snippet });
      }
    } catch { /* ignore */ }
  }));
  for (const { doc, snippet } of hits.slice(0, 15)) {
    const a = document.createElement('a');
    a.className = 'lc-result-item';
    a.href = `#/project/${encodeURIComponent(project.id)}/doc/${encodeURIComponent(doc.path)}`;
    a.addEventListener('click', () => searchDialog.close());
    const meta = document.createElement('div'); meta.className = 'lc-result-meta'; meta.textContent = doc.group;
    const title = document.createElement('div'); title.className = 'lc-result-title'; title.textContent = doc.title;
    const snip = document.createElement('div'); snip.className = 'lc-result-snippet'; snip.textContent = `…${snippet}…`;
    a.append(meta, title, snip);
    searchResults.append(a);
  }
});

window.addEventListener('hashchange', handleRoute);
applyTheme();
Promise.all([fetchRoots(), fetchIndex()]).then(handleRoute).catch(() => {
  view.textContent = 'No se pudo cargar el índice de proyectos.';
});
