"use strict";
/* Follows what the camera sees from one moment to the next, so that a name stays on its thing while the phone moves (vision.js).
   It works on a small grey picture. Points that are easy to find again are followed by how the light around them has shifted
   (Lucas and Kanade's way), and the turn, size and shift that most of them agree on is where everything went.
   Places are in pictures of that size, from where the following began: `gen` counts how often it had to begin again. */
const Track = (() => {
  const R = 3, LEVELS = 3, MANY = 70, FEW = 9;  // half a window, sizes of the picture, points to follow, and with fewer he has lost it

  function smaller({ g, w, h }) {
    const W = w >> 1, H = h >> 1, out = new Float32Array(W * H);
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { const i = 2 * y * w + 2 * x; out[y * W + x] = (g[i] + g[i + 1] + g[i + w] + g[i + w + 1]) / 4; }
    return { g: out, w: W, h: H };
  }
  function sizes(grey, w, h) {
    const all = [{ g: grey, w, h }];
    while (all.length < LEVELS) all.push(smaller(all[all.length - 1]));
    return all;
  }
  function at({ g, w, h }, x, y) {
    x = Math.max(0, Math.min(w - 1.001, x)); y = Math.max(0, Math.min(h - 1.001, y));
    const X = x | 0, Y = y | 0, a = x - X, b = y - Y, i = Y * w + X;
    return (g[i] * (1 - a) + g[i + 1] * a) * (1 - b) + (g[i + w] * (1 - a) + g[i + w + 1] * a) * b;
  }

  /* Where the point (x, y) of one picture is in the next, or null. */
  function follow(from, to, x, y, guess) {
    let dx = guess[0] / 2 ** LEVELS, dy = guess[1] / 2 ** LEVELS, off = 0;
    for (let l = LEVELS - 1; l >= 0; l--) {
      const A = from[l], B = to[l], px = x / 2 ** l, py = y / 2 ** l;
      dx *= 2; dy *= 2;
      let xx = 0, xy = 0, yy = 0; const was = [];
      for (let j = -R; j <= R; j++) for (let i = -R; i <= R; i++) {
        const u = px + i, v = py + j, gx = (at(A, u + 1, v) - at(A, u - 1, v)) / 2, gy = (at(A, u, v + 1) - at(A, u, v - 1)) / 2;
        xx += gx * gx; xy += gx * gy; yy += gy * gy; was.push(gx, gy, at(A, u, v));
      }
      const det = xx * yy - xy * xy;
      if (det < 60) { if (l) continue; return null; }
      for (let n = 0; n < 8; n++) {
        let bx = 0, by = 0, k = 0; off = 0;
        for (let j = -R; j <= R; j++) for (let i = -R; i <= R; i++) {
          const d = was[k + 2] - at(B, px + i + dx, py + j + dy);
          bx += d * was[k]; by += d * was[k + 1]; off += Math.abs(d); k += 3;
        }
        const sx = (yy * bx - xy * by) / det, sy = (xx * by - xy * bx) / det;
        dx += sx; dy += sy;
        if (Math.abs(sx) + Math.abs(sy) < 0.02) break;
      }
      if (Math.abs(dx) > from[l].w / 2 || Math.abs(dy) > from[l].h / 2) return null;
    }
    const X = x + dx, Y = y + dy;
    return X < 2 || Y < 2 || X > to[0].w - 3 || Y > to[0].h - 3 || off / (2 * R + 1) ** 2 > 22 ? null : [X, Y];
  }

  /* The best points to follow, spread over the picture, away from those that are followed already. */
  function points({ g, w, h }, have) {
    const step = Math.max(8, Math.sqrt(w * h / (MANY * 1.6))) | 0, found = [];
    for (let Y = 4; Y + step < h - 3; Y += step) for (let X = 4; X + step < w - 3; X += step) {
      if (have.some((p) => p.at[0] >= X && p.at[0] < X + step && p.at[1] >= Y && p.at[1] < Y + step)) continue;
      let best = null, most = 160;
      for (let y = Y; y < Y + step; y += 2) for (let x = X; x < X + step; x += 2) {
        let xx = 0, xy = 0, yy = 0;
        for (let j = -2; j <= 2; j++) for (let i = -2; i <= 2; i++) {
          const k = (y + j) * w + x + i, gx = (g[k + 1] - g[k - 1]) / 2, gy = (g[k + w] - g[k - w]) / 2;
          xx += gx * gx; xy += gx * gy; yy += gy * gy;
        }
        const least = (xx + yy - Math.sqrt((xx - yy) ** 2 + 4 * xy * xy)) / 2;
        if (least > most) { most = least; best = [x, y]; }
      }
      if (best) found.push({ at: best, good: most });
    }
    return found.sort((a, b) => b.good - a.good).slice(0, MANY - have.length);
  }

  /* [a, b, x, y]: (u, v) goes to (a u - b v + x, b u + a v + y). */
  const put = ([a, b, x, y], [u, v]) => [a * u - b * v + x, b * u + a * v + y];
  const back = ([a, b, x, y], [u, v]) => { const n = a * a + b * b, U = u - x, V = v - y; return [(a * U + b * V) / n, (a * V - b * U) / n]; };
  function fit(ps) {
    let mx = 0, my = 0, nx = 0, ny = 0; const n = ps.length;
    for (const p of ps) { mx += p.home[0]; my += p.home[1]; nx += p.at[0]; ny += p.at[1]; }
    mx /= n; my /= n; nx /= n; ny /= n;
    let s = 0, c = 0, d = 0;
    for (const p of ps) { const u = p.home[0] - mx, v = p.home[1] - my, U = p.at[0] - nx, V = p.at[1] - ny; s += u * u + v * v; c += u * U + v * V; d += u * V - v * U; }
    if (s < 1e-6) return null;
    const a = c / s, b = d / s;
    return [a, b, nx - a * mx + b * my, ny - b * mx - a * my];
  }
  function agreed(ps, near) {
    let best = [];
    for (let n = 0; n < 60 && ps.length > 1; n++) {
      const p = ps[Math.random() * ps.length | 0], q = ps[Math.random() * ps.length | 0];
      if (Math.hypot(p.home[0] - q.home[0], p.home[1] - q.home[1]) < 12) continue;
      const m = fit([p, q]);
      if (!m) continue;
      const with_it = ps.filter((o) => { const e = put(m, o.home); return Math.hypot(e[0] - o.at[0], e[1] - o.at[1]) < near; });
      if (with_it.length > best.length) best = with_it;
      if (best.length > ps.length * 0.9) break;
    }
    return best;
  }

  return class {
    constructor() { this.gen = 0; this.begin(null); }
    begin(now) { this.gen++; this.m = [1, 0, 0, 0]; this.pts = []; this.now = now; this.first = now && now[0]; this.speed = Infinity; this.last = [0, 0]; if (now) this.more(); }
    more() { for (const p of points(this.now[0], this.pts)) this.pts.push({ at: p.at, home: back(this.m, p.at) }); }
    /* The next picture: `grey` of w x h, `secs` after the one before. */
    step(grey, w, h, secs) {
      const next = sizes(grey, w, h), was = this.now;
      if (!was || was[0].w !== w || was[0].h !== h) return this.begin(next);
      let change = 0; const A = was[2].g, B = next[2].g;
      for (let i = 0; i < A.length; i++) change += Math.abs(A[i] - B[i]);
      change /= A.length;
      this.now = next;
      if (this.pts.length < FEW) {  // a bare wall: nothing to follow, so what is known is only whether it is still the same
        let far = 0; const F = this.plain ??= sizes(this.first.g, w, h)[2].g;
        for (let i = 0; i < F.length; i++) far += Math.abs(F[i] - B[i]);
        this.speed = change > 2.5 ? Infinity : 0;
        if (far / F.length > 9 || points(next[0], []).length > FEW * 2) { this.plain = null; this.begin(next); }
        return;
      }
      const before = this.pts.length, kept = [], moved = [];
      for (const p of this.pts) {
        const to = follow(was, next, p.at[0], p.at[1], this.last);
        if (to) { moved.push([to[0] - p.at[0], to[1] - p.at[1]]); kept.push({ at: to, home: p.home }); }
      }
      const good = agreed(kept, w * 0.022), m = good.length >= FEW ? fit(good) : null;
      if (!m || good.length < before * 0.3) { this.plain = null; return this.begin(next); }
      const mid = (k) => { const v = moved.map((d) => d[k]).sort((a, b) => a - b); return v[v.length >> 1]; };
      this.last = [mid(0), mid(1)];
      this.m = m; this.pts = good;
      this.speed = Math.hypot(...this.last) / w / Math.max(secs, 0.01) + Math.abs(change > 14 ? 1 : 0);  // widths of the picture a second
      if (good.length < MANY * 0.7) this.more();
    }
    home(p) { return back(this.m, p); }
    /* Where a place is now. What is nearer to the camera moves more than the rest, so it goes along with the points around it. */
    where(home) {
      const p = put(this.m, home); let x = 0, y = 0, n = 1e-3;
      for (const q of this.pts) {
        const far = (q.at[0] - p[0]) ** 2 + (q.at[1] - p[1]) ** 2;
        if (far > 900) continue;
        const e = put(this.m, q.home), k = 1 / (far + 40);
        x += (q.at[0] - e[0]) * k; y += (q.at[1] - e[1]) * k; n += k;
      }
      return [p[0] + x / n, p[1] + y / n];
    }
    /* How much of what was seen at `then` (an m) is in view still, 0 to 1, and how much larger it is. */
    since(then) {
      const { w, h } = this.now[0], N = 8; let seen = 0;
      for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
        const p = put(this.m, back(then, [(i + 0.5) / N * w, (j + 0.5) / N * h]));
        if (p[0] >= 0 && p[1] >= 0 && p[0] < w && p[1] < h) seen++;
      }
      return { seen: seen / N / N, larger: Math.hypot(this.m[0], this.m[1]) / Math.hypot(then[0], then[1]) };
    }
  };
})();
