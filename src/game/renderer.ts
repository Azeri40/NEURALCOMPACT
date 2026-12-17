import type { Trap } from './physics';
import type { GateKeeperRound, ScoredEvent } from './rules';

const COLOR = {
  bg: '#141414',
  oxide: '#1d1e20',
  lime: '#D5EB55',
  sun: '#F5DC65',
  repel: '#FF8A5B',
  text: 'rgba(250,250,247,0.55)',
};

const TRAIL_POINTS = 7;

interface Spark {
  x: number;
  y: number;
  vx: number;
  vy: number;
  life: number;
  max: number;
  color: string;
}

interface Popup {
  x: number;
  y: number;
  text: string;
  life: number;
}

export interface DrawOptions {
  /** Draw the electric-field vector grid. */
  field: boolean;
  /** Smaller decorative embed: no oscilloscope, sparser arrows. */
  compact: boolean;
}

function sprite(size: number, paint: (g: CanvasRenderingContext2D, c: number) => void) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  paint(canvas.getContext('2d')!, size / 2);
  return canvas;
}

function glowSprite(color: string) {
  return sprite(48, (g, c) => {
    const grad = g.createRadialGradient(c, c, 0, c, c, c);
    grad.addColorStop(0, 'rgba(255,255,240,1)');
    grad.addColorStop(0.16, color);
    grad.addColorStop(0.42, color + '40');
    grad.addColorStop(1, color + '00');
    g.fillStyle = grad;
    g.fillRect(0, 0, c * 2, c * 2);
  });
}

/** Draws a {@link GateKeeperRound} onto a 2D canvas and owns purely visual effects. */
export class Renderer {
  private readonly ctx: CanvasRenderingContext2D;
  private readonly electronGlow = glowSprite(COLOR.lime);
  private readonly sparkGlow = glowSprite(COLOR.sun);
  private grid: HTMLCanvasElement | null = null;
  private width = 0;
  private height = 0;
  private dpr = 1;
  private clock = 0;
  private drainPulse = 0;
  private sparks: Spark[] = [];
  private popups: Popup[] = [];

  constructor(private readonly canvas: HTMLCanvasElement) {
    this.ctx = canvas.getContext('2d')!;
  }

  resize(width: number, height: number) {
    this.dpr = Math.min(2, window.devicePixelRatio || 1);
    this.width = width;
    this.height = height;
    this.canvas.width = Math.round(width * this.dpr);
    this.canvas.height = Math.round(height * this.dpr);
    this.grid = this.buildGrid();
  }

  /** Turns physics events into sparks, popups and a drain flash. */
  emit(events: ScoredEvent[]) {
    for (const e of events) {
      const collect = e.kind === 'collect';
      const count = collect ? 5 : 12;
      for (let i = 0; i < count; i++) {
        const a = collect ? Math.PI + (Math.random() - 0.5) * 2.2 : Math.random() * Math.PI * 2;
        const speed = 40 + Math.random() * (collect ? 140 : 220);
        const max = 0.35 + Math.random() * 0.45;
        this.sparks.push({ x: e.x, y: e.y, vx: Math.cos(a) * speed, vy: Math.sin(a) * speed, life: max, max, color: collect ? 'lime' : 'sun' });
      }
      if (collect) this.drainPulse = 1;
      if (e.points > 0) this.popups.push({ x: e.x - 18, y: e.y, text: `+${e.points}${e.combo > 1 ? ` ×${e.combo}` : ''}`, life: 1 });
    }
    if (this.sparks.length > 400) this.sparks.splice(0, this.sparks.length - 400);
  }

  draw(round: GateKeeperRound, dt: number, opts: DrawOptions) {
    const { ctx } = this;
    this.clock += dt;
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;

    ctx.fillStyle = COLOR.bg;
    ctx.fillRect(0, 0, this.width, this.height);
    if (this.grid) ctx.drawImage(this.grid, 0, 0, this.width, this.height);

    this.drawContacts(round, dt, opts);
    if (opts.field) this.drawField(round, opts.compact);
    for (const t of round.sim.traps) this.drawTrap(t);
    this.drawElectrons(round);
    this.drawGate(round);
    this.drawEffects(dt);
    if (!opts.compact) this.drawScope(round);
  }

  private buildGrid() {
    const canvas = document.createElement('canvas');
    canvas.width = this.canvas.width;
    canvas.height = this.canvas.height;
    const g = canvas.getContext('2d')!;
    g.scale(this.dpr, this.dpr);
    g.fillStyle = 'rgba(255,255,255,0.07)';
    for (let x = 9; x < this.width; x += 18) for (let y = 9; y < this.height; y += 18) g.fillRect(x, y, 1, 1);
    return canvas;
  }

  private drawContacts(round: GateKeeperRound, dt: number, opts: DrawOptions) {
    const { ctx } = this;
    const { top, bottom, sourceWidth, drainX, width, height } = round.sim.geo;

    // Gate oxide above and below the channel.
    ctx.fillStyle = COLOR.oxide;
    ctx.fillRect(0, 0, width, top);
    ctx.fillRect(0, bottom, width, height - bottom);
    ctx.strokeStyle = 'rgba(217,219,214,0.18)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(0, top + 0.5);
    ctx.lineTo(width, top + 0.5);
    ctx.moveTo(0, bottom - 0.5);
    ctx.lineTo(width, bottom - 0.5);
    ctx.stroke();

    const source = ctx.createLinearGradient(0, 0, sourceWidth * 1.6, 0);
    source.addColorStop(0, 'rgba(213,235,85,0.22)');
    source.addColorStop(1, 'rgba(213,235,85,0)');
    ctx.fillStyle = source;
    ctx.fillRect(0, top, sourceWidth * 1.6, bottom - top);

    this.drainPulse = Math.max(0, this.drainPulse - dt * 3);
    const drain = ctx.createLinearGradient(drainX - 40, 0, width, 0);
    drain.addColorStop(0, 'rgba(213,235,85,0)');
    drain.addColorStop(1, `rgba(213,235,85,${0.25 + this.drainPulse * 0.45})`);
    ctx.fillStyle = drain;
    ctx.fillRect(drainX - 40, top, width - drainX + 40, bottom - top);
    ctx.fillStyle = COLOR.lime;
    ctx.fillRect(drainX, top, 2, bottom - top);

    if (opts.compact) return;
    ctx.save();
    ctx.font = '600 10px ui-monospace, Consolas, monospace';
    ctx.fillStyle = COLOR.text;
    ctx.textBaseline = 'middle';
    const mid = (top + bottom) / 2;
    ctx.translate(14, mid);
    ctx.rotate(-Math.PI / 2);
    ctx.textAlign = 'center';
    ctx.fillText('SOURCE', 0, 0);
    ctx.restore();
    ctx.save();
    ctx.font = '600 10px ui-monospace, Consolas, monospace';
    ctx.fillStyle = 'rgba(213,235,85,0.85)';
    ctx.textBaseline = 'middle';
    ctx.translate(width - 14, mid);
    ctx.rotate(Math.PI / 2);
    ctx.textAlign = 'center';
    ctx.fillText('DRAIN', 0, 0);
    ctx.restore();
    ctx.font = '600 10px ui-monospace, Consolas, monospace';
    ctx.fillStyle = 'rgba(250,250,247,0.28)';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText('GATE OXIDE · SiO₂', sourceWidth + 12, top / 2);
  }

  private drawField(round: GateKeeperRound, compact: boolean) {
    const { ctx } = this;
    const { top, bottom, width } = round.sim.geo;
    const step = compact ? 40 : 34;
    // Arrows are grouped into a few opacity buckets so the whole grid costs ~6 strokes.
    const buckets = 6;
    const paths = Array.from({ length: buckets }, () => new Path2D());
    for (let y = top + step / 2; y < bottom; y += step) {
      for (let x = step / 2; x < width; x += step) {
        const [fx, fy] = round.sim.fieldAt(x, y);
        const mag = Math.hypot(fx, fy);
        if (mag < 1) continue;
        const len = 3 + 9 * Math.tanh(mag / 350);
        const ux = fx / mag;
        const uy = fy / mag;
        const ex = x + ux * len;
        const ey = y + uy * len;
        const path = paths[Math.min(buckets - 1, Math.floor(Math.tanh(mag / 500) * buckets))];
        path.moveTo(x - ux * len * 0.5, y - uy * len * 0.5);
        path.lineTo(ex, ey);
        path.lineTo(ex - ux * 3 - uy * 2.2, ey - uy * 3 + ux * 2.2);
      }
    }
    ctx.strokeStyle = COLOR.lime;
    ctx.lineWidth = 1.1;
    ctx.lineCap = 'round';
    paths.forEach((path, i) => {
      ctx.globalAlpha = 0.05 + 0.32 * ((i + 0.5) / buckets);
      ctx.stroke(path);
    });
    ctx.globalAlpha = 1;
  }

  private drawTrap(t: Trap) {
    const { ctx } = this;
    const scale = 0.4 + 0.6 * easeOutBack(t.appear);
    const r = t.r * scale;
    const halo = ctx.createRadialGradient(t.x, t.y, r * 0.6, t.x, t.y, r * 3.4);
    halo.addColorStop(0, `rgba(245,220,101,${0.22 * t.appear})`);
    halo.addColorStop(1, 'rgba(245,220,101,0)');
    ctx.fillStyle = halo;
    ctx.beginPath();
    ctx.arc(t.x, t.y, r * 3.4, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#26272a';
    ctx.strokeStyle = COLOR.sun;
    ctx.lineWidth = 2;
    ctx.globalAlpha = t.appear;
    ctx.beginPath();
    ctx.arc(t.x, t.y, r, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    ctx.setLineDash([3, 6]);
    ctx.lineDashOffset = -this.clock * 18;
    ctx.strokeStyle = 'rgba(245,220,101,0.55)';
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(t.x, t.y, r * 1.55, 0, Math.PI * 2);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = COLOR.sun;
    ctx.font = `700 ${Math.round(r * 0.9)}px Manrope Variable, system-ui, sans-serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('+', t.x, t.y + 1);

    if (t.flash > 0) {
      ctx.globalAlpha = t.flash;
      ctx.fillStyle = '#fffbe6';
      ctx.beginPath();
      ctx.arc(t.x, t.y, r * (1 + (1 - t.flash) * 0.8), 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1;
  }

  private drawElectrons(round: GateKeeperRound) {
    const { ctx } = this;
    const electrons = round.sim.electrons;

    ctx.strokeStyle = 'rgba(213,235,85,0.28)';
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    for (const e of electrons) {
      e.trail.unshift(e.x, e.y);
      if (e.trail.length > TRAIL_POINTS * 2) e.trail.length = TRAIL_POINTS * 2;
      ctx.moveTo(e.trail[0], e.trail[1]);
      for (let i = 2; i < e.trail.length; i += 2) ctx.lineTo(e.trail[i], e.trail[i + 1]);
    }
    ctx.stroke();

    ctx.globalCompositeOperation = 'lighter';
    const s = 18;
    for (const e of electrons) ctx.drawImage(this.electronGlow, e.x - s / 2, e.y - s / 2, s, s);
    ctx.globalCompositeOperation = 'source-over';
  }

  private drawGate(round: GateKeeperRound) {
    const { gate } = round.sim;
    if (!gate.active) return;
    const { ctx } = this;
    const color = gate.polarity > 0 ? COLOR.lime : COLOR.repel;
    const rgb = gate.polarity > 0 ? '213,235,85' : '255,138,91';

    const glow = ctx.createRadialGradient(gate.x, gate.y, 0, gate.x, gate.y, 90);
    glow.addColorStop(0, `rgba(${rgb},0.22)`);
    glow.addColorStop(1, `rgba(${rgb},0)`);
    ctx.fillStyle = glow;
    ctx.beginPath();
    ctx.arc(gate.x, gate.y, 90, 0, Math.PI * 2);
    ctx.fill();

    // Ripples travel inward when attracting and outward when repelling.
    const period = 1.4;
    for (let i = 0; i < 3; i++) {
      let phase = ((this.clock / period + i / 3) % 1 + 1) % 1;
      if (gate.polarity > 0) phase = 1 - phase;
      ctx.globalAlpha = Math.sin(phase * Math.PI) * 0.55;
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(gate.x, gate.y, 10 + phase * 70, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(gate.x, gate.y, 5, 0, Math.PI * 2);
    ctx.fill();
    ctx.font = '700 11px ui-monospace, Consolas, monospace';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText(gate.polarity > 0 ? '+V_G' : '−V_G', gate.x + 12, gate.y - 12);
  }

  private drawEffects(dt: number) {
    const { ctx } = this;
    ctx.globalCompositeOperation = 'lighter';
    this.sparks = this.sparks.filter((s) => (s.life -= dt) > 0);
    for (const s of this.sparks) {
      s.x += s.vx * dt;
      s.y += s.vy * dt;
      s.vx *= 1 - 3 * dt;
      s.vy *= 1 - 3 * dt;
      const k = s.life / s.max;
      const size = 4 + 8 * k;
      ctx.globalAlpha = k;
      ctx.drawImage(s.color === 'lime' ? this.electronGlow : this.sparkGlow, s.x - size / 2, s.y - size / 2, size, size);
    }
    ctx.globalCompositeOperation = 'source-over';

    this.popups = this.popups.filter((p) => (p.life -= dt * 1.1) > 0);
    ctx.font = '800 13px Manrope Variable, system-ui, sans-serif';
    ctx.textAlign = 'right';
    ctx.textBaseline = 'middle';
    for (const p of this.popups) {
      ctx.globalAlpha = Math.min(1, p.life * 2);
      ctx.fillStyle = COLOR.lime;
      ctx.fillText(p.text, p.x, p.y - (1 - p.life) * 34);
    }
    ctx.globalAlpha = 1;
  }

  /** Oscilloscope-style trace of drain current, bottom left. */
  private drawScope(round: GateKeeperRound) {
    const { ctx } = this;
    const { bottom, sourceWidth } = round.sim.geo;
    const w = Math.min(200, this.width * 0.3);
    const h = 56;
    const x = sourceWidth + 14;
    const y = bottom - h - 12;
    ctx.fillStyle = 'rgba(20,20,20,0.72)';
    ctx.strokeStyle = 'rgba(255,255,255,0.08)';
    ctx.lineWidth = 1;
    roundRect(ctx, x, y, w, h, 12);
    ctx.fill();
    ctx.stroke();

    const data = round.current;
    const peak = Math.max(6, ...data);
    const px = x + 10;
    const pw = w - 20;
    const py = y + 22;
    const ph = h - 30;
    ctx.strokeStyle = COLOR.lime;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    data.forEach((v, i) => {
      const cx = px + (i / (data.length - 1)) * pw;
      const cy = py + ph - (v / peak) * ph;
      if (i === 0) ctx.moveTo(cx, cy);
      else ctx.lineTo(cx, cy);
    });
    ctx.stroke();

    ctx.font = '600 10px ui-monospace, Consolas, monospace';
    ctx.textBaseline = 'middle';
    ctx.textAlign = 'left';
    ctx.fillStyle = COLOR.text;
    ctx.fillText('I_D  drain current', x + 10, y + 12);
    ctx.textAlign = 'right';
    ctx.fillStyle = COLOR.lime;
    ctx.fillText(`${data[data.length - 1].toFixed(1)} e/s`, x + w - 10, y + 12);
  }
}

function easeOutBack(t: number) {
  const c = 1.70158;
  return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2;
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}
