import { Canvas, useFrame, type ThreeEvent } from '@react-three/fiber';
import { ContactShadows, Environment, Float, Lightformer, OrbitControls, RoundedBox } from '@react-three/drei';
import { useInView } from 'motion/react';
import { Component, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import * as THREE from 'three';

/* ------------------------------------------------------------------ palette */
const C = {
  lime: '#D5EB55',
  limeSoft: '#EAF59C',
  sun: '#F5DC65',
  silver: '#cfd2ce',
  silverDark: '#a9ada8',
  graphite: '#2b2d2f',
  ink: '#171717',
  oxide: '#eef0e8',
};

type HoverFn = (label: string | null) => void;

function hoverable(label: string, onHover?: HoverFn) {
  if (!onHover) return {};
  return {
    onPointerOver: (e: ThreeEvent<PointerEvent>) => {
      e.stopPropagation();
      onHover(label);
      document.body.style.cursor = 'grab';
    },
    onPointerOut: () => {
      onHover(null);
      document.body.style.cursor = '';
    },
  };
}

/* ------------------------------------------------------------------ stage */
class GLBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    if (this.state.failed)
      return (
        <div className="dot-grid grid h-full w-full place-items-center text-xs text-mute">3D view requires WebGL</div>
      );
    return this.props.children;
  }
}

const coarse = typeof window !== 'undefined' && window.matchMedia?.('(pointer: coarse)').matches;

function Stage({
  children,
  camera = [5, 4, 6],
  fov = 32,
  orbit = false,
  shadowY = -0.25,
  className = '',
  overlay,
}: {
  children: ReactNode;
  camera?: [number, number, number];
  fov?: number;
  orbit?: boolean;
  shadowY?: number;
  className?: string;
  overlay?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { margin: '200px 0px' });
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    if (inView) setSeen(true);
  }, [inView]);

  return (
    <div ref={ref} className={'relative h-full w-full ' + className}>
      {seen && (
        <GLBoundary>
          <Canvas
            dpr={[1, 1.75]}
            camera={{ position: camera, fov }}
            gl={{ antialias: true, alpha: true, preserveDrawingBuffer: true }}
            frameloop={inView ? 'always' : 'never'}
          >
            <Suspense fallback={null}>
              <ambientLight intensity={0.55} />
              <directionalLight position={[4, 8, 5]} intensity={1.3} />
              <directionalLight position={[-6, 3, -4]} intensity={0.4} />
              <Environment resolution={256} frames={1}>
                <group rotation={[-Math.PI / 3, 0, 1]}>
                  <Lightformer form="circle" intensity={4} rotation-x={Math.PI / 2} position={[0, 5, -9]} scale={2} />
                  <Lightformer form="circle" intensity={2} rotation-y={Math.PI / 2} position={[-5, 1, -1]} scale={2} />
                  <Lightformer form="rect" intensity={1.2} rotation-y={-Math.PI / 2} position={[10, 1, 0]} scale={[10, 10, 1]} />
                  <Lightformer form="rect" color={C.limeSoft} intensity={0.6} rotation-y={Math.PI / 2} position={[-10, -2, 0]} scale={[8, 4, 1]} />
                </group>
              </Environment>
              {children}
              <ContactShadows position={[0, shadowY, 0]} opacity={0.28} scale={14} blur={2.6} far={5} resolution={512} color={C.ink} />
              {orbit && !coarse && (
                <OrbitControls enableZoom={false} enablePan={false} minPolarAngle={0.35} maxPolarAngle={1.35} rotateSpeed={0.6} />
              )}
            </Suspense>
          </Canvas>
        </GLBoundary>
      )}
      {overlay}
    </div>
  );
}

function HoverLabel({ label, hint }: { label: string | null; hint: string }) {
  return (
    <div className="pointer-events-none absolute bottom-4 left-4 flex items-center gap-2 rounded-full border border-line bg-white/90 px-3 py-1.5 text-xs font-semibold backdrop-blur">
      <span className={'h-2 w-2 rounded-full transition-colors ' + (label ? 'bg-lime' : 'bg-silver')} />
      {label ?? hint}
    </div>
  );
}

/* ------------------------------------------------------------------ materials */
function useMats() {
  return useMemo(
    () => ({
      silver: new THREE.MeshStandardMaterial({ color: C.silver, metalness: 0.92, roughness: 0.22 }),
      silverMatte: new THREE.MeshStandardMaterial({ color: '#dfe1dc', metalness: 0.35, roughness: 0.6 }),
      graphite: new THREE.MeshStandardMaterial({ color: C.graphite, metalness: 0.45, roughness: 0.45 }),
      ink: new THREE.MeshStandardMaterial({ color: '#1d1e20', metalness: 0.3, roughness: 0.55 }),
      lime: new THREE.MeshStandardMaterial({ color: C.lime, metalness: 0.15, roughness: 0.4 }),
      sun: new THREE.MeshStandardMaterial({ color: C.sun, metalness: 0.2, roughness: 0.38 }),
      oxide: new THREE.MeshPhysicalMaterial({ color: C.oxide, transparent: true, opacity: 0.55, roughness: 0.15, metalness: 0 }),
    }),
    [],
  );
}

/* ------------------------------------------------------------------ neural network */
function NeuralNet({ layers = [4, 6, 6, 3], width = 4, depth = 2.2, pulses = 10, nodeColor = C.graphite }: {
  layers?: number[];
  width?: number;
  depth?: number;
  pulses?: number;
  nodeColor?: string;
}) {
  const { nodes, edges } = useMemo(() => {
    const nodes: THREE.Vector3[][] = layers.map((n, li) =>
      Array.from({ length: n }, (_, i) =>
        new THREE.Vector3(
          -width / 2 + (li * width) / (layers.length - 1),
          Math.sin(li * 1.3 + i) * 0.08,
          n === 1 ? 0 : -depth / 2 + (i * depth) / (n - 1),
        ),
      ),
    );
    const edges: [THREE.Vector3, THREE.Vector3][] = [];
    for (let l = 0; l < nodes.length - 1; l++) for (const a of nodes[l]) for (const b of nodes[l + 1]) edges.push([a, b]);
    return { nodes, edges };
  }, [layers, width, depth]);

  const lineGeo = useMemo(() => {
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(edges.flatMap(([a, b]) => [a.x, a.y, a.z, b.x, b.y, b.z]), 3));
    return g;
  }, [edges]);

  const pulseRefs = useRef<(THREE.Mesh | null)[]>([]);
  const state = useRef(Array.from({ length: pulses }, () => ({ e: Math.floor(Math.random() * edges.length), t: Math.random() })));

  useFrame((_, dt) => {
    state.current.forEach((p, i) => {
      p.t += dt * 0.7;
      if (p.t > 1) {
        p.t = 0;
        p.e = Math.floor(Math.random() * edges.length);
      }
      const m = pulseRefs.current[i];
      if (!m) return;
      const [a, b] = edges[p.e];
      m.position.lerpVectors(a, b, p.t);
    });
  });

  return (
    <group>
      <lineSegments geometry={lineGeo}>
        <lineBasicMaterial color={C.graphite} transparent opacity={0.18} />
      </lineSegments>
      {nodes.flat().map((v, i) => (
        <mesh key={i} position={v}>
          <sphereGeometry args={[0.075, 20, 20]} />
          <meshStandardMaterial color={nodeColor} metalness={0.5} roughness={0.35} />
        </mesh>
      ))}
      {state.current.map((_, i) => (
        <mesh key={i} ref={(m) => void (pulseRefs.current[i] = m)}>
          <sphereGeometry args={[0.05, 12, 12]} />
          <meshStandardMaterial color={i % 3 === 0 ? C.sun : C.lime} roughness={0.3} />
        </mesh>
      ))}
    </group>
  );
}

/* ------------------------------------------------------------------ hero chip */
function DieGrid({ n = 9, size = 1.9, y = 0.395 }) {
  const ref = useRef<THREE.InstancedMesh>(null!);
  const dummy = useMemo(() => new THREE.Object3D(), []);
  const cols = useMemo(
    () => ({ base: new THREE.Color('#c3c6c1'), lime: new THREE.Color(C.lime), sun: new THREE.Color(C.sun), tmp: new THREE.Color() }),
    [],
  );
  const cell = size / n;
  const count = n * n;

  useLayoutEffect(() => {
    for (let i = 0; i < count; i++) ref.current.setColorAt(i, cols.base);
  }, [count, cols]);

  useFrame(({ clock }) => {
    const t = clock.elapsedTime;
    for (let i = 0; i < count; i++) {
      const gx = i % n;
      const gz = Math.floor(i / n);
      const x = -size / 2 + cell * (gx + 0.5);
      const z = -size / 2 + cell * (gz + 0.5);
      const d = Math.hypot(x, z);
      const w = Math.pow(Math.max(0, Math.sin(t * 1.4 - d * 3.2)), 8);
      dummy.position.set(x, y + w * 0.05, z);
      dummy.scale.set(1, 1 + w * 1.6, 1);
      dummy.updateMatrix();
      ref.current.setMatrixAt(i, dummy.matrix);
      cols.tmp.copy(cols.base).lerp((gx + gz) % 5 === 0 ? cols.sun : cols.lime, w);
      ref.current.setColorAt(i, cols.tmp);
    }
    ref.current.instanceMatrix.needsUpdate = true;
    if (ref.current.instanceColor) ref.current.instanceColor.needsUpdate = true;
  });

  return (
    <instancedMesh ref={ref} args={[undefined, undefined, count]}>
      <boxGeometry args={[cell * 0.82, 0.03, cell * 0.82]} />
      <meshStandardMaterial metalness={0.7} roughness={0.28} />
    </instancedMesh>
  );
}

function Chip({ pointer = true }: { pointer?: boolean }) {
  const m = useMats();
  const group = useRef<THREE.Group>(null!);
  const pins = useMemo(() => {
    const out: { p: [number, number, number]; r: number }[] = [];
    const per = 11;
    for (let s = 0; s < 4; s++)
      for (let i = 0; i < per; i++) {
        const o = -1.5 + (i * 3) / (per - 1);
        const r = (s * Math.PI) / 2;
        const p = new THREE.Vector3(o, 0.02, 1.95).applyAxisAngle(new THREE.Vector3(0, 1, 0), r);
        out.push({ p: [p.x, p.y, p.z], r });
      }
    return out;
  }, []);

  useFrame(({ pointer: ptr }, dt) => {
    if (!pointer) return;
    const g = group.current;
    g.rotation.y = THREE.MathUtils.damp(g.rotation.y, -0.5 + ptr.x * 0.25, 3, dt);
    g.rotation.x = THREE.MathUtils.damp(g.rotation.x, ptr.y * -0.12, 3, dt);
  });

  return (
    <group ref={group} rotation={[0, -0.5, 0]}>
      {/* substrate + pins */}
      {pins.map((pin, i) => (
        <mesh key={i} position={pin.p} rotation={[0, pin.r, 0]} material={m.silver}>
          <boxGeometry args={[0.13, 0.05, 0.55]} />
        </mesh>
      ))}
      <RoundedBox args={[3.7, 0.16, 3.7]} radius={0.05} position={[0, 0.06, 0]} material={m.ink} />
      {/* package lid */}
      <RoundedBox args={[3.1, 0.2, 3.1]} radius={0.06} position={[0, 0.22, 0]} material={m.graphite} />
      {/* die */}
      <RoundedBox args={[2.15, 0.06, 2.15]} radius={0.02} position={[0, 0.35, 0]} material={m.silver} />
      <DieGrid />
      {/* bond pads */}
      {Array.from({ length: 8 }, (_, i) => (
        <mesh key={i} position={[-1.3 + i * 0.37, 0.34, 1.3]} material={m.sun}>
          <boxGeometry args={[0.14, 0.02, 0.1]} />
        </mesh>
      ))}
      {/* orientation dot */}
      <mesh position={[-1.32, 0.33, -1.32]} rotation={[-Math.PI / 2, 0, 0]} material={m.lime}>
        <circleGeometry args={[0.08, 24]} />
      </mesh>
    </group>
  );
}

export function HeroChip() {
  return (
    <Stage camera={[0, 7.4, 9.2]} fov={34} shadowY={-0.05}>
      <group position={[0, -0.6, 0]}>
        <Chip />
        <Float speed={1.4} rotationIntensity={0.15} floatIntensity={0.5}>
          <group position={[0, 2.5, 0]} rotation={[0, -0.5, 0]} scale={0.8}>
            <NeuralNet />
          </group>
        </Float>
      </group>
    </Stage>
  );
}

/* ------------------------------------------------------------------ FinFET */
function Carriers({ fins, count = 7 }: { fins: number[]; count?: number }) {
  const refs = useRef<(THREE.Mesh | null)[]>([]);
  const seeds = useMemo(() => Array.from({ length: fins.length * count }, (_, i) => ({ fin: fins[i % fins.length], o: Math.random() })), [fins, count]);
  useFrame(({ clock }) => {
    seeds.forEach((s, i) => {
      const m = refs.current[i];
      if (!m) return;
      const p = (clock.elapsedTime * 0.22 + s.o) % 1;
      m.position.set(-2.1 + p * 4.2, 0.93, s.fin);
      m.scale.setScalar(Math.sin(p * Math.PI) * 1);
    });
  });
  return (
    <>
      {seeds.map((_, i) => (
        <mesh key={i} ref={(m) => void (refs.current[i] = m)}>
          <sphereGeometry args={[0.045, 12, 12]} />
          <meshStandardMaterial color={C.ink} />
        </mesh>
      ))}
    </>
  );
}

function FinFET({ onHover }: { onHover?: HoverFn }) {
  const m = useMats();
  const fins = [-0.75, 0, 0.75];
  return (
    <group rotation={[0, -0.6, 0]} position={[0, -0.4, 0]}>
      <mesh position={[0, -0.25, 0]} material={m.silverMatte} {...hoverable('Silicon substrate', onHover)}>
        <boxGeometry args={[5, 0.5, 3]} />
      </mesh>
      <mesh position={[0, 0.15, 0]} material={m.oxide} {...hoverable('Shallow trench isolation', onHover)}>
        <boxGeometry args={[5, 0.3, 3]} />
      </mesh>
      {fins.map((z) => (
        <mesh key={z} position={[0, 0.45, z]} material={m.silver} {...hoverable('Silicon fin · channel', onHover)}>
          <boxGeometry args={[4.4, 0.9, 0.2]} />
        </mesh>
      ))}
      {/* gate stack wrapping three sides of every fin */}
      <RoundedBox args={[0.8, 1.2, 2.5]} radius={0.04} position={[0, 0.6, 0]} material={m.lime} {...hoverable('Metal gate · wraps the fin', onHover)} />
      <mesh position={[0, 1.33, 0]} material={m.silver} {...hoverable('Gate contact', onHover)}>
        <cylinderGeometry args={[0.16, 0.16, 0.3, 24]} />
      </mesh>
      {[-1.75, 1.75].map((x) => (
        <group key={x}>
          {fins.map((z) => (
            <RoundedBox key={z} args={[0.95, 0.62, 0.42]} radius={0.12} position={[x, 0.62, z]} material={m.sun} {...hoverable(x < 0 ? 'Source epitaxy' : 'Drain epitaxy', onHover)} />
          ))}
          <RoundedBox args={[0.34, 0.45, 2.3]} radius={0.05} position={[x, 1.12, 0]} material={m.graphite} {...hoverable(x < 0 ? 'Source contact' : 'Drain contact', onHover)} />
        </group>
      ))}
      <Carriers fins={fins} />
    </group>
  );
}

export function FinFETView({ interactive = false }: { interactive?: boolean }) {
  const [label, setLabel] = useState<string | null>(null);
  return (
    <Stage
      camera={[4.2, 4, 5.6]}
      fov={34}
      orbit={interactive}
      shadowY={-0.92}
      overlay={interactive ? <HoverLabel label={label} hint="Drag to rotate · hover a layer" /> : null}
    >
      <FinFET onHover={interactive ? setLabel : undefined} />
    </Stage>
  );
}

/* ------------------------------------------------------------------ RRAM crossbar */
function Filament({ position, phase }: { position: [number, number, number]; phase: number }) {
  const ref = useRef<THREE.Mesh>(null!);
  const mat = useMemo(() => new THREE.MeshStandardMaterial({ color: C.graphite, roughness: 0.35 }), []);
  const off = useMemo(() => new THREE.Color('#9fa39e'), []);
  const on = useMemo(() => new THREE.Color(C.lime), []);
  useFrame(({ clock }) => {
    // Illustrative SET / RESET cycle: the filament grows from the bottom electrode, then ruptures.
    const s = (Math.sin(clock.elapsedTime * 0.9 + phase) + 1) / 2;
    const grow = THREE.MathUtils.smoothstep(s, 0.15, 0.85);
    ref.current.scale.y = Math.max(0.05, grow);
    ref.current.position.y = position[1] - 0.2 + (0.4 * Math.max(0.05, grow)) / 2;
    mat.color.copy(off).lerp(on, grow > 0.98 ? 1 : grow * 0.35);
  });
  return (
    <mesh ref={ref} position={position} material={mat}>
      <cylinderGeometry args={[0.045, 0.06, 0.4, 16]} />
    </mesh>
  );
}

function Crossbar({ onHover }: { onHover?: HoverFn }) {
  const m = useMats();
  const lines = [-1.2, -0.4, 0.4, 1.2];
  return (
    <group rotation={[0, -0.7, 0]} position={[0, -0.35, 0]}>
      <RoundedBox args={[3.6, 0.2, 3.6]} radius={0.05} position={[0, -0.1, 0]} material={m.silverMatte} {...hoverable('Substrate', onHover)} />
      {lines.map((z) => (
        <mesh key={'b' + z} position={[0, 0.08, z]} material={m.silver} {...hoverable('Bottom electrode · word line', onHover)}>
          <boxGeometry args={[3.4, 0.14, 0.34]} />
        </mesh>
      ))}
      {lines.map((x) =>
        lines.map((z, j) => (
          <group key={x + ':' + z}>
            <mesh position={[x, 0.37, z]} material={m.oxide} {...hoverable('Switching oxide · HfOx', onHover)}>
              <cylinderGeometry args={[0.16, 0.16, 0.44, 28]} />
            </mesh>
            <Filament position={[x, 0.37, z]} phase={x * 2.1 + j * 1.3} />
          </group>
        )),
      )}
      {lines.map((x) => (
        <mesh key={'t' + x} position={[x, 0.66, 0]} material={m.graphite} {...hoverable('Top electrode · bit line', onHover)}>
          <boxGeometry args={[0.34, 0.14, 3.4]} />
        </mesh>
      ))}
    </group>
  );
}

export function RRAMView({ interactive = false }: { interactive?: boolean }) {
  const [label, setLabel] = useState<string | null>(null);
  return (
    <Stage
      camera={[3.6, 4.2, 4.8]}
      fov={34}
      orbit={interactive}
      shadowY={-0.56}
      overlay={interactive ? <HoverLabel label={label} hint="Drag to rotate · hover a layer" /> : null}
    >
      <Crossbar onHover={interactive ? setLabel : undefined} />
    </Stage>
  );
}

/* ------------------------------------------------------------------ wafer */
function Wafer() {
  const group = useRef<THREE.Group>(null!);
  const ref = useRef<THREE.InstancedMesh>(null!);
  const dummy = useMemo(() => new THREE.Object3D(), []);
  const R = 2.3;
  const step = 0.3;
  const cells = useMemo(() => {
    const out: [number, number][] = [];
    for (let x = -R; x <= R; x += step)
      for (let z = -R; z <= R; z += step) {
        const cx = x + step / 2;
        const cz = z + step / 2;
        if (Math.hypot(Math.abs(cx) + step / 2, Math.abs(cz) + step / 2) < R - 0.08) out.push([cx, cz]);
      }
    return out;
  }, []);
  const cols = useMemo(
    () => ({ base: new THREE.Color('#b9bdb8'), lime: new THREE.Color(C.lime), sun: new THREE.Color(C.sun), tmp: new THREE.Color() }),
    [],
  );

  useLayoutEffect(() => {
    cells.forEach(([x, z], i) => {
      dummy.position.set(x, 0.045, z);
      dummy.updateMatrix();
      ref.current.setMatrixAt(i, dummy.matrix);
      ref.current.setColorAt(i, cols.base);
    });
    ref.current.instanceMatrix.needsUpdate = true;
  }, [cells, cols, dummy]);

  useFrame(({ clock }, dt) => {
    group.current.rotation.y += dt * 0.08;
    const scan = ((clock.elapsedTime * 0.6) % 6) - 3; // inspection line sweeping across the wafer
    cells.forEach(([x, z], i) => {
      const w = Math.max(0, 1 - Math.abs(x - scan) * 3.2);
      cols.tmp.copy(cols.base).lerp(Math.round(x * 7 + z * 3) % 4 === 0 ? cols.sun : cols.lime, w);
      ref.current.setColorAt(i, cols.tmp);
    });
    if (ref.current.instanceColor) ref.current.instanceColor.needsUpdate = true;
  });

  return (
    <group rotation={[0.08, 0, -0.05]}>
      <group ref={group}>
        <mesh>
          <cylinderGeometry args={[R + 0.15, R + 0.15, 0.07, 128]} />
          <meshStandardMaterial color="#d8dad6" metalness={1} roughness={0.14} />
        </mesh>
        <instancedMesh ref={ref} args={[undefined, undefined, cells.length]}>
          <boxGeometry args={[step * 0.88, 0.02, step * 0.88]} />
          <meshStandardMaterial metalness={0.85} roughness={0.22} />
        </instancedMesh>
      </group>
    </group>
  );
}

export function WaferView() {
  return (
    <Stage camera={[0, 4.6, 4.4]} fov={36} shadowY={-0.12}>
      <Wafer />
    </Stage>
  );
}

/* ------------------------------------------------------------------ neural */
function SpinNet() {
  const g = useRef<THREE.Group>(null!);
  useFrame(({ pointer }, dt) => {
    g.current.rotation.y = THREE.MathUtils.damp(g.current.rotation.y, -0.6 + pointer.x * 0.4, 2.5, dt);
  });
  return (
    <group ref={g}>
      <NeuralNet layers={[5, 8, 8, 6, 2]} width={4.6} depth={2.8} pulses={18} />
    </group>
  );
}

export function NeuralView() {
  return (
    <Stage camera={[0, 4.4, 7.4]} fov={36} shadowY={-1.2}>
      <SpinNet />
    </Stage>
  );
}
