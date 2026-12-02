#!/usr/bin/env node
// qa_dom_lint.mjs - gate G5 "no page chrome" for a built HyperFrames page.
//
// The local environment has node 26 but no bun, no Playwright and possibly no
// Chrome. The linter therefore works statically on index.html + its local CSS
// and JS by default. It optionally upgrades to computed-style checks through
// headless Chromium over CDP (--cdp) when a browser is installed.
//
// Static rules (ported from motionmaxxing/scripts/lint.mjs):
//   D0  composition root: [data-composition-id] (main) exists
//   D1  deterministic duration: data-duration or window.__duration > 0
//   D2  portrait composition size (9:16)                      WARN
//   C1  corner/edge micro-label or telemetry stamp            FAIL
//   C2  tracked uppercase micro-label                         FAIL
//   C3  fake chapter / counter index ("01 / INTRO")           FAIL
//   C4  production metadata (BPM, FPS, TC, version)           WARN
//   C6  header/footer bar, hairline or split label row        FAIL
//   P1  progress bar (<progress>, role, class/id, keyframes)  FAIL
//   V1  greeting header                                       FAIL
//   V2  "Label . $value"                                      FAIL
//   V4  zinc-grey text                                        WARN
//   V5  vibe-coded UI cluster (2+ kinds)                      FAIL
//   G5  forbidden runtime/vendor/gsap import                  FAIL
//
// Usage:
//   node scripts/qa_dom_lint.mjs path/to/index.html [--json]
//   node scripts/qa_dom_lint.mjs path/to/index.html --cdp [--times 0.5,2]
//
// Exit: 0 gate PASS (warnings allowed), 1 gate FAIL, 2 bad usage / runtime.
// A PASS is a lead, not a taste verdict: text inside canvas/img is invisible.

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { pathToFileURL } from 'node:url';

const RULES = [
  ['D0', 'composition root marker', 'FAIL'],
  ['D1', 'composition duration', 'FAIL'],
  ['D2', 'portrait composition size', 'WARN'],
  ['C1', 'corner/edge micro-label', 'FAIL'],
  ['C2', 'tracked uppercase label', 'FAIL'],
  ['C3', 'chapter / counter index', 'FAIL'],
  ['C4', 'production metadata', 'WARN'],
  ['C6', 'header/footer bar or row', 'FAIL'],
  ['P1', 'progress bar', 'FAIL'],
  ['V1', 'greeting header', 'FAIL'],
  ['V2', 'label . value line', 'FAIL'],
  ['V4', 'zinc-grey text', 'WARN'],
  ['V5', 'vibe-coded UI cluster', 'FAIL'],
  ['G5', 'forbidden runtime/vendor gsap import', 'FAIL'],
];
const RULE = Object.fromEntries(RULES.map(([id, name, severity]) => [id, { id, name, severity, hits: [] }]));

const VOID = new Set(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr']);

const RX = {
  counterNum: /^\s*0?\d{1,2}\s*(?:[\/—–·]|-(?=\s*[A-Za-z]{3,}))\s*(?:0?\d{1,2}\b|[A-Za-z]{3,})/,
  counterWord: /\b(chapter|scene|act|step|part|film|episode|shot|take|bar|beat)\s*0?\d/i,
  counterBare: /^\s*0\d\s*$/,
  meta: /\bBPM\b|\bFPS\b|\bFRAME\s*\d|\b(1920|3840|1280)\s*[x×]\s*(1080|2160|720)\b|\bT\s*[+]\s*\d|\bTC\b|\b\d{1,2}:\d{2}:\d{2}(?:[.:]\d+)?\b|\b\d{1,2}:\d{2}\.\d{1,3}\b|\bREC\b/,
  version: /\bv\d+\.\d+(?:\.\d+)?\b|©/i,
  greeting: /\bgood\s+(morning|afternoon|evening)\b|\bwelcome back\b|^(hi|hey|hello)\b[^.,]{0,24}(!|\u{1F44B}|\u{1F31E}|\u2600)/iu,
  labelValue: /^[A-Za-z][A-Za-z ]{2,24}\s*[·•]\s*[$€£]?\s?\d[\d,.]*\s?[kKmMbB%]?/,
  progressName: /(^|[-_])(progress|loading|loader|meter)([-_]|$)/i,
  barName: /(^|[-_])(header|footer|topbar|bottombar|top-bar|bottom-bar|hud-bar|toolbar)([-_]|$)/i,
  hint: /(^|[-_])(corner|telemetry|hud|meta|micro|eyebrow|kicker|stamp|tag|badge|label|status|watermark|credit)([-_]|$)/i,
  forbiddenGsap: /runtime[\\/]vendor[\\/]gsap(?:[\\/][^"'`\s)]*)?/i,
};
const ZINC = [[0xd4, 0xd4, 0xd8], [0xa1, 0xa1, 0xaa], [0x71, 0x71, 0x7a], [0x52, 0x52, 0x5b]];

const fail2 = (message) => {
  console.error('error: ' + message);
  process.exit(2);
};

// ---------------------------------------------------------------------------
// tiny HTML tree
// ---------------------------------------------------------------------------

function decodeEntities(text) {
  return String(text)
    .replace(/&#x([0-9a-f]+);/gi, (_, code) => String.fromCodePoint(parseInt(code, 16)))
    .replace(/&#(\d+);/g, (_, code) => String.fromCodePoint(parseInt(code, 10)))
    .replace(/&nbsp;/gi, ' ')
    .replace(/&quot;/gi, '"')
    .replace(/&apos;/gi, "'")
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&amp;/gi, '&');
}

function parseAttrs(source) {
  const attrs = {};
  const re = /([:\w-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?/g;
  for (const match of source.matchAll(re)) {
    const key = match[1].toLowerCase();
    attrs[key] = decodeEntities(match[2] ?? match[3] ?? match[4] ?? '');
  }
  return attrs;
}

function parseDecls(source) {
  const props = {};
  for (const part of String(source || '').split(';')) {
    const index = part.indexOf(':');
    if (index < 0) continue;
    const key = part.slice(0, index).trim().toLowerCase();
    const value = part.slice(index + 1).trim();
    if (key) props[key] = value;
  }
  return props;
}

function makeNode(tag, attrs, parent, line, html) {
  const classes = String(attrs.class || '').split(/\s+/).filter(Boolean);
  return {
    type: 'element',
    tag,
    attrs,
    classes,
    id: attrs.id || '',
    parent,
    children: [],
    line,
    html,
    styleProps: parseDecls(attrs.style || ''),
    cache: null,
  };
}

function textOf(node) {
  if (!node) return '';
  if (node.type === 'text') return node.text;
  let out = '';
  for (const child of node.children) out += textOf(child);
  return out;
}

function parseHtml(html) {
  const root = makeNode('#document', {}, null, 1, '');
  const stack = [root];
  const css = [];
  const scripts = [];
  const links = [];
  let index = 0;
  const appendText = (text) => {
    if (!text) return;
    stack[stack.length - 1].children.push({ type: 'text', text: decodeEntities(text) });
  };

  while (index < html.length) {
    const lt = html.indexOf('<', index);
    if (lt < 0) {
      appendText(html.slice(index));
      break;
    }
    if (lt > index) appendText(html.slice(index, lt));
    if (html.startsWith('<!--', lt)) {
      const end = html.indexOf('-->', lt + 4);
      index = end < 0 ? html.length : end + 3;
      continue;
    }
    if (html.startsWith('<!', lt) || html.startsWith('<?', lt)) {
      const end = html.indexOf('>', lt);
      index = end < 0 ? html.length : end + 1;
      continue;
    }
    const match = /^<\s*(\/?)\s*([a-zA-Z][\w:-]*)([^>]*)>/.exec(html.slice(lt));
    if (!match) {
      appendText('<');
      index = lt + 1;
      continue;
    }
    const whole = match[0];
    const closing = match[1] === '/';
    const tag = match[2].toLowerCase();
    const rest = match[3];
    if (closing) {
      for (let i = stack.length - 1; i > 0; i -= 1) {
        if (stack[i].tag === tag) {
          stack.length = i;
          break;
        }
      }
      index = lt + whole.length;
      continue;
    }
    const line = html.slice(0, lt).split('\n').length;
    const attrs = parseAttrs(rest);
    const parent = stack[stack.length - 1];
    const node = makeNode(tag, attrs, parent, line, whole);
    parent.children.push(node);
    const selfClosing = /\/\s*$/.test(rest) || VOID.has(tag);
    index = lt + whole.length;

    if (tag === 'script' || tag === 'style') {
      const close = new RegExp(`</\\s*${tag}\\s*>`, 'i').exec(html.slice(index));
      const raw = close ? html.slice(index, index + close.index) : html.slice(index);
      node.children.push({ type: 'text', text: raw });
      if (tag === 'style') css.push(raw);
      else scripts.push({ src: attrs.src || '', inline: raw, line });
      index = close ? index + close.index + close[0].length : html.length;
      continue;
    }
    if (tag === 'link' && /stylesheet/i.test(attrs.rel || '') && attrs.href) {
      links.push({ href: attrs.href, line });
    }
    if (!selfClosing) stack.push(node);
  }
  return { root, css: css.join('\n'), scripts, links };
}

function walk(node, visit) {
  for (const child of node.children) {
    if (child.type !== 'element') continue;
    visit(child);
    walk(child, visit);
  }
}

function selectorOf(node) {
  const cls = node.classes.length ? '.' + node.classes.slice(0, 3).join('.') : '';
  return node.tag + (node.id ? '#' + node.id : '') + cls;
}

// ---------------------------------------------------------------------------
// CSS: selectors, cascade, inheritance
// ---------------------------------------------------------------------------

function parseCss(cssText) {
  const cleaned = String(cssText || '').replace(/\/\*[\s\S]*?\*\//g, '');
  const rules = [];
  const keyframes = new Set();
  for (const match of cleaned.matchAll(/@(?:-webkit-)?keyframes\s+([\w-]+)/g)) keyframes.add(match[1]);
  for (const match of cleaned.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const selectorText = match[1].trim();
    if (!selectorText || selectorText.startsWith('@')) continue;
    const props = parseDecls(match[2]);
    for (const selector of selectorText.split(',')) {
      const trimmed = selector.trim();
      if (trimmed) rules.push({ selector: trimmed, props });
    }
  }
  return { rules, keyframes };
}

function splitCompound(selector) {
  const cleaned = selector
    .replace(/::[a-z-]+(?:\([^)]*\))?/gi, '')
    .replace(/:(?!not\()[a-z-]+(?:\([^)]*\))?/gi, '');
  return cleaned.split(/\s+/).filter(Boolean);
}

function matchCompound(node, compound) {
  let rest = compound.trim();
  if (!rest || rest === '*') return true;
  if (rest === ':root') return node.tag === 'html';
  const tagMatch = /^([a-zA-Z][\w-]*|\*)/.exec(rest);
  if (tagMatch) {
    if (tagMatch[1] !== '*' && node.tag !== tagMatch[1].toLowerCase()) return false;
    rest = rest.slice(tagMatch[0].length);
  }
  while (rest.length) {
    let match = /^#([\w-]+)/.exec(rest);
    if (match) {
      if (node.id !== match[1]) return false;
      rest = rest.slice(match[0].length);
      continue;
    }
    match = /^\.([\w-]+)/.exec(rest);
    if (match) {
      if (!node.classes.includes(match[1])) return false;
      rest = rest.slice(match[0].length);
      continue;
    }
    match = /^\[([:\w-]+)(?:([~|^$*]?=)["']?([^\]"']*)["']?)?\]/.exec(rest);
    if (match) {
      const value = node.attrs[match[1].toLowerCase()];
      if (value === undefined) return false;
      if (match[2]) {
        const want = match[3] || '';
        if (match[2] === '=' && value !== want) return false;
        if (match[2] === '^=' && !value.startsWith(want)) return false;
        if (match[2] === '$=' && !value.endsWith(want)) return false;
        if (match[2] === '*=' && !value.includes(want)) return false;
      }
      rest = rest.slice(match[0].length);
      continue;
    }
    match = /^:not\(([^)]*)\)/.exec(rest);
    if (match) {
      if (matchCompound(node, match[1])) return false;
      rest = rest.slice(match[0].length);
      continue;
    }
    break;
  }
  return true;
}

function matchesSelector(node, selector) {
  const parts = splitCompound(selector);
  if (!parts.length) return false;
  return matchCompound(node, parts[parts.length - 1]);
}

function resolvePx(value, parentPx, rootPx, viewport, percentBase = null) {
  if (value === undefined || value === null || value === '') return null;
  const text = String(value).trim().toLowerCase();
  const match = /^(-?[\d.]+)(px|pt|pc|in|cm|mm|%|em|rem|vh|vw)?$/.exec(text);
  if (!match) return null;
  const number = parseFloat(match[1]);
  const unit = match[2] || 'px';
  if (unit === 'px') return number;
  if (unit === 'pt') return (number * 96) / 72;
  if (unit === 'pc') return number * 16;
  if (unit === 'in') return number * 96;
  if (unit === 'cm') return (number * 96) / 2.54;
  if (unit === 'mm') return (number * 96) / 25.4;
  if (unit === '%') return percentBase === null ? null : (percentBase * number) / 100;
  if (unit === 'em') return parentPx === null ? null : parentPx * number;
  if (unit === 'rem') return rootPx * number;
  if (unit === 'vh') return (viewport.height * number) / 100;
  if (unit === 'vw') return (viewport.width * number) / 100;
  return null;
}

function parseColor(value) {
  const text = String(value || '').trim().toLowerCase();
  let match = /^#([0-9a-f]{3,8})$/.exec(text);
  if (match) {
    let hex = match[1];
    if (hex.length === 3) hex = hex.split('').map((c) => c + c).join('');
    if (hex.length === 6) hex += 'ff';
    if (hex.length !== 8) return null;
    return [parseInt(hex.slice(0, 2), 16), parseInt(hex.slice(2, 4), 16), parseInt(hex.slice(4, 6), 16), parseInt(hex.slice(6, 8), 16) / 255];
  }
  match = /^rgba?\(([^)]+)\)$/.exec(text);
  if (match) {
    const parts = match[1].split(/[ ,/]+/).filter(Boolean).map(parseFloat);
    if (parts.length >= 3) return [parts[0], parts[1], parts[2], parts.length > 3 ? parts[3] : 1];
  }
  if (text === 'transparent') return [0, 0, 0, 0];
  return null;
}

function styleContext(doc, options) {
  const viewport = options;
  const css = parseCss(doc.css);
  const rootNode = (() => {
    let found = null;
    walk(doc.root, (node) => {
      if (!found && node.tag === 'html') found = node;
    });
    return found || doc.root;
  })();
  const cache = new Map();

  function compute(node) {
    if (cache.has(node)) return cache.get(node);
    const parent = node.parent && node.parent.type === 'element' ? compute(node.parent) : null;
    const inherited = {};
    const merged = {};
    for (const rule of css.rules) {
      if (matchesSelector(node, rule.selector)) Object.assign(merged, rule.props);
    }
    Object.assign(merged, node.styleProps);
    for (const key of ['font-size', 'font-family', 'color', 'text-transform', 'letter-spacing', 'opacity']) {
      if (merged[key] === undefined && parent) inherited[key] = parent.inherited[key];
      else inherited[key] = merged[key] ?? (parent ? parent.inherited[key] : undefined);
    }
    const parentPx = parent ? parent.fontPx : 16;
    const fontPx = resolvePx(inherited['font-size'], parentPx, 16, viewport, parentPx) ?? parentPx;
    const rawLetter = inherited['letter-spacing'];
    let letterPx = 0;
    if (rawLetter && rawLetter !== 'normal') {
      const parsed = resolvePx(rawLetter, fontPx, 16, viewport, fontPx);
      letterPx = parsed === null ? 0 : parsed;
    }
    const ctx = {
      node,
      props: merged,
      inherited,
      fontPx,
      fontPct: viewport.height ? (fontPx / viewport.height) * 100 : 0,
      letterEm: fontPx ? letterPx / fontPx : 0,
      color: parseColor(inherited.color) || [0, 0, 0, 1],
      textTransform: inherited['text-transform'] || 'none',
      family: inherited['font-family'] || '',
      position: merged.position || 'static',
      top: resolvePx(merged.top, fontPx, 16, viewport, viewport.height),
      right: resolvePx(merged.right, fontPx, 16, viewport, viewport.width),
      bottom: resolvePx(merged.bottom, fontPx, 16, viewport, viewport.height),
      left: resolvePx(merged.left, fontPx, 16, viewport, viewport.width),
      width: resolvePx(merged.width, fontPx, 16, viewport, viewport.width),
      height: resolvePx(merged.height, fontPx, 16, viewport, viewport.height),
      background: parseColor(merged['background-color'] || merged.background) || [0, 0, 0, 0],
      backgroundImage: merged['background-image'] || merged.background || '',
      borderWidth: resolvePx(merged['border-width'] || merged['border-top-width'], fontPx, 16, viewport) || 0,
      borderColor: parseColor(merged['border-color'] || merged['border-top-color']),
      borderRadius: resolvePx(merged['border-radius'] || merged['border-top-left-radius'], fontPx, 16, viewport, Math.min(viewport.width, viewport.height)) || 0,
      display: merged.display || 'block',
      visibility: merged.visibility || 'visible',
      opacity: merged.opacity === undefined ? 1 : parseFloat(merged.opacity),
    };
    ctx.inherited.opacity = (parent ? parent.inherited.opacity ?? 1 : 1) * (Number.isFinite(ctx.opacity) ? ctx.opacity : 1);
    cache.set(node, ctx);
    return ctx;
  }

  return { compute, css, rootNode };
}

function hiddenContext(ctx, parentCtx) {
  if (ctx.display === 'none' || ctx.visibility === 'hidden') return true;
  if ((ctx.inherited.opacity ?? 1) < 0.05) return true;
  if (parentCtx && parentCtx.hidden) return true;
  return false;
}

function isUiNode(node) {
  for (let current = node; current && current.type === 'element'; current = current.parent) {
    if (Object.prototype.hasOwnProperty.call(current.attrs, 'data-ui') && String(current.attrs['data-ui']).toLowerCase() !== 'false') return current;
  }
  return null;
}

function elementShapeBox(ctx, viewport) {
  const width = ctx.width ?? (ctx.left !== null && ctx.right !== null ? viewport.width - ctx.left - ctx.right : null);
  const height = ctx.height ?? (ctx.top !== null && ctx.bottom !== null ? viewport.height - ctx.top - ctx.bottom : null);
  if (width === null || height === null || width <= 0 || height <= 0) return null;
  let x = ctx.left;
  if (x === null && ctx.right !== null) x = viewport.width - ctx.right - width;
  let y = ctx.top;
  if (y === null && ctx.bottom !== null) y = viewport.height - ctx.bottom - height;
  if (x === null) x = 0;
  if (y === null) y = 0;
  return {
    x0: x / viewport.width,
    y0: y / viewport.height,
    x1: (x + width) / viewport.width,
    y1: (y + height) / viewport.height,
    width,
    height,
  };
}

// ---------------------------------------------------------------------------
// hits / rules
// ---------------------------------------------------------------------------

function r2(value) {
  return Math.round(value * 1000) / 1000;
}

function addHit(ruleId, key, data = {}) {
  const rule = RULE[ruleId];
  if (!rule) return;
  const existing = rule.hits.find((hit) => hit.key === key);
  if (existing) {
    if (data.severity === 'FAIL') existing.severity = 'FAIL';
    for (const time of data.times || []) if (!existing.times.includes(time)) existing.times.push(time);
    return;
  }
  rule.hits.push({
    key,
    severity: data.severity || rule.severity,
    text: data.text || '',
    snippet: data.snippet || '',
    where: data.where || '',
    line: data.line || 0,
    bbox: data.bbox || null,
    note: data.note || '',
    times: [...(data.times || [])],
  });
}

function statusFor(rule) {
  if (!rule.hits.length) return 'PASS';
  return rule.hits.some((hit) => hit.severity === 'FAIL') ? 'FAIL' : 'WARN';
}

function hitLine(text, index) {
  return String(text).slice(0, index).split('\n').length;
}

// ---------------------------------------------------------------------------
// static rule evaluation
// ---------------------------------------------------------------------------

function evaluateStatic(doc, options) {
  const viewport = { width: options.width, height: options.height };
  const styles = styleContext(doc, viewport);
  const contexts = new Map();
  const blockContexts = [];
  const fontCache = new Map();

  // A container's own font-size can be tiny while the visible text lives in a
  // large child span (hero words do exactly this). Judge the block by its
  // largest descendant so a 313px hero is never mistaken for a 12px label.
  const maxFontPct = (node) => {
    if (fontCache.has(node)) return fontCache.get(node);
    let value = styles.compute(node).fontPct;
    for (const child of node.children) {
      if (child.type === 'element') value = Math.max(value, maxFontPct(child));
    }
    fontCache.set(node, value);
    return value;
  };

  const visit = (node, parentCtx) => {
    const ctx = styles.compute(node);
    ctx.hidden = hiddenContext(ctx, parentCtx);
    contexts.set(node, ctx);
    if (!ctx.hidden) {
      const text = textOf(node).replace(/\s+/g, ' ').trim();
      if (text) blockContexts.push(ctx);
      evaluateNode(ctx, text, viewport);
    }
    for (const child of node.children) {
      if (child.type === 'element') visit(child, ctx);
    }
  };

  const evaluateNode = (ctx, text, size) => {
    const node = ctx.node;
    if (!text) return;
    const tag = node.tag;
    if (/^(script|style|noscript|template|title|head)$/.test(tag)) return;
    const ui = isUiNode(node);
    if (ui) return; // product captures are exempt from page-chrome rules
    const effectivePct = maxFontPct(node);
    const small = effectivePct <= 4;
    const letters = text.replace(/[^A-Za-z]/g, '');
    const upper = ctx.textTransform === 'uppercase' || (letters.length >= 3 && letters === letters.toUpperCase());
    const hasDirectText = node.children.some((child) => child.type === 'text' && child.text.trim());
    const leafish = hasDirectText || !node.children.some((child) => child.type === 'element' && textOf(child).trim());
    const hint = RX.hint.test(`${node.id} ${node.classes.join(' ')} ${Object.keys(node.attrs).filter((k) => k.startsWith('data-')).join(' ')}`);

    // C1: a small label held in a corner/edge, or an explicit telemetry stamp.
    const cx = ctx.left !== null ? ctx.left / size.width : ctx.right !== null ? 1 - ctx.right / size.width : null;
    const cy = ctx.top !== null ? ctx.top / size.height : ctx.bottom !== null ? 1 - ctx.bottom / size.height : null;
    const corner = cx !== null && cy !== null && ((cx < 0.2 || cx > 0.8) && (cy < 0.14 || cy > 0.86));
    const edge = (cy !== null && (cy < 0.07 || cy > 0.93)) || (cx !== null && (cx < 0.05 || cx > 0.95));
    const positioned = ctx.position === 'absolute' || ctx.position === 'fixed';
    if (small && text.length <= 64 && (corner || edge || (hint && positioned))) {
      addHit('C1', 'C1:' + text + ':' + selectorOf(node), {
        text,
        snippet: selectorOf(node),
        where: selectorOf(node),
        line: node.line,
        bbox: [r2(cx ?? 0), r2(cy ?? 0), 0, 0],
        note: corner ? 'small text in a corner zone' : edge ? 'small text in an outer strip' : 'telemetry/label class positioned over the frame',
      });
    }

    // C2: tracked uppercase micro-type.
    if (upper && ctx.letterEm >= 0.05 && effectivePct <= 4.5 && letters.length >= 2) {
      addHit('C2', 'C2:' + text, {
        text,
        snippet: selectorOf(node),
        where: selectorOf(node),
        line: node.line,
        note: `letter-spacing ${ctx.letterEm.toFixed(2)}em`,
      });
    }

    // C3: fake chapter / counter indexes.
    const smallCounter = effectivePct <= 6;
    if (
      smallCounter &&
      (RX.counterNum.test(text) || RX.counterWord.test(text) || (effectivePct <= 5 && RX.counterBare.test(text))) &&
      !/^\s*24\s*\/\s*7\b/.test(text)
    ) {
      addHit('C3', 'C3:' + text, {
        text,
        snippet: selectorOf(node),
        where: selectorOf(node),
        line: node.line,
        note: 'chapter/counter index outside a captured UI surface',
      });
    }

    // C4: production metadata.
    if (leafish && ((RX.meta.test(text) && effectivePct <= 6) || (RX.version.test(text) && effectivePct <= 4))) {
      addHit('C4', 'C4:' + text, {
        text,
        snippet: selectorOf(node),
        where: selectorOf(node),
        line: node.line,
        note: 'production metadata is page chrome, not story',
      });
    }

    // V1/V2/V4: vibe-coded UI patterns. These apply inside cards too.
    if (leafish && RX.greeting.test(text)) {
      addHit('V1', 'V1:' + text, { text, snippet: selectorOf(node), where: selectorOf(node), line: node.line });
    }
    if (leafish && RX.labelValue.test(text) && !RX.meta.test(text)) {
      addHit('V2', 'V2:' + text, { text, snippet: selectorOf(node), where: selectorOf(node), line: node.line });
    }
    if (leafish && ctx.color && ctx.color[3] >= 0.5 && ZINC.some((zinc) => Math.hypot(ctx.color[0] - zinc[0], ctx.color[1] - zinc[1], ctx.color[2] - zinc[2]) <= 10)) {
      addHit('V4', 'V4:' + text, { text, snippet: selectorOf(node), where: selectorOf(node), line: node.line });
    }
  };

  for (const child of doc.root.children) if (child.type === 'element') visit(child, null);

  // C6: bars, hairlines and split rows in the outer bands.
  for (const ctx of contexts.values()) {
    if (ctx.hidden) continue;
    const box = elementShapeBox(ctx, viewport);
    if (!box) continue;
    const ui = isUiNode(ctx.node);
    if (ui) continue;
    const width = box.x1 - box.x0;
    const height = box.y1 - box.y0;
    const cy = (box.y0 + box.y1) / 2;
    const name = `${ctx.node.id} ${ctx.node.classes.join(' ')}`.trim();
    const filled = (ctx.background?.[3] || 0) >= 0.1 || !!ctx.backgroundImage;
    const bordered = ctx.borderWidth >= 1 && (ctx.borderColor?.[3] || 0) > 0.05;
    if (width >= 0.6 && height <= 0.14 && (cy < 0.12 || cy > 0.88) && (filled || bordered) && !(width >= 0.9 && height >= 0.9)) {
      addHit('C6', 'C6:bar:' + selectorOf(ctx.node), {
        snippet: selectorOf(ctx.node),
        where: selectorOf(ctx.node),
        line: ctx.node.line,
        note: 'full-width bar in the ' + (cy < 0.5 ? 'top' : 'bottom') + ' band',
      });
    } else if (width >= 0.5 && height <= 4 / viewport.height && (cy < 0.14 || cy > 0.86)) {
      addHit('C6', 'C6:rule:' + selectorOf(ctx.node), {
        snippet: selectorOf(ctx.node),
        where: selectorOf(ctx.node),
        line: ctx.node.line,
        note: 'hairline rule in the ' + (cy < 0.5 ? 'top' : 'bottom') + ' band',
      });
    }
    if (RX.barName.test(name) && height <= 0.14 && (cy < 0.12 || cy > 0.88)) {
      addHit('C6', 'C6:name:' + selectorOf(ctx.node), {
        snippet: selectorOf(ctx.node),
        where: selectorOf(ctx.node),
        line: ctx.node.line,
        note: 'header/footer bar by class name',
      });
    }
  }

  for (const band of ['top', 'bottom']) {
    const row = blockContexts.filter((ctx) => {
      const node = ctx.node;
      if (isUiNode(node)) return false;
      if (ctx.fontPct > 4.5) return false;
      const y = ctx.top !== null ? ctx.top / viewport.height : null;
      return band === 'top' ? y !== null && y < 0.12 : y !== null && y > 0.88;
    });
    const left = row.filter((ctx) => ctx.left !== null && ctx.left / viewport.width < 0.35);
    const right = row.filter((ctx) => ctx.left !== null && ctx.left / viewport.width > 0.65);
    for (const a of left) {
      for (const b of right) {
        if (Math.abs((a.top ?? 0) - (b.top ?? 0)) < 0.03 * viewport.height) {
          addHit('C6', 'C6:row:' + textOf(a.node) + '|' + textOf(b.node), {
            text: textOf(a.node).trim() + ' ... ' + textOf(b.node).trim(),
            snippet: selectorOf(a.node) + ' + ' + selectorOf(b.node),
            where: selectorOf(a.node),
            line: a.node.line,
            note: band + ' row: left and right small labels on one line',
          });
        }
      }
    }
  }

  // P1: explicit progress UI.
  for (const ctx of contexts.values()) {
    if (ctx.hidden) continue;
    const node = ctx.node;
    const name = `${node.id} ${node.classes.join(' ')}`.trim();
    const role = String(node.attrs.role || '').toLowerCase();
    if (node.tag === 'progress' || role === 'progressbar' || Object.prototype.hasOwnProperty.call(node.attrs, 'data-progress') || RX.progressName.test(name)) {
      addHit('P1', 'P1:' + selectorOf(node), {
        snippet: selectorOf(node),
        where: selectorOf(node),
        line: node.line,
        note: 'progress UI is page chrome; the story should carry its own time',
      });
    }
    if (RX.progressName.test(`${ctx.props.animation || ''} ${ctx.props['animation-name'] || ''}`)) {
      addHit('P1', 'P1:animation:' + selectorOf(node), {
        snippet: selectorOf(node),
        where: selectorOf(node),
        line: node.line,
        note: 'animation named like a progress indicator',
      });
    }
  }
  for (const name of styles.css.keyframes) {
    if (RX.progressName.test(name)) {
      addHit('P1', 'P1:keyframes:' + name, {
        snippet: `@keyframes ${name}`,
        where: 'css',
        line: hitLine(doc.css, doc.css.indexOf(name)),
        note: 'keyframes named like a progress indicator',
      });
    }
  }

  // V5: page-level cluster of captured-app/UI tells.
  const kinds = new Set();
  const examples = [];
  for (const rule of ['V1', 'V2', 'V4']) {
    for (const hit of RULE[rule].hits) {
      kinds.add(rule);
      if (examples.length < 4) examples.push(hit.text || hit.snippet);
    }
  }
  if (kinds.size >= 2) {
    addHit('V5', 'V5:page:' + [...kinds].sort().join('+'), {
      text: examples.join('  |  '),
      snippet: 'page level',
      where: 'page',
      note: 'kinds: ' + [...kinds].sort().join(', '),
    });
  }
}

// ---------------------------------------------------------------------------
// composition + forbidden asset checks
// ---------------------------------------------------------------------------

function findComposition(doc) {
  const nodes = [];
  walk(doc.root, (node) => {
    if (Object.prototype.hasOwnProperty.call(node.attrs, 'data-composition-id')) nodes.push(node);
  });
  return nodes;
}

function evaluateComposition(doc, options, html) {
  const nodes = findComposition(doc);
  if (!nodes.length) {
    addHit('D0', 'D0:missing', {
      where: 'document',
      note: 'add [data-composition-id="main"] to the render root',
    });
    const fromWindow = /window\.__duration\s*=\s*([\d.]+)/.exec(html);
    const fallback = options.duration || parseFloat(fromWindow?.[1] || '0');
    if (!(fallback > 0)) {
      addHit('D1', 'D1:missing', {
        where: 'document',
        note: 'set data-duration on the composition root (or window.__duration)',
      });
    }
  } else {
    const main = nodes.find((node) => node.attrs['data-composition-id'] === 'main') || nodes[0];
    let duration = parseFloat(main.attrs['data-duration']);
    if (!(duration > 0)) {
      const fromWindow = /window\.__duration\s*=\s*([\d.]+)/.exec(html);
      const fromTimeline = /window\.__timelines[\s\S]{0,2000}?duration\s*:\s*([\d.]+)/.exec(html);
      duration = parseFloat(fromWindow?.[1] || fromTimeline?.[1] || '0');
    }
    if (options.duration > 0) duration = options.duration;
    if (!(duration > 0)) {
      addHit('D1', 'D1:missing', {
        where: selectorOf(main),
        line: main.line,
        note: 'set data-duration on the composition root (or window.__duration)',
      });
    }
    if (nodes.length > 1) {
      addHit('D0', 'D0:multiple', {
        where: 'document',
        note: `${nodes.length} composition roots; the renderer expects exactly one`,
        severity: 'WARN',
      });
    }
    const width = parseFloat(main.attrs['data-width']) || options.width;
    const height = parseFloat(main.attrs['data-height']) || options.height;
    if (width > 0 && height > 0) {
      const aspect = width / height;
      if (Math.abs(aspect - 9 / 16) > 0.06) {
        addHit('D2', 'D2:aspect', {
          where: selectorOf(main),
          line: main.line,
          note: `${width}x${height} is ${aspect.toFixed(3)}, expected 9:16 (0.5625)`,
        });
      }
    } else {
      addHit('D2', 'D2:missing-size', {
        where: selectorOf(main),
        line: main.line,
        note: 'add data-width/data-height for a deterministic frame size',
      });
    }
    return { node: main, duration: duration > 0 ? duration : 0, width, height, count: nodes.length };
  }
  return { node: null, duration: options.duration > 0 ? options.duration : 0, width: options.width, height: options.height, count: 0 };
}

function localPath(fromFile, ref) {
  if (!ref || /^(https?:|data:|blob:|file:|#)/i.test(ref)) return null;
  const clean = ref.split(/[?#]/)[0];
  if (!clean) return null;
  return path.resolve(path.dirname(fromFile), clean);
}

function scanForbidden(htmlPath, html, doc) {
  const sources = [{ name: htmlPath, text: html }];
  for (const script of doc.scripts) {
    const file = localPath(htmlPath, script.src);
    if (file && fs.existsSync(file)) sources.push({ name: file, text: fs.readFileSync(file, 'utf8').slice(0, 2_000_000) });
  }
  for (const link of doc.links) {
    const file = localPath(htmlPath, link.href);
    if (file && fs.existsSync(file)) sources.push({ name: file, text: fs.readFileSync(file, 'utf8').slice(0, 2_000_000) });
  }
  for (const source of sources) {
    const re = new RegExp(RX.forbiddenGsap.source, 'gi');
    for (const match of source.text.matchAll(re)) {
      addHit('G5', 'G5:' + source.name + ':' + match.index, {
        snippet: path.basename(source.name),
        where: source.name,
        line: hitLine(source.text, match.index),
        note: 'runtime/vendor/gsap is proprietary survey material; never copy it into a build',
      });
    }
  }
}

// ---------------------------------------------------------------------------
// optional CDP scan
// ---------------------------------------------------------------------------

function findChrome() {
  if (process.env.CHROME_PATH && fs.existsSync(process.env.CHROME_PATH)) return process.env.CHROME_PATH;
  const candidates = [
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Chromium.app/Contents/MacOS/Chromium',
    '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
  ];
  for (const candidate of candidates) if (fs.existsSync(candidate)) return candidate;
  for (const name of ['google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser', 'chrome']) {
    const result = spawnSync('which', [name], { encoding: 'utf8' });
    if (result.status === 0 && result.stdout.trim()) return result.stdout.trim();
  }
  return null;
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function launchChrome(executable) {
  const userDir = fs.mkdtempSync(path.join(os.tmpdir(), 'qa-cdp-'));
  const proc = spawn(executable, [
    '--headless=new',
    '--disable-gpu',
    '--no-first-run',
    '--no-default-browser-check',
    '--allow-file-access-from-files',
    '--hide-scrollbars',
    '--remote-debugging-port=0',
    '--user-data-dir=' + userDir,
    'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe'] });

  const wsUrl = await new Promise((resolve, reject) => {
    let buffer = '';
    const timer = setTimeout(() => reject(new Error('Chrome did not expose a CDP endpoint')), 15000);
    proc.stderr.on('data', (chunk) => {
      buffer += chunk.toString();
      const match = /DevTools listening on (ws:\/\/\S+)/.exec(buffer);
      if (match) {
        clearTimeout(timer);
        resolve(match[1]);
      }
    });
    proc.once('error', (error) => {
      clearTimeout(timer);
      reject(error);
    });
    proc.once('exit', (code) => {
      clearTimeout(timer);
      reject(new Error('Chrome exited before CDP was ready (' + code + ')'));
    });
  });
  return { proc, wsUrl, userDir };
}

class Cdp {
  constructor(socket) {
    this.socket = socket;
    this.seq = 0;
    this.pending = new Map();
    socket.addEventListener('message', (event) => {
      let message;
      try {
        message = JSON.parse(String(event.data));
      } catch {
        return;
      }
      if (!message.id || !this.pending.has(message.id)) return;
      const pending = this.pending.get(message.id);
      this.pending.delete(message.id);
      clearTimeout(pending.timer);
      if (message.error) pending.reject(new Error(message.error.message || 'CDP error'));
      else pending.resolve(message.result || {});
    });
  }

  static connect(url) {
    return new Promise((resolve, reject) => {
      const socket = new WebSocket(url);
      const timer = setTimeout(() => reject(new Error('CDP websocket timed out')), 15000);
      socket.addEventListener('open', () => {
        clearTimeout(timer);
        resolve(new Cdp(socket));
      });
      socket.addEventListener('error', () => {
        clearTimeout(timer);
        reject(new Error('CDP websocket failed'));
      });
    });
  }

  send(method, params = {}, sessionId = undefined) {
    const id = ++this.seq;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error('CDP ' + method + ' timed out'));
      }, 30000);
      this.pending.set(id, { resolve, reject, timer });
      this.socket.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
    });
  }

  close() {
    try {
      this.socket.close();
    } catch {
      // ignore
    }
  }
}

const PAGE_SCAN = String.raw`(async (t) => {
  const raf = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  try {
    if (typeof window.__seek === 'function') await window.__seek(t);
    else if (window.__timelines && typeof window.__timelines === 'object') {
      for (const name of Object.keys(window.__timelines)) {
        const tl = window.__timelines[name];
        if (tl && typeof tl.seek === 'function') { try { tl.pause(); tl.seek(t, false); } catch (e) {} }
      }
    } else if (window.gsap && window.gsap.globalTimeline) {
      window.gsap.globalTimeline.pause(); window.gsap.globalTimeline.seek(t, false);
    }
    for (const a of (document.getAnimations ? document.getAnimations() : [])) {
      if (typeof CSSTransition !== 'undefined' && a instanceof CSSTransition) continue;
      try { a.pause(); a.currentTime = t * 1000; } catch (e) {}
    }
  } catch (e) {}
  await raf();
  const W = innerWidth, H = innerHeight;
  const cs = (el) => getComputedStyle(el);
  const rgba = (value) => {
    let m = /^rgba?\(([^)]+)\)/.exec(value || '');
    if (m) { const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(parseFloat); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; }
    m = /^#([0-9a-f]{6})$/i.exec(value || '');
    if (m) { const h = m[1]; return [parseInt(h.slice(0,2),16), parseInt(h.slice(2,4),16), parseInt(h.slice(4,6),16), 1]; }
    return [0, 0, 0, 0];
  };
  const hidden = (el) => { for (let n = el; n && n !== document.documentElement; n = n.parentElement) { const s = cs(n); if (s.display === 'none' || s.visibility === 'hidden') return true; } return false; };
  const opac = (el) => { let o = 1; for (let n = el; n && n.nodeType === 1; n = n.parentElement) o *= parseFloat(cs(n).opacity) || 1; return o; };
  const surface = (el) => { for (let n = el; n && n !== document.body; n = n.parentElement) if (n.hasAttribute && n.hasAttribute('data-ui')) return n; return null; };
  const blocks = [], shapes = [];
  const groups = new Map();
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = tw.nextNode(); n; n = tw.nextNode()) {
    const parent = n.parentElement;
    if (!parent || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|TITLE)$/.test(parent.tagName)) continue;
    const text = n.textContent.replace(/\s+/g, ' ').trim();
    if (!text || hidden(parent) || opac(parent) < 0.05) continue;
    const range = document.createRange(); range.selectNodeContents(n);
    const rects = [...range.getClientRects()].filter((r) => r.width > 0.5 && r.height > 0.5);
    if (!rects.length) continue;
    let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const r of rects) { x0 = Math.min(x0, r.left); y0 = Math.min(y0, r.top); x1 = Math.max(x1, r.right); y1 = Math.max(y1, r.bottom); }
    if (x1 < 0 || y1 < 0 || x0 > W || y0 > H) continue;
    let block = parent;
    while (block.parentElement && block !== document.body && /^(inline|contents)$/.test(cs(block).display)) block = block.parentElement;
    const group = groups.get(block) || { block, parts: [], x0: 1e9, y0: 1e9, x1: -1e9, y1: -1e9 };
    group.parts.push(text);
    group.x0 = Math.min(group.x0, x0); group.y0 = Math.min(group.y0, y0);
    group.x1 = Math.max(group.x1, x1); group.y1 = Math.max(group.y1, y1);
    groups.set(block, group);
  }
  for (const group of groups.values()) {
    const s = cs(group.block), text = group.parts.join(' ').replace(/\s+([.,;:!?])/g, '$1').trim();
    if (!text) continue;
    const fs = parseFloat(s.fontSize) || 16;
    const letters = text.replace(/[^A-Za-z]/g, '');
    const lsRaw = s.letterSpacing === 'normal' ? 0 : parseFloat(s.letterSpacing) || 0;
    blocks.push({
      text, tag: group.block.tagName.toLowerCase(), classes: String(group.block.className || ''),
      x0: group.x0 / W, y0: group.y0 / H, x1: group.x1 / W, y1: group.y1 / H,
      fs: fs / H, up: s.textTransform === 'uppercase' || (letters.length >= 3 && letters === letters.toUpperCase()),
      ls: fs ? lsRaw / fs : 0, mono: /mono|menlo|courier|consolas/i.test(s.fontFamily),
      color: rgba(s.color), ui: !!surface(group.block),
    });
  }
  for (const el of document.body.querySelectorAll('*')) {
    const tag = el.tagName.toLowerCase();
    if (/^(script|style|noscript|template|br|source|track|link|meta)$/.test(tag) || hidden(el)) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width < 1 || rect.height < 1 || rect.right < 0 || rect.bottom < 0 || rect.left > W || rect.top > H) continue;
    const s = cs(el), bg = rgba(s.backgroundColor);
    const media = /^(img|video|canvas|svg|picture|iframe)$/.test(tag) || /url\(/.test(s.backgroundImage || '');
    const bw = parseFloat(s.borderTopWidth) || 0;
    const filled = bg[3] * (opac(el) || 1) >= 0.05 || (s.backgroundImage && s.backgroundImage !== 'none');
    if (!filled && !media && bw < 1) continue;
    shapes.push({
      tag, classes: String(el.className || ''), x0: rect.left / W, y0: rect.top / H, x1: rect.right / W, y1: rect.bottom / H,
      w: rect.width, h: rect.height, alpha: bg[3], border: bw >= 1, media, ui: !!surface(el),
      radius: parseFloat(s.borderTopLeftRadius) || 0,
    });
    if (shapes.length > 2500) break;
  }
  return JSON.stringify({ W, H, blocks, shapes });
})`;

function dynamicHits(samples, viewport) {
  const times = samples.map((sample) => sample.t);
  const blocksBySample = samples.map((sample) => sample.data.blocks);
  const shapesBySample = samples.map((sample) => sample.data.shapes);
  const stable = (block, index) => {
    const other = samples[index + 1] ? blocksBySample[index + 1] : null;
    if (!other) return true;
    return other.some((candidate) => candidate.text === block.text && Math.abs(candidate.x0 - block.x0) < 0.01 && Math.abs(candidate.y0 - block.y0) < 0.01);
  };
  const meta = RX.meta, version = RX.version;

  blocksBySample.forEach((blocks, index) => {
    const t = times[index];
    for (const block of blocks) {
      if (block.ui) continue;
      const cx = (block.x0 + block.x1) / 2, cy = (block.y0 + block.y1) / 2;
      const small = block.fs <= 0.04;
      const corner = (cx < 0.2 || cx > 0.8) && (cy < 0.14 || cy > 0.86);
      const edge = block.y1 < 0.07 || block.y0 > 0.93 || block.x1 < 0.05 || block.x0 > 0.95;
      if (small && stable(block, index) && (corner || edge)) {
        addHit('C1', 'C1:' + block.text, {
          text: block.text, snippet: block.tag + '.' + block.classes, bbox: [r2(block.x0), r2(block.y0), r2(block.x1), r2(block.y1)],
          note: corner ? 'small text held in a corner zone' : 'small text held in an outer strip', times: [t],
        });
      }
      if (block.up && block.ls >= 0.05 && block.fs <= 0.045 && block.text.replace(/[^A-Za-z]/g, '').length >= 2) {
        addHit('C2', 'C2:' + block.text, { text: block.text, snippet: block.tag + '.' + block.classes, times: [t], note: 'letter-spacing ' + block.ls.toFixed(2) + 'em' });
      }
      if (block.fs <= 0.06 && (RX.counterNum.test(block.text) || RX.counterWord.test(block.text) || (block.fs <= 0.05 && RX.counterBare.test(block.text))) && !/^\s*24\s*\/\s*7\b/.test(block.text)) {
        addHit('C3', 'C3:' + block.text, { text: block.text, snippet: block.tag + '.' + block.classes, times: [t] });
      }
      if ((meta.test(block.text) && block.fs <= 0.06) || (version.test(block.text) && block.fs <= 0.04)) {
        addHit('C4', 'C4:' + block.text, { text: block.text, snippet: block.tag + '.' + block.classes, times: [t] });
      }
      if (RX.greeting.test(block.text)) addHit('V1', 'V1:' + block.text, { text: block.text, snippet: block.tag + '.' + block.classes, times: [t] });
      if (RX.labelValue.test(block.text) && !meta.test(block.text)) addHit('V2', 'V2:' + block.text, { text: block.text, snippet: block.tag + '.' + block.classes, times: [t] });
      if (block.color[3] >= 0.5 && ZINC.some((zinc) => Math.hypot(block.color[0] - zinc[0], block.color[1] - zinc[1], block.color[2] - zinc[2]) <= 10)) {
        addHit('V4', 'V4:' + block.text, { text: block.text, snippet: block.tag + '.' + block.classes, times: [t] });
      }
    }
  });

  shapesBySample.forEach((shapes, index) => {
    const t = times[index];
    for (const shape of shapes) {
      if (shape.ui || shape.media) continue;
      const w = shape.x1 - shape.x0, h = shape.y1 - shape.y0, cy = (shape.y0 + shape.y1) / 2;
      if (w >= 0.6 && h <= 0.14 && (cy < 0.12 || cy > 0.88) && (shape.alpha >= 0.1 || shape.border) && !(w >= 0.9 && h >= 0.9)) {
        addHit('C6', 'C6:bar:' + shape.tag + '.' + shape.classes, {
          snippet: shape.tag + '.' + shape.classes, times: [t], note: 'full-width bar in the ' + (cy < 0.5 ? 'top' : 'bottom') + ' band',
          bbox: [r2(shape.x0), r2(shape.y0), r2(shape.x1), r2(shape.y1)],
        });
      } else if (w >= 0.5 && shape.h <= 4 && (cy < 0.14 || cy > 0.86)) {
        addHit('C6', 'C6:rule:' + shape.tag + '.' + shape.classes, { snippet: shape.tag + '.' + shape.classes, times: [t], note: 'hairline rule in the ' + (cy < 0.5 ? 'top' : 'bottom') + ' band' });
      }
    }
  });

  // P1: a thin non-UI bar that grows across at least three samples.
  const series = new Map();
  shapesBySample.forEach((shapes, index) => {
    for (const shape of shapes) {
      if (shape.ui || shape.media || !(shape.h <= 0.016 * viewport.height) || shape.w < 2 || !(shape.alpha >= 0.2 || shape.border)) continue;
      const key = shape.tag + '.' + shape.classes + ':' + r2(shape.y0) + ':' + r2(shape.x0);
      const list = series.get(key) || [];
      list.push({ t: times[index], width: shape.x1 - shape.x0 });
      series.set(key, list);
    }
  });
  for (const [key, list] of series) {
    if (list.length < 3) continue;
    const widths = list.map((item) => item.width);
    const grow = Math.max(...widths) - Math.min(...widths);
    let up = 0, down = 0;
    for (let i = 1; i < widths.length; i += 1) {
      if (widths[i] > widths[i - 1] + 0.002) up += 1;
      else if (widths[i] < widths[i - 1] - 0.002) down += 1;
    }
    if (grow >= 0.08 && up >= 2 && down <= Math.floor(up / 3)) {
      addHit('P1', 'P1:grow:' + key, {
        snippet: key.split(':')[0], times: list.map((item) => item.t),
        note: `thin bar grows ${r2(Math.min(...widths))} -> ${r2(Math.max(...widths))} of W`,
      });
    }
  }

  const kinds = new Set();
  for (const rule of ['V1', 'V2', 'V4']) if (RULE[rule].hits.length) kinds.add(rule);
  if (kinds.size >= 2) {
    addHit('V5', 'V5:page:' + [...kinds].sort().join('+'), {
      text: [...kinds].sort().join(', '), snippet: 'page level', times: times.slice(0, 4),
      note: 'kinds: ' + [...kinds].sort().join(', '),
    });
  }
}

async function runCdp(htmlPath, options, composition) {
  const executable = findChrome();
  if (!executable) throw new Error('no Chrome/Chromium executable found (set CHROME_PATH)');
  const browser = await launchChrome(executable);
  let cdp = null;
  try {
    cdp = await Cdp.connect(browser.wsUrl);
    const { targetId } = await cdp.send('Target.createTarget', { url: pathToFileURL(htmlPath).href });
    const { sessionId } = await cdp.send('Target.attachToTarget', { targetId, flatten: true });
    await cdp.send('Page.enable', {}, sessionId);
    await cdp.send('Runtime.enable', {}, sessionId);
    await delay(900);

    const duration = composition.duration > 0 ? composition.duration : 10;
    let times = options.times;
    if (!times || !times.length) {
      const count = Math.max(6, Math.min(18, Math.round(duration * 1.5)));
      times = Array.from({ length: count }, (_, index) => +(((index + 0.5) * duration) / count).toFixed(2));
    }
    const samples = [];
    for (const t of times) {
      const evaluate = async (at) => {
        const response = await cdp.send('Runtime.evaluate', {
          expression: `${PAGE_SCAN}(${Number(at)})`,
          awaitPromise: true,
          returnByValue: true,
        }, sessionId);
        if (response.exceptionDetails) throw new Error(response.exceptionDetails.text || 'page scan failed');
        return JSON.parse(response.result.value);
      };
      const first = await evaluate(t);
      const secondTime = t + 0.1 <= duration ? t + 0.1 : Math.max(0, t - 0.1);
      const second = await evaluate(secondTime);
      samples.push({ t, data: first });
      samples.push({ t: secondTime, data: second });
    }
    const viewport = {
      width: composition.width || samples[0]?.data.W || options.width,
      height: composition.height || samples[0]?.data.H || options.height,
    };
    dynamicHits(samples, viewport);
    return { mode: 'cdp', samples: times.length, executable };
  } finally {
    try {
      cdp?.close();
    } catch {
      // ignore
    }
    try {
      browser.proc.kill('SIGKILL');
    } catch {
      // ignore
    }
    try {
      fs.rmSync(browser.userDir, { recursive: true, force: true });
    } catch {
      // ignore
    }
  }
}

// ---------------------------------------------------------------------------
// CLI
// ---------------------------------------------------------------------------

function parseCli(argv) {
  const options = {
    pos: [],
    json: false,
    cdp: false,
    requireCdp: false,
    duration: 0,
    width: 1080,
    height: 1920,
    times: null,
    help: false,
  };
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    if (arg === '--help' || arg === '-h') options.help = true;
    else if (arg === '--json') options.json = true;
    else if (arg === '--cdp') options.cdp = true;
    else if (arg === '--require-cdp') options.requireCdp = options.cdp = true;
    else if (arg === '--duration' || arg === '--width' || arg === '--height' || arg === '--times') {
      const value = argv[++index];
      if (value === undefined) fail2(`${arg} needs a value`);
      if (arg === '--times') {
        options.times = value.split(',').map((part) => Number(part.trim())).filter((number) => Number.isFinite(number) && number >= 0);
        if (!options.times.length) fail2('--times needs numbers like 0.5,2');
      } else {
        const number = Number(value);
        if (!Number.isFinite(number) || number <= 0) fail2(`${arg} must be a positive number`);
        options[arg.slice(2)] = number;
      }
    } else if (arg.startsWith('--')) {
      fail2('unknown option: ' + arg);
    } else {
      options.pos.push(arg);
    }
  }
  if (options.help) return options;
  if (!options.pos[0]) fail2('usage: node scripts/qa_dom_lint.mjs <index.html> [--json] [--cdp]');
  return options;
}

function help() {
  console.log(`qa_dom_lint.mjs - static (or CDP) anti-slop lint for a HyperFrames build

Usage:
  node scripts/qa_dom_lint.mjs <index.html> [--json] [--duration S]
       [--width W --height H] [--times 0.5,2,4] [--cdp] [--require-cdp]

Default checks read HTML/CSS statically: composition root/duration, C1 corner
labels, C2 tracked caps, C3 chapter counters, C4 metadata, C6 header bars,
P1 progress bars, V1/V2/V4/V5 vibe-coded UI, and forbidden runtime/vendor/gsap.
--cdp adds computed-style checks through headless Chrome when it is installed.
Exit: 0 PASS (warnings allowed), 1 FAIL, 2 bad usage/runtime.`);
}

async function main() {
  const options = parseCli(process.argv.slice(2));
  if (options.help) {
    help();
    return 0;
  }
  const source = options.pos[0];
  if (!fs.existsSync(source)) fail2('input not found: ' + source);
  const htmlPath = path.resolve(source);
  if (!fs.statSync(htmlPath).isFile()) fail2('input is not a file: ' + htmlPath);
  const html = fs.readFileSync(htmlPath, 'utf8');
  const doc = parseHtml(html);

  const composition = evaluateComposition(doc, options, html);
  evaluateStatic(doc, options);
  scanForbidden(htmlPath, html, doc);

  let mode = 'static';
  let cdpError = null;
  let cdpSamples = 0;
  if (options.cdp) {
    try {
      const result = await runCdp(htmlPath, options, composition);
      mode = result.mode;
      cdpSamples = result.samples;
    } catch (error) {
      cdpError = error.message;
      if (options.requireCdp) fail2('CDP scan required but failed: ' + error.message);
      console.error('warn: CDP scan unavailable, using static result (' + error.message + ')');
    }
  }

  const rules = Object.values(RULE).map((rule) => {
    rule.hits.sort((a, b) => (a.line || 0) - (b.line || 0) || String(a.key).localeCompare(String(b.key)));
    return { id: rule.id, name: rule.name, severity: rule.severity, status: statusFor(rule), hits: rule.hits };
  });
  const failed = rules.filter((rule) => rule.status === 'FAIL').map((rule) => rule.id);
  const warnings = rules.filter((rule) => rule.status === 'WARN').map((rule) => rule.id);
  const report = {
    schema: 'relativ.qa_dom_lint/1',
    tool: 'scripts/qa_dom_lint.mjs',
    file: htmlPath,
    mode,
    cdp_samples: cdpSamples,
    cdp_error: cdpError,
    width: composition.width || options.width,
    height: composition.height || options.height,
    duration: composition.duration || options.duration,
    gate: failed.length ? 'FAIL' : 'PASS',
    failed,
    warnings,
    rules,
  };

  if (options.json) {
    console.log(JSON.stringify(report, null, 2));
  } else {
    console.log(`qa_dom_lint.mjs ${htmlPath}  ${report.width}x${report.height}  duration ${report.duration || '?'}s  mode ${mode}`);
    for (const rule of rules) {
      console.log(`${rule.id.padEnd(3)} ${rule.name.padEnd(42, '.')} ${rule.status}${rule.hits.length ? `  (${rule.hits.length})` : ''}`);
      for (const hit of rule.hits.slice(0, 6)) {
        const where = hit.where && hit.where !== hit.snippet ? `  ${hit.where}` : '';
        console.log(`    ${hit.text ? JSON.stringify(hit.text.slice(0, 70)) + '  ' : ''}${hit.snippet || ''}${where}${hit.line ? ':' + hit.line : ''}${hit.note ? '\n      ' + hit.note : ''}`);
      }
      if (rule.hits.length > 6) console.log(`    ... ${rule.hits.length - 6} more (use --json)`);
    }
    if (cdpError) console.log('note: ' + cdpError);
    console.log(`GATE G5: ${report.gate}${failed.length ? `  (${failed.join(', ')})` : ''}   (a lead, not a verdict: text inside images/canvas is not seen)`);
  }
  return report.gate === 'FAIL' ? 1 : 0;
}

main()
  .then((code) => {
    process.exitCode = code;
  })
  .catch((error) => {
    console.error('error: ' + (error && error.message ? error.message : error));
    process.exitCode = 2;
  });
