import { ChannelSim, type SimEvent } from './physics';

export const GAME_ID = 'gate-keeper';
export const ROUND_SECONDS = 60;
const COUNTDOWN_SECONDS = 3;
const COMBO_WINDOW = 1.2;
const MAX_COMBO = 8;
const POINTS_PER_ELECTRON = 10;
/** Drain-current trace: one bin every 0.25 s, 12 s of history. */
const BIN_SECONDS = 0.25;
const HISTORY_BINS = 48;

export type Phase = 'attract' | 'countdown' | 'playing' | 'over';

export interface ScoredEvent extends SimEvent {
  points: number;
  combo: number;
}

export interface RoundResult {
  points: number;
  efficiency: number;
  collected: number;
  captured: number;
}

/** Game rules on top of the physics: timer, difficulty ramp, scoring and the demo autopilot. */
export class GateKeeperRound {
  readonly sim: ChannelSim;
  phase: Phase = 'attract';
  countdown = 0;
  elapsed = 0;
  score = 0;
  combo = 1;
  collected = 0;
  captured = 0;
  spawned = 0;
  /** Drain current in electrons per second, oldest first. */
  readonly current: number[] = new Array(HISTORY_BINS).fill(0);

  /** True while a person steers the gate; the demo autopilot then stands aside. */
  manual = false;

  private lastCollect = -Infinity;
  private spawnAccumulator = 0;
  private binTime = 0;
  private binCount = 0;
  private demoTime = 0;

  constructor(width: number, height: number) {
    this.sim = new ChannelSim(width, height);
    for (let i = 0; i < 3; i++) this.sim.addTrap(false);
  }

  get timeLeft() {
    return Math.max(0, ROUND_SECONDS - this.elapsed);
  }

  get efficiency() {
    return this.spawned === 0 ? 0 : this.collected / this.spawned;
  }

  result(): RoundResult {
    return { points: this.score, efficiency: Math.min(1, this.efficiency), collected: this.collected, captured: this.captured };
  }

  /** Moves the gate electrode under the player's pointer. */
  steer(x: number, y: number, active: boolean) {
    const gate = this.sim.gate;
    gate.x = x;
    gate.y = y;
    gate.active = active;
  }

  setPolarity(polarity: 1 | -1) {
    this.sim.gate.polarity = polarity;
  }

  start() {
    this.sim.clear();
    for (let i = 0; i < 2; i++) this.sim.addTrap(true);
    this.phase = 'countdown';
    this.countdown = COUNTDOWN_SECONDS;
    this.elapsed = 0;
    this.score = 0;
    this.combo = 1;
    this.collected = 0;
    this.captured = 0;
    this.spawned = 0;
    this.lastCollect = -Infinity;
    this.spawnAccumulator = 0;
    this.current.fill(0);
  }

  /** Steps the round. Returns scored events, and `finished` on the frame the timer runs out. */
  update(dt: number): { events: ScoredEvent[]; finished: boolean } {
    let finished = false;
    let trapSpeed = 1;

    switch (this.phase) {
      case 'attract':
        this.autopilot(dt);
        this.spawnAt(4, dt);
        break;
      case 'countdown':
        this.countdown -= dt;
        if (this.countdown <= 0) this.phase = 'playing';
        break;
      case 'playing': {
        this.elapsed += dt;
        const progress = this.elapsed / ROUND_SECONDS;
        this.spawnAt(3 + 5 * progress, dt);
        trapSpeed = 1 + progress * 1.2;
        const wantedTraps = 2 + Math.floor(this.elapsed / 20);
        if (this.sim.traps.length < Math.min(4, wantedTraps)) this.sim.addTrap(true);
        if (this.elapsed >= ROUND_SECONDS) {
          this.phase = 'over';
          this.sim.gate.active = false;
          finished = true;
        }
        break;
      }
      case 'over':
        break;
    }

    const events = this.sim.advance(dt, trapSpeed).map((e) => this.applyScore(e));
    this.trackCurrent(dt, events);
    return { events, finished };
  }

  private applyScore(e: SimEvent): ScoredEvent {
    if (this.phase !== 'playing') return { ...e, points: 0, combo: 1 };
    if (e.kind === 'capture') {
      this.captured++;
      this.combo = 1;
      return { ...e, points: 0, combo: 1 };
    }
    this.combo = this.elapsed - this.lastCollect <= COMBO_WINDOW ? Math.min(MAX_COMBO, this.combo + 1) : 1;
    this.lastCollect = this.elapsed;
    this.collected++;
    const points = POINTS_PER_ELECTRON * this.combo;
    this.score += points;
    return { ...e, points, combo: this.combo };
  }

  private spawnAt(rate: number, dt: number) {
    this.spawnAccumulator += rate * dt;
    while (this.spawnAccumulator >= 1) {
      this.spawnAccumulator -= 1;
      if (this.sim.full) continue;
      this.sim.spawn();
      if (this.phase === 'playing') this.spawned++;
    }
  }

  private trackCurrent(dt: number, events: ScoredEvent[]) {
    this.binCount += events.filter((e) => e.kind === 'collect').length;
    this.binTime += dt;
    if (this.binTime >= BIN_SECONDS) {
      this.current.shift();
      this.current.push(this.binCount / this.binTime);
      this.binTime = 0;
      this.binCount = 0;
    }
  }

  /** Demo mode: a slow Lissajous sweep that herds electrons toward the drain. */
  private autopilot(dt: number) {
    if (this.manual) return;
    this.demoTime += dt;
    const t = this.demoTime;
    const { width, top, bottom } = this.sim.geo;
    const mid = (top + bottom) / 2;
    const gate = this.sim.gate;
    gate.active = true;
    gate.x = width * (0.5 + 0.36 * Math.sin(t * 0.29));
    gate.y = mid + (bottom - top) * 0.3 * Math.sin(t * 0.53 + 1);
  }
}
