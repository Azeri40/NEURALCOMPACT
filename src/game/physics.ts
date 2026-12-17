/**
 * Electron transport in a 2D transistor channel.
 *
 * Each electron follows the Drude model — it is pushed by electric fields, loses
 * momentum to lattice scattering, and receives random thermal kicks — while all
 * electrons repel each other through a softened Coulomb force. The player's
 * cursor acts as a movable gate electrode. Charged defects ("traps") capture
 * electrons that drift too close.
 *
 * Units are CSS pixels and seconds. The integrator is semi-implicit Euler at a
 * fixed timestep, so the motion is identical at any frame rate.
 */

export const PHYSICS = {
  /** Fixed integration step (s). */
  dt: 1 / 120,
  /** Source → drain field from Vds (px/s²). Weak on purpose: the gate does the work. */
  drift: 34,
  /** Drude scattering rate γ (1/s): velocity relaxes as v' = −γv. */
  scattering: 1.4,
  /** Thermal noise σ (px/s per √s). */
  thermal: 100,
  /** Gate strength; force ∝ r / (r² + soft²), a softened 2D line charge. */
  gateStrength: 52_000,
  gateSoftening: 46,
  /** Gaussian screening length of the gate field (px). */
  gateScreening: 360,
  /** Electron–electron repulsion; force ∝ r / (r² + soft²)^1.5. */
  coulomb: 40_000,
  coulombSoftening: 6,
  coulombCutoff: 80,
  /** Pull of a charged trap on nearby electrons. */
  trapStrength: 4_500,
  maxSpeed: 520,
  wallRestitution: 0.55,
} as const;

export interface Electron {
  id: number;
  x: number;
  y: number;
  vx: number;
  vy: number;
  /** Recent positions as flat [x0, y0, x1, y1, …], newest first; filled by the renderer. */
  trail: number[];
}

export interface Trap {
  x: number;
  y: number;
  r: number;
  /** Vertical oscillation: y = anchorY + amplitude·sin(ω·t + phase). */
  anchorY: number;
  amplitude: number;
  omega: number;
  phase: number;
  /** 1 right after a capture, fades to 0. */
  flash: number;
  /** 0 → 1 while a newly added trap materialises; it cannot capture before 1. */
  appear: number;
}

export interface Gate {
  x: number;
  y: number;
  active: boolean;
  /** +1 attracts electrons, −1 repels them. */
  polarity: 1 | -1;
}

export type SimEvent = { kind: 'collect' | 'capture'; x: number; y: number };

export interface Geometry {
  width: number;
  height: number;
  /** Channel walls (gate oxide) inset from the canvas edges. */
  top: number;
  bottom: number;
  sourceWidth: number;
  drainX: number;
}

const MAX_ELECTRONS = 170;

/** Standard normal sample (Box–Muller). */
function gaussian(): number {
  let u = 0;
  while (u === 0) u = Math.random();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * Math.random());
}

export class ChannelSim {
  electrons: Electron[] = [];
  traps: Trap[] = [];
  gate: Gate = { x: 0, y: 0, active: false, polarity: 1 };
  geo!: Geometry;
  time = 0;

  private nextId = 0;
  private accumulator = 0;
  private events: SimEvent[] = [];

  constructor(width: number, height: number) {
    this.resize(width, height);
  }

  resize(width: number, height: number) {
    const prev = this.geo;
    const pad = Math.max(12, height * 0.035);
    this.geo = {
      width,
      height,
      top: pad,
      bottom: height - pad,
      sourceWidth: Math.max(28, width * 0.045),
      drainX: width - Math.max(32, width * 0.05),
    };
    if (!prev) return;
    // Keep traps and electrons in the same relative place when the canvas changes size.
    const sx = width / prev.width;
    const sy = height / prev.height;
    for (const t of this.traps) {
      t.x *= sx;
      t.anchorY *= sy;
      t.amplitude *= sy;
    }
    for (const e of this.electrons) {
      e.x *= sx;
      e.y *= sy;
      e.trail.length = 0;
    }
  }

  get full() {
    return this.electrons.length >= MAX_ELECTRONS;
  }

  /** Injects an electron at the source contact with a thermal velocity. */
  spawn() {
    if (this.full) return;
    const { top, bottom, sourceWidth } = this.geo;
    this.electrons.push({
      id: this.nextId++,
      x: 4 + Math.random() * (sourceWidth - 8),
      y: top + 8 + Math.random() * (bottom - top - 16),
      vx: 30 + Math.random() * 40,
      vy: gaussian() * 40,
      trail: [],
    });
  }

  addTrap(appearing = true) {
    const { width, top, bottom } = this.geo;
    const span = bottom - top;
    const r = Math.max(13, Math.min(24, span * 0.045)) * (0.85 + Math.random() * 0.35);
    // Spread traps across the middle of the channel, away from existing ones.
    let best = { x: width / 2, y: (top + bottom) / 2, d: -1 };
    for (let i = 0; i < 24; i++) {
      const x = width * (0.24 + Math.random() * 0.56);
      const y = top + r + 20 + Math.random() * (span - 2 * r - 40);
      const d = Math.min(Infinity, ...this.traps.map((t) => Math.hypot(t.x - x, t.anchorY - y)));
      if (d > best.d) best = { x, y, d };
    }
    this.traps.push({
      x: best.x,
      y: best.y,
      r,
      anchorY: best.y,
      amplitude: span * (0.05 + Math.random() * 0.1),
      omega: 0.5 + Math.random() * 0.7,
      phase: Math.random() * Math.PI * 2,
      flash: 0,
      appear: appearing ? 0 : 1,
    });
  }

  clear() {
    this.electrons = [];
    this.traps = [];
    this.events = [];
    this.time = 0;
    this.accumulator = 0;
  }

  /** Advances by a wall-clock interval using fixed sub-steps; returns what happened. */
  advance(elapsed: number, trapSpeed = 1): SimEvent[] {
    this.accumulator += Math.min(elapsed, 0.1);
    while (this.accumulator >= PHYSICS.dt) {
      this.step(PHYSICS.dt, trapSpeed);
      this.accumulator -= PHYSICS.dt;
    }
    const out = this.events;
    this.events = [];
    return out;
  }

  /** Net external field (gate + drift + traps) at a point; used to draw field arrows. */
  fieldAt(x: number, y: number): [number, number] {
    let fx = PHYSICS.drift;
    let fy = 0;
    if (this.gate.active) {
      const [gx, gy] = this.gateForce(x, y);
      fx += gx;
      fy += gy;
    }
    for (const t of this.traps) {
      const [tx, ty] = this.trapForce(t, x, y);
      fx += tx;
      fy += ty;
    }
    return [fx, fy];
  }

  private gateForce(x: number, y: number): [number, number] {
    const { gate } = this;
    const dx = gate.x - x;
    const dy = gate.y - y;
    const r2 = dx * dx + dy * dy;
    const screen = Math.exp(-r2 / (PHYSICS.gateScreening * PHYSICS.gateScreening));
    const k = (gate.polarity * PHYSICS.gateStrength * screen) / (r2 + PHYSICS.gateSoftening ** 2);
    return [k * dx, k * dy];
  }

  private trapForce(t: Trap, x: number, y: number): [number, number] {
    const dx = t.x - x;
    const dy = t.y - y;
    const r2 = dx * dx + dy * dy;
    const reach = t.r * 3;
    if (r2 > reach * reach) return [0, 0];
    const k = (PHYSICS.trapStrength * t.appear) / (r2 + t.r * t.r);
    return [k * dx, k * dy];
  }

  private step(dt: number, trapSpeed: number) {
    this.time += dt;
    const { electrons, traps, geo } = this;
    const n = electrons.length;

    for (const t of traps) {
      t.y = t.anchorY + t.amplitude * Math.sin(t.omega * trapSpeed * this.time + t.phase);
      t.flash = Math.max(0, t.flash - dt * 2.5);
      t.appear = Math.min(1, t.appear + dt * 0.8);
    }

    const ax = new Float32Array(n);
    const ay = new Float32Array(n);

    // Pairwise Coulomb repulsion (Newton's third law: each pair evaluated once).
    const cutoff2 = PHYSICS.coulombCutoff ** 2;
    const soft2 = PHYSICS.coulombSoftening ** 2;
    for (let i = 0; i < n; i++) {
      const a = electrons[i];
      for (let j = i + 1; j < n; j++) {
        const b = electrons[j];
        const dx = a.x - b.x;
        const dy = a.y - b.y;
        const r2 = dx * dx + dy * dy;
        if (r2 > cutoff2) continue;
        const s = r2 + soft2;
        const k = PHYSICS.coulomb / (s * Math.sqrt(s));
        ax[i] += k * dx;
        ay[i] += k * dy;
        ax[j] -= k * dx;
        ay[j] -= k * dy;
      }
    }

    const noise = PHYSICS.thermal * Math.sqrt(dt);
    const damping = Math.max(0, 1 - PHYSICS.scattering * dt);
    const vmax2 = PHYSICS.maxSpeed ** 2;
    const survivors: Electron[] = [];

    for (let i = 0; i < n; i++) {
      const e = electrons[i];
      const [fx, fy] = this.fieldAt(e.x, e.y);
      e.vx = (e.vx + (ax[i] + fx) * dt) * damping + gaussian() * noise;
      e.vy = (e.vy + (ay[i] + fy) * dt) * damping + gaussian() * noise;
      const v2 = e.vx * e.vx + e.vy * e.vy;
      if (v2 > vmax2) {
        const s = PHYSICS.maxSpeed / Math.sqrt(v2);
        e.vx *= s;
        e.vy *= s;
      }
      e.x += e.vx * dt;
      e.y += e.vy * dt;

      // Oxide walls and the back of the source contact reflect electrons.
      if (e.y < geo.top) {
        e.y = geo.top + (geo.top - e.y);
        e.vy = Math.abs(e.vy) * PHYSICS.wallRestitution;
      } else if (e.y > geo.bottom) {
        e.y = geo.bottom - (e.y - geo.bottom);
        e.vy = -Math.abs(e.vy) * PHYSICS.wallRestitution;
      }
      if (e.x < 0) {
        e.x = -e.x;
        e.vx = Math.abs(e.vx) * PHYSICS.wallRestitution;
      }

      if (e.x >= geo.drainX) {
        this.events.push({ kind: 'collect', x: e.x, y: e.y });
        continue;
      }
      const trap = traps.find((t) => t.appear >= 1 && (t.x - e.x) ** 2 + (t.y - e.y) ** 2 < (t.r * 0.7) ** 2);
      if (trap) {
        trap.flash = 1;
        this.events.push({ kind: 'capture', x: e.x, y: e.y });
        continue;
      }
      survivors.push(e);
    }
    this.electrons = survivors;
  }
}
