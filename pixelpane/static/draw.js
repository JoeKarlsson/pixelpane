// Draw and Animate pages (one page, two modes, picked by the path). You draw pixels on
// a canvas the size of the board's drawings; while "Live on the board" is on, every
// change goes to PUT /api/sketch and the board shows it at once. $, api, send, toast,
// el and btn come from common.js.
const ANIM = location.pathname.startsWith('/animate');
const STORE = ANIM ? 'pixelpane-animate' : 'pixelpane-draw';
// PICO-8's sixteen, which read well on LEDs, plus white-ish and a hot pink
const PALETTE = ['#000000', '#1d2b53', '#7e2553', '#008751', '#ab5236', '#5f574f', '#c2c3c7', '#fff1e8',
  '#ff004d', '#ffa300', '#ffec27', '#00e436', '#29adff', '#83769c', '#ff77a8', '#ffccaa'];

let W = 32, H = 32;
let frames = [], cur = 0, ms = 125;
let tool = 'pen', color = [255, 0, 77];
const undoStack = [], redoStack = [];
const cv = $('#canvas'), g = cv.getContext('2d');

const blank = () => new Uint8ClampedArray(W * H * 3);
const hex = c => '#' + c.map(v => v.toString(16).padStart(2, '0')).join('');
const unhex = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));

function b64(bytes) {
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}
const unb64 = s => Uint8ClampedArray.from(atob(s), ch => ch.charCodeAt(0));

// --- drawing ---------------------------------------------------------------------

function render(i = cur, onion = ANIM && $('#onion').checked) {
  const img = g.createImageData(W, H), f = frames[i], n = frames.length;
  // onion skin: the frame before (the last one, before the first: it's a loop) shows
  // through black as a teal ghost, so it never looks like part of your drawing
  const under = onion && n > 1 ? frames[(i - 1 + n) % n] : null;
  for (let p = 0, j = 0; p < f.length; p += 3, j += 4) {
    if (f[p] || f[p + 1] || f[p + 2]) {
      img.data[j] = f[p]; img.data[j + 1] = f[p + 1]; img.data[j + 2] = f[p + 2];
    } else if (under && (under[p] || under[p + 1] || under[p + 2])) {
      const l = Math.max(140, (under[p] + under[p + 1] + under[p + 2]) / 3);
      img.data[j] = l * .15; img.data[j + 1] = l * .45; img.data[j + 2] = l * .5;
    }
    img.data[j + 3] = 255;
  }
  g.putImageData(img, 0, 0);
}

function setPx(x, y, c) {
  if (x < 0 || y < 0 || x >= W || y >= H) return;
  const i = (y * W + x) * 3, f = frames[cur];
  f[i] = c[0]; f[i + 1] = c[1]; f[i + 2] = c[2];
}

// Opacity: paint mixes with what's there (over black, a dimmer color; an LED can't be
// see-through). Each pixel takes paint once per stroke, so going over it doesn't build up.
const alpha = () => +$('#alpha').value / 100;
const mix = (under, c, a) => c.map((v, k) => Math.round(under[k] * (1 - a) + v * a));
let painted = new Set();

function paint(x, y, c) {
  if (x < 0 || y < 0 || x >= W || y >= H || painted.has(y * W + x)) return;
  painted.add(y * W + x);
  const i = (y * W + x) * 3, f = frames[cur];
  setPx(x, y, mix([f[i], f[i + 1], f[i + 2]], c, alpha()));
}

function dab(x, y) {
  const s = +$('#size').value, o = Math.floor((s - 1) / 2), c = tool === 'eraser' ? [0, 0, 0] : color;
  for (let dy = 0; dy < s; dy++) for (let dx = 0; dx < s; dx++) {
    paint(x - o + dx, y - o + dy, c);
    if ($('#mirror').checked) paint(W - 1 - (x - o + dx), y - o + dy, c);
  }
}

function line(x0, y0, x1, y1) {   // Bresenham, so a fast stroke has no gaps
  const dx = Math.abs(x1 - x0), dy = -Math.abs(y1 - y0), sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1;
  let err = dx + dy;
  for (;;) {
    dab(x0, y0);
    if (x0 === x1 && y0 === y1) return;
    const e2 = 2 * err;
    if (e2 >= dy) { err += dy; x0 += sx; }
    if (e2 <= dx) { err += dx; y0 += sy; }
  }
}

function fill(x, y) {
  const f = frames[cur], at = (x, y) => (y * W + x) * 3, i0 = at(x, y);
  const want = [f[i0], f[i0 + 1], f[i0 + 2]], c = mix(want, color, alpha());
  if (want.every((v, k) => v === c[k])) return;
  const stack = [[x, y]];
  while (stack.length) {
    const [px, py] = stack.pop();
    if (px < 0 || py < 0 || px >= W || py >= H) continue;
    const i = at(px, py);
    if (f[i] !== want[0] || f[i + 1] !== want[1] || f[i + 2] !== want[2]) continue;
    setPx(px, py, c);
    stack.push([px + 1, py], [px - 1, py], [px, py + 1], [px, py - 1]);
  }
}

function pick(x, y) {
  const i = (y * W + x) * 3, f = frames[cur];
  setColor([f[i], f[i + 1], f[i + 2]]);
  setTool('pen');
}

function cell(e) {
  const r = cv.getBoundingClientRect();
  return [Math.min(W - 1, Math.max(0, Math.floor((e.clientX - r.left) / r.width * W))),
          Math.min(H - 1, Math.max(0, Math.floor((e.clientY - r.top) / r.height * H)))];
}

// One click, tap or Space: the current tool at one cell. Pen and eraser start a stroke there.
function use(x, y) {
  stopPlaying();
  if (tool === 'picker') return pick(x, y);
  snapshot();
  painted = new Set();
  if (tool === 'fill') fill(x, y); else dab(x, y);
  changed();
}

let last = null;
cv.addEventListener('pointerdown', e => {
  e.preventDefault();
  const [x, y] = cell(e);
  moveCursor(x, y, true);
  use(x, y);
  if (tool === 'pen' || tool === 'eraser') { cv.setPointerCapture(e.pointerId); last = [x, y]; }
});
cv.addEventListener('pointermove', e => {
  if (!last) return;
  const [x, y] = cell(e);
  if (x === last[0] && y === last[1]) return;
  line(last[0], last[1], x, y); last = [x, y]; changed();
});
const endStroke = () => { last = null; };
cv.addEventListener('pointerup', endStroke);
cv.addEventListener('pointercancel', endStroke);

// Keyboard drawing: the arrow keys move a cursor cell, Space uses the tool there.
let kx = 0, ky = 0;
function moveCursor(x, y, quiet) {
  kx = Math.min(W - 1, Math.max(0, x)); ky = Math.min(H - 1, Math.max(0, y));
  $('#wrap').style.setProperty('--kx', kx); $('#wrap').style.setProperty('--ky', ky);
  if (!quiet) $('#cursorpos').textContent = `Column ${kx + 1}, row ${ky + 1}`;
}
const STEPS = {arrowleft: [-1, 0], arrowright: [1, 0], arrowup: [0, -1], arrowdown: [0, 1]};
cv.addEventListener('keydown', e => {
  if (e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;   // Shift+arrows still move frames
  const step = STEPS[e.key.toLowerCase()];
  if (step) { e.preventDefault(); moveCursor(kx + step[0], ky + step[1]); }
  else if (e.key === ' ') { e.preventDefault(); if (!e.repeat) use(kx, ky); }   // a held Space doesn't fill the undo list
});

// --- undo -------------------------------------------------------------------------

const copy = () => ({frames: frames.map(f => f.slice()), cur});
function snapshot() {
  undoStack.push(copy()); redoStack.length = 0;
  if (undoStack.length > 40) undoStack.shift();
}
function restore(from, to) {
  if (!from.length) return;
  to.push(copy());
  ({frames, cur} = from.pop());
  changed(true);
}
$('#undo').onclick = () => restore(undoStack, redoStack);
$('#redo').onclick = () => restore(redoStack, undoStack);
$('#clear').onclick = () => { snapshot(); frames[cur] = blank(); changed(); };

// --- tools and colors ------------------------------------------------------------

function setTool(t) {
  tool = t;
  document.querySelectorAll('[data-tool]').forEach(b => setPressed(b, b.dataset.tool === t));
  cv.dataset.tool = t;
}
document.querySelectorAll('[data-tool]').forEach(b => b.onclick = () => setTool(b.dataset.tool));

function setColor(c) {
  color = c; $('#color').value = hex(c);
  document.querySelectorAll('.swatch').forEach(s => setPressed(s, s.dataset.color === hex(c)));
  if (tool === 'eraser') setTool('pen');
}
$('#color').oninput = e => setColor(unhex(e.target.value));
$('#palette').replaceChildren(...PALETTE.map(h => {
  const s = btn('', () => setColor(unhex(h)), 'swatch', '', h);
  s.dataset.color = h; s.style.setProperty('--sw', h);
  return s;
}));
$('#alpha').oninput = () => { $('#alphav').textContent = $('#alpha').value + '%'; };
$('#grid').onchange = () => $('#wrap').classList.toggle('grid', $('#grid').checked);

document.addEventListener('keydown', e => {
  if (e.defaultPrevented) return;   // the canvas used it
  if (e.target.matches('input:not([type=checkbox]):not([type=range]), select, textarea')) return;
  // Space and Enter belong to the focused control (tick a checkbox, press a button), not to Play
  if ((e.key === ' ' || e.key === 'Enter') && e.target.closest('button, input, select, textarea, summary, a[href]')) return;
  const k = e.key.toLowerCase();
  if (ANIM && (k === 'arrowleft' || k === 'arrowright') && !e.target.matches('[type=range]') && !(e.metaKey || e.ctrlKey || e.altKey)) {
    e.preventDefault();
    return (e.shiftKey ? (k === 'arrowleft' ? $('#fleft') : $('#fright')) : (k === 'arrowleft' ? $('#fprev') : $('#fnext'))).click();
  }
  if ((e.metaKey || e.ctrlKey) && k === 'z') { e.preventDefault(); return (e.shiftKey ? $('#redo') : $('#undo')).click(); }
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  // one-key shortcuts only on the canvas, the tools, the frames or nothing focused (WCAG 2.1.4)
  if (e.target !== document.body && !e.target.closest('#canvas, .tools, #framebox')) return;
  const keys = {b: () => setTool('pen'), e: () => setTool('eraser'), f: () => setTool('fill'), i: () => setTool('picker')};
  if (ANIM) Object.assign(keys, {n: () => $('#fadd').click(), d: () => $('#fdup').click(),
    ',': () => $('#fprev').click(), '.': () => $('#fnext').click(), ' ': () => $('#play').click()});
  if (keys[k]) { e.preventDefault(); keys[k](); }
});

// --- frames (Animate) -------------------------------------------------------------

function thumb(i) {
  const c = el('canvas', {width: W, height: H, className: 'fthumb'});
  const img = c.getContext('2d').createImageData(W, H), f = frames[i];
  for (let a = 0, b = 0; a < f.length; a += 3, b += 4) {
    img.data[b] = f[a]; img.data[b + 1] = f[a + 1]; img.data[b + 2] = f[a + 2]; img.data[b + 3] = 255;
  }
  c.getContext('2d').putImageData(img, 0, 0);
  return c;
}
function drawStrip() {
  if (!ANIM) return;
  $('#strip').replaceChildren(...frames.map((_, i) => {
    const b = btn('', () => select(i), i === cur ? 'frame on' : 'frame', 'frame-' + i, `Frame ${i + 1}`);
    if (i === cur) b.setAttribute('aria-current', 'true');
    b.append(thumb(i), el('span', {textContent: i + 1}));
    return b;
  }));
  $('#fdel').disabled = frames.length < 2;
  $('#fleft').disabled = cur === 0;
  $('#fright').disabled = cur === frames.length - 1;
  $('#fpos').textContent = `${cur + 1} / ${frames.length}`;
  const strip = $('#strip'), b = strip.children[cur];   // keep this frame in view (sideways only)
  if (b && b.offsetLeft < strip.scrollLeft) strip.scrollLeft = b.offsetLeft;
  else if (b && b.offsetLeft + b.offsetWidth > strip.scrollLeft + strip.clientWidth) strip.scrollLeft = b.offsetLeft + b.offsetWidth - strip.clientWidth;
}
function select(i) {
  if (i < 0 || i >= frames.length) return;
  stopPlaying(); cur = i; render(); drawStrip();
}
function structural(fn) { stopPlaying(); snapshot(); fn(); changed(true); }

// --- examples (Animate) -----------------------------------------------------------

// Starting points that show how a loop is built. Each draws its frames on a 32x32 grid
// (scaled up on bigger boards): frame(i, n, dot) calls dot(x, y, [r, g, b]).
const EXAMPLES = {
  'Bouncing ball': {n: 10, ms: 70, frame(i, n, dot) {
    const h = Math.abs(Math.sin(Math.PI * i / n));   // height above the floor, 0..1
    const cy = 24 - 18 * h, squash = h < .15 ? 1.4 : 1;   // flattens where it hits the floor
    for (let x = 0; x < 32; x++) dot(x, 29, [95, 87, 79]);
    for (let x = -6; x <= 6; x++) if (Math.abs(x) < 3 + 3 * (1 - h)) dot(16 + x, 28, [40, 40, 48]);   // shadow
    for (let yy = -6; yy <= 6; yy++) for (let x = -7; x <= 7; x++) {
      const nx = x / (4.5 * squash), ny = yy / (4.5 / squash);
      if (nx * nx + ny * ny <= 1) dot(16 + x, Math.round(cy) + yy, nx < -.2 && ny < -.2 ? [255, 160, 190] : [255, 0, 77]);
    }
  }},
  'Heartbeat': {n: 6, ms: 110, frame(i, n, dot) {
    const s = [1, 1.18, 1.32, 1.18, 1, 1][i] * 9;
    for (let y = 0; y < 32; y++) for (let x = 0; x < 32; x++) {
      const u = (x - 15.5) / s, v = -(y - 15) / s;
      if ((u * u + v * v - 1) ** 3 - u * u * v ** 3 <= 0) dot(x, y, (u + .45) ** 2 + (v - .5) ** 2 < .04 ? [255, 170, 200] : [255, 0, 77]);
    }
  }},
  'Blinking face': {n: 8, ms: 160, frame(i, n, dot) {
    for (let y = 0; y < 32; y++) for (let x = 0; x < 32; x++) {
      const d = Math.hypot(x - 15.5, y - 15.5);
      if (d <= 13) dot(x, y, d > 12 ? [255, 163, 0] : [255, 236, 39]);
    }
    const shut = i === 6;   // one frame with closed eyes reads as a blink
    for (const ex of [10, 20]) {
      if (shut) for (let x = -2; x <= 1; x++) dot(ex + x, 13, [40, 30, 20]);
      else for (let y = 10; y <= 14; y++) for (let x = -1; x <= 0; x++) dot(ex + x, y, [40, 30, 20]);
    }
    for (let x = 9; x <= 22; x++) dot(x, Math.round(19 + 4 * Math.sin(Math.PI * (x - 9) / 13)), [171, 82, 54]);
  }},
  'Loading spinner': {n: 8, ms: 90, frame(i, n, dot) {
    for (let k = 0; k < 8; k++) {
      const a = (k / 8) * 2 * Math.PI, glow = ((k - i + 8) % 8) / 7;   // the head is brightest, the tail fades
      const cx = 16 + 10 * Math.cos(a), cy = 16 + 10 * Math.sin(a), c = [41, 173, 255].map(v => Math.round(v * (.15 + .85 * glow)));
      for (let y = -2; y <= 2; y++) for (let x = -2; x <= 2; x++) if (x * x + y * y <= 4) dot(Math.round(cx + x), Math.round(cy + y), c);
    }
  }},
  'Rainbow wave': {n: 12, ms: 80, frame(i, n, dot) {
    const colors = [[255, 0, 77], [255, 163, 0], [255, 236, 39], [0, 228, 54], [41, 173, 255], [131, 118, 156]];
    for (let x = 0; x < 32; x++) {
      const top = Math.round(12 + 5 * Math.sin(2 * Math.PI * (x / 32 + i / n)));
      colors.forEach((c, k) => { for (let y = 0; y < 2; y++) dot(x, top + 2 * k + y, c); });
    }
  }},
};

function exampleFrames(name) {
  const ex = EXAMPLES[name], k = Math.max(1, Math.floor(Math.min(W, H) / 32));
  const ox = Math.floor((W - 32 * k) / 2), oy = Math.floor((H - 32 * k) / 2);
  return Array.from({length: ex.n}, (_, i) => {
    const f = blank();
    ex.frame(i, ex.n, (x, y, c) => {
      if (x < 0 || y < 0 || x >= 32 || y >= 32) return;
      for (let dy = 0; dy < k; dy++) for (let dx = 0; dx < k; dx++) {
        const j = ((oy + y * k + dy) * W + ox + x * k + dx) * 3;
        f[j] = c[0]; f[j + 1] = c[1]; f[j + 2] = c[2];
      }
    });
    return f;
  });
}
function useExample(name, quiet) {
  const set = () => { frames = exampleFrames(name); cur = 0; ms = EXAMPLES[name].ms; $('#fps').value = Math.round(1000 / ms); showFps(); };
  if (quiet) return set();   // first visit: show it, but don't put it on the board until you edit
  structural(set);
  toast(`${name}: ${frames.length} frames. Press Play, then change it (Ctrl+Z undoes)`);
}
$('#fadd').onclick = () => frames.length < 64 ? structural(() => frames.splice(++cur, 0, blank())) : toast('64 frames at most');
$('#fdup').onclick = () => frames.length < 64 ? structural(() => frames.splice(cur + 1, 0, frames[cur++].slice())) : toast('64 frames at most');
$('#fdel').onclick = () => frames.length > 1 && structural(() => { frames.splice(cur, 1); cur = Math.min(cur, frames.length - 1); });
// ◀ ▶ step through the frames, round and round like the loop
$('#fprev').onclick = () => select((cur - 1 + frames.length) % frames.length);
$('#fnext').onclick = () => select((cur + 1) % frames.length);
const swap = d => cur + d >= 0 && cur + d < frames.length && structural(() => {
  [frames[cur], frames[cur + d]] = [frames[cur + d], frames[cur]]; cur += d;
});
$('#fleft').onclick = () => swap(-1);
$('#fright').onclick = () => swap(1);
$('#onion').onchange = () => {
  render();
  if ($('#onion').checked && frames.length < 2) toast('Onion skin shows the frame before this one. Add a frame (+ New) to see it');
};
const showFps = () => { $('#fpsv').textContent = $('#fps').value + ' fps'; ms = Math.round(1000 / +$('#fps').value); };
$('#fps').oninput = () => {
  showFps(); changed(true);
  if (player) { stopPlaying(); $('#play').click(); }   // keep playing, at the new speed
};

let player = null;
function stopPlaying() {
  if (!player) return;
  clearInterval(player.timer); player = null;
  setLabel($('#play'), 'Play'); render();
}
$('#play').onclick = () => {
  if (player) return stopPlaying();
  player = {i: cur, timer: setInterval(() => {
    player.i = (player.i + 1) % frames.length;
    render(player.i, false);
  }, ms)};
  setLabel($('#play'), 'Stop');
};

// --- the board ---------------------------------------------------------------------

// Sends at most one drawing at a time: changes made while one is on its way go in the next.
let dirty = false, inflight = false, saveTimer = null;
function changed(full) {
  render();
  if (full) drawStrip();
  else if (ANIM) $('#strip').children[cur]?.querySelector('canvas').replaceWith(thumb(cur));
  dirty = true; pump();
  clearTimeout(saveTimer); saveTimer = setTimeout(keep, 500);
}
const payload = () => ({width: W, height: H, ms, frames: (ANIM ? frames : [frames[cur]]).map(f => b64(Uint8Array.from(f)))});
async function pump() {
  if (!$('#live').checked || inflight || !dirty) return;
  dirty = false; inflight = true;
  try {
    await send('/api/sketch', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload())});
    showing(true);
  } catch (e) {
    $('#live').checked = false; status(`Not sent: ${e.message}`);
  } finally {
    inflight = false; setTimeout(pump, 40);
  }
}
// One button puts the drawing on the board (once, whether or not Live is on) or takes it off.
let onBoard = false;
$('#board').onclick = async () => {
  if (onBoard) {
    $('#live').checked = false;
    const sk = await api('/api/sketch');
    if (sk.showing) await api('/api/pin', 'DELETE');
    showing(false); toast('Back to the playlist');
  } else {
    stopPlaying();
    await send('/api/sketch', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload())});
    showing(true); toast($('#live').checked ? 'On the board' : 'On the board (edits stay here until you show it again)');
  }
};
$('#live').onchange = () => { if ($('#live').checked) { dirty = true; pump(); } else showing(onBoard); };
function status(t) { $('#livestat').textContent = t; }
function showing(on) {
  status(on ? 'Showing on the board' : $('#live').checked ? 'Not on the board yet: your next stroke shows it' : 'Not on the board');
  $('#livestat').classList.toggle('live', on);
  onBoard = on;
  setLabel($('#board'), on ? 'Stop showing' : 'Show on board');
  $('#board').classList.toggle('on', !on);
}

$('#save').onclick = async () => {
  stopPlaying();
  if (frames.every(f => !f.some(v => v))) return toast('Draw something first');
  const r = await api('/api/sketch/save', 'POST', {...payload(), name: $('#gname').value, category: $('#gcat').value || 'drawn'});
  toast(`Saved to the library as ${r.name}`);
};

// This browser keeps your work, so a reload doesn't lose it.
function keep() {
  try { localStorage.setItem(STORE, JSON.stringify({width: W, height: H, ms, cur, frames: frames.map(f => b64(Uint8Array.from(f)))})); } catch (e) {} // storage blocked or full (private window): drawing still works, a reload just starts over
}
function loadSaved(d) {
  if (!d || d.width !== W || d.height !== H || !d.frames?.length) return false;
  frames = d.frames.map(unb64); ms = d.ms || ms; cur = Math.min(d.cur || 0, frames.length - 1);
  return true;
}

async function init() {
  if (ANIM) {
    $('#drawtitle').textContent = 'Animate';
    $('#framebox').hidden = false;
    $('#examples').hidden = false;
    $('#examples').append(...Object.keys(EXAMPLES).map(name =>
      btn(name, () => useExample(name), '', 'example-' + name.toLowerCase().replace(/ /g, '-'))));
    $('#hint').textContent = 'Each frame is one step of the loop; the faint picture is the frame before. ' +
      'The examples above are good to pull apart: step through their frames to see what changes. ' +
      'The left and right arrow keys step through them (Shift moves this one), N adds a frame, D copies this one, Space plays. ' +
      'On the canvas, the arrow keys move a cursor and Space paints. With Live on, the board plays your loop as you edit it.';
  } else {
    $('#hint').textContent = 'With Live on, the board shows your drawing while you draw it, and stays on it until you press Stop showing. Show on board puts it back. ' +
      'B pen, E eraser, F fill, I picks a color, Ctrl+Z undoes. On the canvas, the arrow keys move a cursor and Space paints.';
  }
  const sk = await api('/api/sketch');
  [W, H] = sk.size;
  cv.width = W; cv.height = H;
  $('#wrap').style.setProperty('--cells', W);
  $('#preview').style.width = '160px';
  $('.panel').style.setProperty('--led', (160 / W) + 'px');
  let local = null; try { local = JSON.parse(localStorage.getItem(STORE)); } catch (e) {} // storage blocked or the saved copy is damaged: start from the board
  const board = sk.width === W && sk.height === H ? sk : null;
  // Draw picks up what's on the board (it may have been drawn on another phone); Animate
  // keeps your own loop, else starts from the board's if that's an animation.
  const ok = ANIM ? loadSaved(local) || (board?.frames.length > 1 && loadSaved(board))
    : (board?.frames.length === 1 && loadSaved(board)) || loadSaved(local);
  if (!ok && ANIM) useExample('Bouncing ball', true);
  else if (!ok) frames = [blank()];
  if (!ANIM) { frames = [frames[cur]]; cur = 0; }
  $('#fps').value = Math.max(1, Math.min(24, Math.round(1000 / ms))); showFps();
  setColor(color); setTool('pen');
  render(); drawStrip(); showing(sk.showing);
  cv.getBoundingClientRect();   // the first look is laid out, so nothing transitions into it
  document.documentElement.classList.remove('preload');
  const h = await api('/api/health');
  showStatus(h);
  // Live would replace a pin (ON AIR, a message) with the first stroke, so start with it off then
  if (h.pinned && !sk.showing) {
    $('#live').checked = false;
    status(`${String(h.pinned.scene || h.pinned).replace(/_/g, ' ').toUpperCase()} is pinned on the board: Live is off so drawing won't replace it`);
  }
}

// The preview streams only while it's on screen.
let previewOnScreen = true;
new IntersectionObserver(([e]) => {
  previewOnScreen = e.isIntersecting;
  if (previewOnScreen) streamPreview(); else stopPreview();
}).observe($('#preview'));
startPreview('#preview', () => previewOnScreen);
init().catch(e => $('#stat').textContent = 'error: ' + e.message);
