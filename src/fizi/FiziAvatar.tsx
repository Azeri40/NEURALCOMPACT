import { useEffect, useId, useRef, useState, type CSSProperties } from 'react';
import './fizi.css';
import type { Mood } from './store';

/**
 * Fizi — CompactAI's research assistant. An original character: a rounded lime robot with a dark visor,
 * an "electron" orbiting its antenna and a tiny lattice badge. Pure SVG + CSS, no images.
 *
 * `look` is the pointer offset in [-1, 1] (eyes and head follow it). `happy` shows ^^ eyes.
 */
export function FiziAvatar({
  size = 64,
  mood = 'idle',
  look = { x: 0, y: 0 },
  happy = false,
  animate = true,
  className = '',
  style,
}: {
  size?: number;
  mood?: Mood;
  look?: { x: number; y: number };
  happy?: boolean;
  animate?: boolean;
  className?: string;
  style?: CSSProperties;
}) {
  const uid = useId().replace(/:/g, '');
  const [blink, setBlink] = useState(false);
  const timer = useRef<number>(0);

  // Blinks at irregular intervals (2.5–6 s); none while worried or reduced-motion.
  useEffect(() => {
    if (!animate || mood === 'error') return;
    const schedule = () => {
      timer.current = window.setTimeout(() => {
        setBlink(true);
        window.setTimeout(() => setBlink(false), 140);
        schedule();
      }, 2500 + Math.random() * 3500);
    };
    schedule();
    return () => window.clearTimeout(timer.current);
  }, [animate, mood]);

  const thinking = mood === 'thinking';
  const worried = mood === 'error';
  const joyful = happy || mood === 'success';
  // Thinking: the eyes drift up and to the side, as if reading.
  const lx = thinking ? 0.55 : look.x;
  const ly = thinking ? -0.6 : look.y;
  const ex = Math.max(-1, Math.min(1, lx)) * 7;
  const ey = Math.max(-1, Math.min(1, ly)) * 5;
  const tilt = animate ? Math.max(-1, Math.min(1, look.x)) * 6 : 0;

  return (
    <svg
      viewBox="0 0 180 180"
      width={size}
      height={size}
      className={className}
      style={style}
      role="img"
      aria-label={thinking ? 'Fizi is thinking' : worried ? 'Fizi looks concerned' : 'Fizi'}
    >
      <defs>
        <linearGradient id={`body-${uid}`} x1="0" y1="0" x2="0.7" y2="1">
          <stop offset="0" stopColor="#E2FF7A" />
          <stop offset="0.55" stopColor="#C5F432" />
          <stop offset="1" stopColor="#86AE12" />
        </linearGradient>
        <linearGradient id={`visor-${uid}`} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#181d17" />
          <stop offset="1" stopColor="#0b0d0c" />
        </linearGradient>
        <radialGradient id={`glow-${uid}`} cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#C5F432" stopOpacity="0.9" />
          <stop offset="1" stopColor="#C5F432" stopOpacity="0" />
        </radialGradient>
      </defs>

      {/* ground shadow */}
      <ellipse cx="90" cy="168" rx="42" ry="5" fill="#C5F432" opacity="0.13" className={animate ? 'fizi-shadow' : ''} />

      <g className={animate ? 'fizi-breathe' : ''} style={{ transformOrigin: '90px 150px' }}>
        <g style={{ transform: `rotate(${tilt}deg)`, transformOrigin: '90px 140px', transition: 'transform 260ms cubic-bezier(.22,1,.36,1)' }}>
          {/* antenna with an orbiting electron */}
          <path d="M90 38V22" stroke="#A8E000" strokeWidth="4" strokeLinecap="round" />
          <circle cx="90" cy="16" r="6.5" fill="#E2FF7A" />
          <circle cx="90" cy="16" r="11" fill={`url(#glow-${uid})`} opacity={thinking ? 0.9 : 0.35} />
          <g className={animate ? (thinking ? 'fizi-orbit-fast' : 'fizi-orbit') : ''} style={{ transformOrigin: '90px 16px' }}>
            <ellipse cx="90" cy="16" rx="17" ry="6" fill="none" stroke="#C5F432" strokeOpacity="0.45" strokeWidth="1.2" />
            <circle cx="107" cy="16" r="2.4" fill="#F2FFC4" />
          </g>

          {/* ears / side modules */}
          <rect x="19" y="68" width="16" height="40" rx="8" fill="#6E8F12" />
          <rect x="145" y="68" width="16" height="40" rx="8" fill="#6E8F12" />
          <rect x="24" y="80" width="6" height="16" rx="3" fill="#0f130e" opacity="0.6" />
          <rect x="150" y="80" width="6" height="16" rx="3" fill="#0f130e" opacity="0.6" />

          {/* head/body */}
          <rect x="31" y="36" width="118" height="108" rx="42" fill={`url(#body-${uid})`} />
          <rect x="31.75" y="36.75" width="116.5" height="106.5" rx="41.25" fill="none" stroke="#F2FFC4" strokeOpacity="0.55" strokeWidth="1.5" />
          <path d="M47 50Q58 42 72 41" stroke="#FAFFE6" strokeWidth="3.5" strokeLinecap="round" fill="none" opacity="0.75" />

          {/* visor */}
          <rect x="43" y="53" width="94" height="68" rx="27" fill={`url(#visor-${uid})`} />
          <rect x="43" y="53" width="94" height="68" rx="27" fill="none" stroke="#000" strokeOpacity="0.5" />

          {/* eyes */}
          <g style={{ transform: `translate(${ex}px, ${ey}px)`, transition: 'transform 160ms ease-out' }}>
            {joyful ? (
              <g stroke="#D7FF5E" strokeWidth="5" strokeLinecap="round" fill="none">
                <path d="M60 86Q67.5 75 75 86" />
                <path d="M105 86Q112.5 75 120 86" />
              </g>
            ) : worried ? (
              <g fill="#D7FF5E">
                <rect x="61" y="78" width="13" height="15" rx="6.5" />
                <rect x="106" y="78" width="13" height="15" rx="6.5" />
                <path d="M58 72L74 76M122 72L106 76" stroke="#D7FF5E" strokeWidth="3" strokeLinecap="round" />
              </g>
            ) : (
              <g fill="#D7FF5E" style={{ transform: `scaleY(${blink ? 0.1 : 1})`, transformOrigin: '90px 81px', transition: 'transform 70ms' }}>
                <rect x="60" y="70" width="15" height="22" rx="7.5" />
                <rect x="105" y="70" width="15" height="22" rx="7.5" />
                <circle cx="70" cy="75" r="2.4" fill="#0b0d0c" opacity="0.55" />
                <circle cx="115" cy="75" r="2.4" fill="#0b0d0c" opacity="0.55" />
              </g>
            )}
          </g>

          {/* mouth */}
          {worried ? (
            <path d="M82 108Q90 103 98 108" fill="none" stroke="#C5F432" strokeWidth="3" strokeLinecap="round" />
          ) : thinking ? (
            <g fill="#C5F432">
              <circle cx="82" cy="106" r="2" className={animate ? 'fizi-dot fizi-dot-1' : ''} />
              <circle cx="90" cy="106" r="2" className={animate ? 'fizi-dot fizi-dot-2' : ''} />
              <circle cx="98" cy="106" r="2" className={animate ? 'fizi-dot fizi-dot-3' : ''} />
            </g>
          ) : (
            <path d={joyful ? 'M79 102Q90 115 101 102' : 'M81 103Q90 111 99 103'} fill="none" stroke="#C5F432" strokeWidth="3" strokeLinecap="round" />
          )}

          {/* cheeks */}
          {joyful && (
            <g fill="#C5F432" opacity="0.35">
              <ellipse cx="56" cy="100" rx="6" ry="3.2" />
              <ellipse cx="124" cy="100" rx="6" ry="3.2" />
            </g>
          )}

          {/* chest lattice badge */}
          <g transform="translate(90 132)" opacity="0.75">
            <circle r="5.5" fill="#0f130e" />
            <circle r="1.6" fill="#E2FF7A" />
            {[0, 60, 120].map((a) => (
              <ellipse key={a} rx="4.4" ry="1.6" fill="none" stroke="#C5F432" strokeWidth="0.8" transform={`rotate(${a})`} />
            ))}
          </g>
        </g>

        {/* feet */}
        <path d="M70 145L66 154M110 145L114 154" stroke="#86AE12" strokeWidth="9" strokeLinecap="round" />
      </g>

      {/* thinking particles orbiting the head */}
      {thinking && animate && (
        <g className="fizi-particles" style={{ transformOrigin: '90px 90px' }}>
          <circle cx="90" cy="14" r="2.6" fill="#C5F432" opacity="0.85" />
          <circle cx="163" cy="100" r="2" fill="#E2FF7A" opacity="0.7" />
          <circle cx="24" cy="128" r="1.8" fill="#A8E000" opacity="0.7" />
        </g>
      )}
    </svg>
  );
}
