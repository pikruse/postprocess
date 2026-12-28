// The live frame: a small port of the sphere and sound rings in src/visualizer.py.
// Scene.set({...}) says what it should look like; it eases there on its own.
// While nothing is being worked on, the sphere can be grabbed and spun.
const Scene = (() => {
  const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
  const css = (c, a = 1) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;
  const clamp = (x, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, x));

  // ── Geometry: icosphere, split into loose facets ──
  function facets() {
    const g = (1 + Math.sqrt(5)) / 2, L = Math.hypot(1, g);
    const V = [[-1, g, 0], [1, g, 0], [-1, -g, 0], [1, -g, 0], [0, -1, g], [0, 1, g], [0, -1, -g], [0, 1, -g],
               [g, 0, -1], [g, 0, 1], [-g, 0, -1], [-g, 0, 1]].map(v => v.map(x => x / L));
    let F = [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6], [7, 1, 8],
             [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1]];
    const cache = {};
    const mid = (i, j) => {
      const k = Math.min(i, j) + '_' + Math.max(i, j);
      if (!(k in cache)) {
        const v = V[i].map((x, n) => x + V[j][n]), l = Math.hypot(...v);
        cache[k] = V.push(v.map(x => x / l)) - 1;
      }
      return cache[k];
    };
    for (let s = 0; s < 2; s++)
      F = F.flatMap(([a, b, c]) => { const ab = mid(a, b), bc = mid(b, c), ca = mid(c, a);
                                     return [[a, ab, ca], [b, bc, ab], [c, ca, bc], [ab, bc, ca]]; });
    let seed = 7;
    const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    return F.map(f => {
      const c = [0, 1, 2].map(n => (V[f[0]][n] + V[f[1]][n] + V[f[2]][n]) / 3), l = Math.hypot(...c);
      return { c, n: c.map(x => x / l), tri: f.map(i => V[i].map((x, n) => x - c[n])), rand: rand() };
    });
  }

  const FACES = facets();
  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const RING_STEPS = 160;
  let cv, ctx, W = 0, H = 0, raf = 0, last = 0, shown = true;
  const want = { palette: null, heat: 0, open: 0, tall: true, bars: false, wave: null, progress: 0, bpm: null };
  let pal = null, heat = 0, open = 0, punch = 0, clock = 0, sinceRing = 0, sinceKick = 0;
  let pos = { x: 0.63, y: 0.41, r: 0.24 };
  let rings = [];

  // ── How the sphere is turned: rows of a rotation matrix. y points down and z at you ──
  const around = ([x, y, z], a) => {           // a turn by a, about an axis of length 1
    const c = Math.cos(a), s = Math.sin(a), t = 1 - c;
    return [[t * x * x + c, t * x * y - s * z, t * x * z + s * y], [t * x * y + s * z, t * y * y + c, t * y * z - s * x], [t * x * z - s * y, t * y * z + s * x, t * z * z + c]];
  };
  const times = (A, B) => A.map(r => [0, 1, 2].map(j => r[0] * B[0][j] + r[1] * B[1][j] + r[2] * B[2][j]));
  const AXIS = [0, Math.cos(0.32), Math.sin(0.32)];              // what it turns about by itself, tipped a little
  let turn = times(around([1, 0, 0], 0.32), around([0, 1, 0], 0.4));
  const rotate = (axis, a) => {
    const [x, y] = times(around(axis, a), turn), unit = v => { const l = Math.hypot(...v); return v.map(n => n / l); };
    const a0 = unit(x), d = a0[0] * y[0] + a0[1] * y[1] + a0[2] * y[2], b0 = unit(y.map((n, i) => n - d * a0[i]));     // or rounding adds up
    turn = [a0, b0, [a0[1] * b0[2] - a0[2] * b0[1], a0[2] * b0[0] - a0[0] * b0[2], a0[0] * b0[1] - a0[1] * b0[0]]];
  };
  // Move the side facing you by x, y (in radii), as if it's pushed there
  const push = (x, y) => { const l = Math.hypot(x, y); if (l > 1e-5) rotate([-y / l, x / l, 0], l); };

  // ── Grabbing it ──
  let held = null, mine = false, flick = [0, 0], loose = 0;     // held: where the hand is · flick: how fast it was let go, in radii a second
  const speed = () => Math.hypot(...flick);
  const spot = e => { const b = cv.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
  const onSphere = e => {
    const [x, y] = spot(e);
    return !want.bars && !e.target.closest('button') && Math.hypot(x - pos.x * W, y - pos.y * H) < pos.r * H * 1.04;
  };
  function letGo(e) {
    if (!held) return;
    const [x, y] = spot(e), tap = Math.hypot(x - held.from[0], y - held.from[1]) < 4;
    if (e.timeStamp - held.at > 90 || still.matches) flick = [0, 0];                  // it was held still first
    if (tap) { const r = pos.r * H; flick = still.matches ? [0, 0] : [(x - pos.x * W) / r * 5, (y - pos.y * H) / r * 5]; }       // the side you press goes in
    if (tap || speed() > 5) hit(tap ? 0.8 : Math.min(1, speed() / 12));
    held = null; hover(e); wake();
  }
  const hover = e => { cv.parentElement.style.cursor = held ? 'grabbing' : onSphere(e) ? 'grab' : ''; };
  function hands(frame) {
    frame.addEventListener('pointerdown', e => {
      mine = e.button === 0 && onSphere(e);
      if (!mine) return;
      e.preventDefault();                      // no text selected along the way
      try { frame.setPointerCapture(e.pointerId); } catch (_) {}
      const at = spot(e); held = { at: e.timeStamp, last: at, from: at }; flick = [0, 0]; hover(e); wake();
    });
    frame.addEventListener('pointermove', e => {
      if (!held) return hover(e);
      const [x, y] = spot(e), r = pos.r * H, dx = (x - held.last[0]) / r, dy = (y - held.last[1]) / r, dt = Math.max(4, e.timeStamp - held.at) / 1000;
      push(dx, dy);
      flick = mix(flick, [dx / dt, dy / dt], 0.45);
      if (speed() > 16) flick = flick.map(v => v * 16 / speed());
      held.last = [x, y]; held.at = e.timeStamp; wake();
    });
    frame.addEventListener('pointerup', letGo);
    frame.addEventListener('pointercancel', e => { letGo(e); mine = false; });
  }

  const target = () => !want.tall && W < 560 ? { x: 0.86, y: 0.28, r: 0.24 } : want.tall ? { x: 0.66, y: 0.42, r: 0.25 } : want.bars ? { x: 0.82, y: 0.38, r: 0.30 } : { x: 0.80, y: 0.46, r: 0.37 };
  const color = name => mix(pal.light[name], pal.dark[name], heat);

  // A ring keeps the loudness of the beat at the moment it left the sphere
  function ringShape() {
    if (!want.wave) return null;
    const i = Math.floor(want.progress * (want.wave.length - 1)), out = [];
    for (let k = 0; k < 15; k++) out.push(want.wave[(i + k * 3) % want.wave.length]);
    return out;
  }
  function shapeAt(shape, u) {                 // u: 0 at the bottom, 1 at the top, mirrored
    const p = (1 - Math.cos(Math.PI * u)) / 2 * (shape.length - 1), i = Math.min(shape.length - 2, Math.floor(p));
    const t = p - i, s = t * t * (3 - 2 * t);
    return shape[i] * (1 - s) + shape[i + 1] * s;
  }

  function step(dt) {
    const k = still.matches ? 1 : 1 - Math.exp(-dt * 7), kc = still.matches ? 1 : 1 - Math.exp(-dt * 4);
    heat += (want.heat - heat) * k; open += (want.open - open) * k;
    if (!pal) pal = structuredClone(want.palette);
    else for (const side of ['light', 'dark']) for (const n in pal[side]) pal[side][n] = mix(pal[side][n], want.palette[side][n], kc);
    const goal = target();
    for (const n in pos) pos[n] += (goal[n] - pos[n]) * (want.jump ? 1 : k);
    want.jump = false;
    clock += dt;
    if (!held) { push(flick[0] * dt, flick[1] * dt); rotate(AXIS, dt * (0.16 + 0.22 * open)); }
    flick = flick.map(v => v * Math.exp(-dt * (held ? 6 : 1.3)));
    loose += (clamp((speed() - 3) / 16, 0, 0.55) - loose) * k;    // spun hard, the shell opens a little
    punch *= Math.exp(-dt * 6);
    if (open > 0.6 && want.bpm) {              // breathe at the beat's own tempo
      sinceKick += dt;
      const gap = 60 / want.bpm * (want.bpm > 110 ? 2 : 1);
      if (sinceKick > gap) { sinceKick %= gap; hit(0.7); }
    }
    const wave = (0.5 + 1.1 * open) * dt;      // in sphere radii
    rings.forEach(r => { r.r += wave; });
    rings = rings.filter(r => r.r < 8);
    sinceRing += wave;
    if (sinceRing > 0.27) { sinceRing = 0; rings.push({ r: 1.18, bold: false, shape: ringShape() }); }
  }
  function hit(power = 1) {
    punch = Math.max(punch, power);
    if (rings.filter(r => r.bold).length < 4) rings.push({ r: 1.08, bold: true, shape: ringShape() });
  }

  function draw() {
    const R = pos.r * H * (1 + 0.07 * punch), cx = pos.x * W, cy = pos.y * H, base = pos.r * H;
    const bg = color('bg');
    ctx.fillStyle = css(bg); ctx.fillRect(0, 0, W, H);
    const blob = (x, y, r, c, a) => {
      const g = ctx.createRadialGradient(x, y, 0, x, y, r);
      g.addColorStop(0, css(c, a)); g.addColorStop(0.5, css(c, a * 0.42)); g.addColorStop(1, css(c, 0));
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    };
    const m = Math.max(W, H);
    blob(W * (0.2 + 0.04 * Math.sin(clock * 0.2)), H * 0.1, m * 0.55, color('blob2'), 0.9);
    blob(cx + W * 0.08, cy + H * 0.1, m * 0.6, color('blob1'), 0.75);

    // Rings
    const line = color('line');
    for (const r of rings) {
      const age = (r.r - 1) / 7, fade = Math.pow(1 - age, r.bold ? 1.6 : 2.2);
      ctx.beginPath();
      for (let i = 0; i <= RING_STEPS; i++) {
        const a = i / RING_STEPS * 2 * Math.PI, u = Math.abs((a / Math.PI + 1) % 2 - 1);
        const d = (r.r + (r.shape ? (shapeAt(r.shape, u) - 0.5) * 0.42 * (1 + age) : 0)) * base;
        const x = cx + Math.sin(a) * d, y = cy + Math.cos(a) * d;
        i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
      }
      const w = Math.max(0.8, base * (r.bold ? 0.026 : 0.011));
      if (heat > 0.1) { ctx.lineWidth = w * 5; ctx.strokeStyle = css(line, fade * 0.13 * heat); ctx.stroke(); }
      ctx.lineWidth = w; ctx.strokeStyle = css(line, fade * (r.bold ? 1 : 0.55 + 0.25 * heat)); ctx.stroke();
    }
    // Keep the title's corner quiet
    ctx.save(); ctx.translate(0, H); ctx.scale(1, H * 0.95 / (W * 0.62));
    const q = ctx.createRadialGradient(0, 0, 0, 0, 0, W * 0.62);
    q.addColorStop(0, css(bg, 0.92)); q.addColorStop(0.55, css(bg, 0.7)); q.addColorStop(1, css(bg, 0));
    ctx.fillStyle = q; ctx.fillRect(0, -W, W, W); ctx.restore();

    const halo = ctx.createRadialGradient(cx, cy, 0, cx, cy, R * 2.1), hc = color('halo');
    halo.addColorStop(0, css(hc, 0.4 + 0.3 * heat + 0.2 * punch)); halo.addColorStop(0.5, css(hc, 0.2 + 0.1 * heat)); halo.addColorStop(1, css(hc, 0));
    ctx.fillStyle = halo; ctx.fillRect(cx - R * 2.1, cy - R * 2.1, R * 4.2, R * 4.2);
    sphere(cx, cy, R);
  }

  function sphere(cx, cy, R) {
    const rot = ([x, y, z]) => turn.map(r => r[0] * x + r[1] * y + r[2] * z), apart = Math.max(open, loose);
    const shrink = 1 - 0.105 * apart;
    ctx.lineJoin = 'round'; ctx.lineWidth = Math.max(0.6, R * 0.005);
    const lo = color('lo'), md = color('mid'), hi = color('hi'), rimC = color('rim'), core = color('core');
    const out = FACES.map(f => {
      const n = rot(f.n), level = 0.45 + 0.4 * Math.sin(clock * 2.6 + f.rand * 40);
      const crack = apart * (0.05 + 0.22 * punch * f.rand + 0.30 * level * f.rand * f.rand);
      const c = rot(f.c.map((x, i) => x + f.n[i] * crack));
      const pts = f.tri.map(v => { const p = rot(v); const x = p[0] * shrink + c[0], y = p[1] * shrink + c[1], z = p[2] * shrink + c[2];
                                   const k = 4.2 / (4.2 - z); return [cx + x * k * R, cy + y * k * R]; });
      const back = c[0] * n[0] + c[1] * n[1] + (c[2] - 4.2) * n[2] > 0;
      const lam = clamp(-0.5 * n[0] - 0.62 * n[1] + 0.6 * n[2]), rim = Math.pow(1 - Math.abs(n[2]), 2.4);
      const s = clamp(0.10 + (0.60 - 0.16 * heat) * lam + 0.16 * level * (0.35 + 0.65 * lam) + (0.18 + 0.12 * heat) * Math.pow(lam, 7));
      let col = s < 0.5 ? mix(lo, md, s * 2) : mix(md, hi, s * 2 - 1);
      col = mix(col, rimC, rim * (0.12 + 0.38 * heat));
      if (back) { const g = 0.10 + (0.30 + 0.25 * punch) * apart; col = col.map((v, i) => v * 0.35 + core[i] * g); }
      return { z: c[2], pts, col, back };
    }).sort((a, b) => a.z - b.z);
    let lit = apart < 0.03;
    for (const f of out) {
      if (f.back && apart < 0.03) continue;
      if (!lit && !f.back) {
        lit = true;
        const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, R * (0.98 + 0.14 * punch));
        g.addColorStop(0, css(core, apart)); g.addColorStop(0.55, css(core, 0.85 * apart)); g.addColorStop(1, css(core, 0));
        ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, R * 1.14, 0, 7); ctx.fill();
      }
      ctx.fillStyle = css(f.col);
      ctx.beginPath(); f.pts.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)); ctx.closePath(); ctx.fill();
      ctx.strokeStyle = css(mix(f.col, hi, 0.32 * (1 - apart))); ctx.stroke();       // fine, even seams while it's closed
    }
  }

  function tick(now) {
    raf = 0;
    if (!want.palette || !shown || !W) return;
    if (still.matches) { step(0.01); draw(); return; }
    if (now - last >= (held || speed() > 0.5 ? 15 : 31)) { step(Math.min(0.1, (now - last) / 1000)); last = now; draw(); }   // ~30 fps is plenty, except under your hand
    wake();
  }
  const wake = () => { if (!raf) raf = requestAnimationFrame(tick); };

  return {
    init(canvas) {
      cv = canvas; ctx = cv.getContext('2d');
      new ResizeObserver(() => {
        const d = Math.min(2, devicePixelRatio || 1);
        W = cv.clientWidth; H = cv.clientHeight;
        cv.width = W * d; cv.height = H * d; ctx.setTransform(d, 0, 0, d, 0, 0);
        if (pal) draw();
        wake();
      }).observe(cv);
      new IntersectionObserver(e => { shown = e[0].isIntersecting; wake(); }).observe(cv);
      for (let r = 1.3; r < 3.4; r += 0.27) rings.push({ r, bold: false, shape: null });
      hands(cv.parentElement);
    },
    set(o) {
      if ('tall' in o && o.tall !== want.tall) o.jump = true;
      Object.assign(want, o);
      if (want.bars) { held = null; flick = [0, 0]; cv.parentElement.style.cursor = ''; }        // it's at work
      wake();
    },
    hit() { hit(1); wake(); },
    touched() { const was = mine; mine = false; return was; },     // was this click on the sphere?
  };
})();
