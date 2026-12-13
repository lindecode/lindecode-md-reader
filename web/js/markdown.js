// Copyright (c) 2026 LindeCode S.A.S. y sus autores. SPDX-License-Identifier: MIT
// Renderizador Markdown 100 % DOM puro (sin innerHTML) para cumplir CSP estricta.

function el(tag, props, ...children) {
  const node = document.createElement(tag);
  if (props) {
    for (const [k, v] of Object.entries(props)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === 'class') node.className = v;
      else node.setAttribute(k, String(v));
    }
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(typeof child === 'string' ? document.createTextNode(child) : child);
  }
  return node;
}

function slugify(text) {
  return text.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'seccion';
}

function resolveHref(rawHref, projectId, currentPath, knownPaths) {
  const href = rawHref.trim();
  if (!href) return null;
  if (href.startsWith('#')) return { href, external: false };
  if (/^(javascript|vbscript|data|file):/i.test(href)) return null;
  if (/^https:\/\//i.test(href)) {
    try {
      const parsed = new URL(href);
      if (parsed.protocol !== 'https:' || parsed.username || parsed.password) return null;
      return { href: parsed.href, external: true };
    } catch { return null; }
  }
  const [pathPart] = href.split('#');
  if (pathPart.toLowerCase().endsWith('.md')) {
    const baseDir = currentPath.includes('/') ? currentPath.slice(0, currentPath.lastIndexOf('/') + 1) : '';
    const resolved = [];
    for (const seg of `${baseDir}${pathPart}`.split('/')) {
      if (!seg || seg === '.') continue;
      if (seg === '..') resolved.pop();
      else resolved.push(seg);
    }
    const candidate = resolved.join('/');
    if (knownPaths.has(candidate)) {
      return { href: `#/project/${encodeURIComponent(projectId)}/doc/${encodeURIComponent(candidate)}`, external: false };
    }
  }
  return null;
}

function resolveImageSrc(rawSrc, projectId, currentPath) {
  const src = rawSrc.trim();
  if (!src || /^(javascript|vbscript|data|file):/i.test(src)) return null;
  if (/^https:\/\//i.test(src)) {
    try {
      const parsed = new URL(src);
      if (parsed.protocol !== 'https:' || parsed.username || parsed.password) return null;
      return parsed.href;
    } catch { return null; }
  }
  const clean = src.split('#')[0].split('?')[0];
  if (!/\.(png|jpe?g|webp|gif|svg)$/i.test(clean)) return null;
  const baseDir = currentPath.includes('/') ? currentPath.slice(0, currentPath.lastIndexOf('/') + 1) : '';
  const resolved = [];
  for (const seg of `${baseDir}${clean}`.split('/')) {
    if (!seg || seg === '.') continue;
    if (seg === '..') resolved.pop();
    else resolved.push(seg);
  }
  const rel = resolved.join('/');
  return rel ? `/api/asset?project=${encodeURIComponent(projectId)}&path=${encodeURIComponent(rel)}` : null;
}

function appendInline(container, text, ctx) {
  const tokenRe = /(`[^`]+`|!\[[^\]]*\]\([^)]+\)|\[[^\]]+\]\([^)]+\)|\*\*[^*]+\*\*|\*[^*]+\*)/g;
  let last = 0;
  let m;
  while ((m = tokenRe.exec(text)) !== null) {
    if (m.index > last) container.append(document.createTextNode(text.slice(last, m.index)));
    const tok = m[0];
    if (tok.startsWith('`')) {
      container.append(el('code', null, tok.slice(1, -1)));
    } else if (tok.startsWith('![')) {
      const im = /^!\[([^\]]*)\]\(([^)]+)\)$/.exec(tok);
      if (im) {
        const src = resolveImageSrc(im[2], ctx.projectId, ctx.currentPath);
        if (src) {
          container.append(el('img', { src, alt: im[1], loading: 'lazy' }));
        } else {
          container.append(document.createTextNode(im[1]));
        }
      }
    } else if (tok.startsWith('**')) {
      const s = el('strong'); appendInline(s, tok.slice(2, -2), ctx); container.append(s);
    } else if (tok.startsWith('*')) {
      const e = el('em'); appendInline(e, tok.slice(1, -1), ctx); container.append(e);
    } else if (tok.startsWith('[')) {
      const lm = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(tok);
      if (lm) {
        const res = resolveHref(lm[2], ctx.projectId, ctx.currentPath, ctx.knownPaths);
        if (res) {
          const props = res.external ? { href: res.href, target: '_blank', rel: 'noopener noreferrer' } : { href: res.href };
          const a = el('a', props); appendInline(a, lm[1], ctx); container.append(a);
        } else {
          container.append(document.createTextNode(lm[1]));
        }
      }
    }
    last = tokenRe.lastIndex;
  }
  if (last < text.length) container.append(document.createTextNode(text.slice(last)));
}

function splitRow(line) {
  return line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
}

export function renderMarkdown(markdown, ctx) {
  const fragment = document.createDocumentFragment();
  const headings = [];
  const lines = markdown.replace(/\r\n/g, '\n').split('\n');
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }

    if (line.trimStart().startsWith('```')) {
      const buf = [];
      i++;
      while (i < lines.length && !lines[i].trimStart().startsWith('```')) { buf.push(lines[i]); i++; }
      i++;
      fragment.append(el('pre', null, el('code', null, buf.join('\n'))));
      continue;
    }

    const hm = /^(#{1,4})\s+(.*)$/.exec(line);
    if (hm) {
      const level = hm[1].length;
      const id = slugify(hm[2]);
      const h = el(`h${level}`, { id });
      appendInline(h, hm[2], ctx);
      fragment.append(h);
      if (level === 2 || level === 3) headings.push({ level, id, text: hm[2].replace(/`/g, '') });
      i++;
      continue;
    }

    if (/^---+$/.test(line.trim())) { fragment.append(el('hr')); i++; continue; }

    if (line.startsWith('>')) {
      const q = el('blockquote');
      while (i < lines.length && lines[i].startsWith('>')) {
        const p = el('p');
        appendInline(p, lines[i].replace(/^>\s?/, ''), ctx);
        q.append(p);
        i++;
      }
      fragment.append(q);
      continue;
    }

    if (line.includes('|') && i + 1 < lines.length && /^\s*\|?[\s:-]+\|/.test(lines[i + 1])) {
      const headers = splitRow(line);
      i += 2;
      const thead = el('thead', null, el('tr', null, headers.map((h) => {
        const th = el('th'); appendInline(th, h, ctx); return th;
      })));
      const tbody = el('tbody');
      while (i < lines.length && lines[i].includes('|') && lines[i].trim()) {
        tbody.append(el('tr', null, splitRow(lines[i]).map((cell) => {
          const td = el('td'); appendInline(td, cell, ctx); return td;
        })));
        i++;
      }
      fragment.append(el('div', { class: 'lc-table-wrap' }, el('table', null, thead, tbody)));
      continue;
    }

    if (/^\s*[-*]\s+/.test(line)) {
      const ul = el('ul');
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        const li = el('li'); appendInline(li, lines[i].replace(/^\s*[-*]\s+/, ''), ctx); ul.append(li); i++;
      }
      fragment.append(ul);
      continue;
    }

    if (/^\s*\d+\.\s+/.test(line)) {
      const ol = el('ol');
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        const li = el('li'); appendInline(li, lines[i].replace(/^\s*\d+\.\s+/, ''), ctx); ol.append(li); i++;
      }
      fragment.append(ol);
      continue;
    }

    const para = [];
    while (i < lines.length && lines[i].trim()
      && !/^(#{1,4}\s|```|---|\s*[-*]\s+|\s*\d+\.\s+|>\s?)/.test(lines[i])
      && !(lines[i].includes('|') && i + 1 < lines.length && /^\s*\|?[\s:-]+\|/.test(lines[i + 1]))) {
      para.push(lines[i].trim());
      i++;
    }
    const p = el('p'); appendInline(p, para.join(' '), ctx); fragment.append(p);
  }
  return { fragment, headings };
}
