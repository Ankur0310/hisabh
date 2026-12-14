import React from 'react';

/** Your dream life, drawn: the place you wrote, built up stage by stage as your real numbers move toward FIRE, and
 *  you in it at the age you'd be free at. A neutral character (no faces from photos). */
export interface Dream {
  template: 'hills' | 'parents' | 'abroad' | 'custom';
  me: 'man' | 'woman';
  place_name: string;
  home: 'cafe' | 'house' | 'apartment';
  name: string;
  with: ('partner' | 'kids' | 'parents')[];
  scenery: 'hills' | 'town' | 'city' | 'sea';
  text: string;
}

const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const mix = (c1: string, c2: string, t: number) => {
  const p = (c: string) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
  const a = p(c1);
  const b = p(c2);
  return `rgb(${a.map((v, i) => Math.round(v + (b[i] - v) * clamp(t))).join(',')})`;
};
/** Hair from dark to grey to white between 40 and 72. */
const hairColor = (age: number, young: string) =>
  age < 56 ? mix(young, '#8d8d8d', (age - 40) / 16) : mix('#8d8d8d', '#e8e8e8', (age - 56) / 16);
const SKIN = '#d9a27a';
const LINE = '#9c6a48';

const Person: React.FC<{ x: number; y: number; age: number; woman?: boolean; shirt: string; flip?: boolean }> = ({
  x,
  y,
  age,
  woman,
  shirt,
  flip,
}) => {
  const hy = y - 92; // head centre
  const hair = hairColor(age, woman ? '#2a1a12' : '#1f150f');
  const lines = (from: number, span = 12) => clamp((age - from) / span) * 0.75;
  const stoop = clamp((age - 62) / 12) * 6; // older: shoulders drop, head forward
  const recede = woman ? 0 : clamp((age - 44) / 22); // hairline goes back, then the top thins
  const glasses = age >= (woman ? 54 : 51);
  return (
    <g transform={`translate(${x} ${stoop}) ${flip ? 'scale(-1 1)' : ''}`}>
      {/* long hair behind the head */}
      {woman && (
        <path
          d={`M-23 ${hy - 4} Q-28 ${hy + 30 - clamp((age - 55) / 15) * 14} -16 ${hy + 40 - clamp((age - 55) / 15) * 18} L16 ${hy + 40 - clamp((age - 55) / 15) * 18} Q28 ${hy + 30 - clamp((age - 55) / 15) * 14} 23 ${hy - 4} Z`}
          fill={hair}
        />
      )}
      {/* body */}
      <path d={`M-36 ${y} L-31 ${y - 52 + stoop} Q0 ${y - 66 + stoop} 31 ${y - 52 + stoop} L36 ${y} Z`} fill={shirt} />
      {woman ? (
        <path d={`M-9 ${y - 61 + stoop} Q0 ${y - 50 + stoop} 9 ${y - 61 + stoop}`} stroke="#00000022" strokeWidth="2" fill="none" />
      ) : (
        <path d={`M-8 ${y - 62 + stoop} L0 ${y - 52 + stoop} L8 ${y - 62 + stoop}`} stroke="#00000030" strokeWidth="2" fill="none" />
      )}
      <rect x="-7" y={hy + 18} width="14" height="14" fill={SKIN} />
      {/* head */}
      <ellipse cx="-21" cy={hy + 2} rx="4" ry="6" fill={SKIN} />
      <ellipse cx="21" cy={hy + 2} rx="4" ry="6" fill={SKIN} />
      <ellipse cx="0" cy={hy} rx="20" ry={woman ? 22 : 23} fill={SKIN} />
      {/* hair on top */}
      {woman ? (
        <path d={`M-21 ${hy + 2} Q-23 ${hy - 27} 0 ${hy - 26} Q23 ${hy - 27} 21 ${hy + 2} Q14 ${hy - 14} 2 ${hy - 16} Q-12 ${hy - 10} -21 ${hy + 2} Z`} fill={hair} />
      ) : (
        <>
          <path d={`M-21 ${hy + 1} Q-22 ${hy - 14} -17 ${hy - 18} L-17 ${hy - 4} Z`} fill={hair} />
          <path d={`M21 ${hy + 1} Q22 ${hy - 14} 17 ${hy - 18} L17 ${hy - 4} Z`} fill={hair} />
          <path
            d={`M-19 ${hy - 8 - recede * 6} Q-21 ${hy - 27} 0 ${hy - 27} Q21 ${hy - 27} 19 ${hy - 8 - recede * 6} Q10 ${hy - 14 - recede * 9} 0 ${hy - 13 - recede * 10} Q-10 ${hy - 14 - recede * 9} -19 ${hy - 8 - recede * 6} Z`}
            fill={hair}
            opacity={1 - clamp((age - 56) / 16) * 0.85}
          />
        </>
      )}
      {/* brows, eyes, nose, smile */}
      <path d={`M-12 ${hy - 6} Q-8 ${hy - 9} -4 ${hy - 6}`} stroke={hairColor(age + 4, '#1f150f')} strokeWidth="2" fill="none" strokeLinecap="round" />
      <path d={`M4 ${hy - 6} Q8 ${hy - 9} 12 ${hy - 6}`} stroke={hairColor(age + 4, '#1f150f')} strokeWidth="2" fill="none" strokeLinecap="round" />
      <ellipse cx="-8" cy={hy} rx="2" ry="2.3" fill="#2b1d14" />
      <ellipse cx="8" cy={hy} rx="2" ry="2.3" fill="#2b1d14" />
      <path d={`M0 ${hy + 1} Q-3 ${hy + 8} 1 ${hy + 9}`} stroke={LINE} strokeWidth="1.4" fill="none" />
      <path d={`M-7 ${hy + 13} Q0 ${hy + 18} 7 ${hy + 13}`} stroke="#7a3b2a" strokeWidth="1.8" fill="none" strokeLinecap="round" />
      {/* beard shadow (men) */}
      {!woman && (
        <path
          d={`M-18 ${hy + 6} Q-16 ${hy + 24} 0 ${hy + 24} Q16 ${hy + 24} 18 ${hy + 6} Q12 ${hy + 19} 0 ${hy + 19} Q-12 ${hy + 19} -18 ${hy + 6} Z`}
          fill={hair}
          opacity={0.35 + clamp((age - 50) / 20) * 0.3}
        />
      )}
      {/* lines that come with age */}
      <g stroke={LINE} strokeWidth="1" fill="none" strokeLinecap="round">
        <path d={`M-9 ${hy - 15} Q0 ${hy - 17} 9 ${hy - 15}`} opacity={lines(42)} />
        <path d={`M-7 ${hy - 12} Q0 ${hy - 13.5} 7 ${hy - 12}`} opacity={lines(50)} />
        <path d={`M-15 ${hy - 1} L-18 ${hy - 3} M-15 ${hy + 1} L-18 ${hy + 2}`} opacity={lines(47)} />
        <path d={`M15 ${hy - 1} L18 ${hy - 3} M15 ${hy + 1} L18 ${hy + 2}`} opacity={lines(47)} />
        <path d={`M-10 ${hy + 3} Q-8 ${hy + 5} -6 ${hy + 3} M6 ${hy + 3} Q8 ${hy + 5} 10 ${hy + 3}`} opacity={lines(52)} />
        <path d={`M-7 ${hy + 6} Q-11 ${hy + 11} -9 ${hy + 15} M7 ${hy + 6} Q11 ${hy + 11} 9 ${hy + 15}`} opacity={lines(54)} />
        <path d={`M-4 ${hy + 21} Q0 ${hy + 23} 4 ${hy + 21}`} opacity={lines(62)} />
      </g>
      {glasses && (
        <g stroke="#3f3f46" strokeWidth="1.4" fill="#ffffff22">
          <circle cx="-8" cy={hy} r="5.5" />
          <circle cx="8" cy={hy} r="5.5" />
          <path d={`M-2.5 ${hy} L2.5 ${hy}`} />
        </g>
      )}
    </g>
  );
};

// ------------------------------------------------------------------ sceneries
const Sky: React.FC<{ id: string; top: string; bottom: string }> = ({ id, top, bottom }) => (
  <>
    <defs>
      <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor={top} />
        <stop offset="1" stopColor={bottom} />
      </linearGradient>
    </defs>
    <rect width="400" height="260" fill={`url(#${id})`} />
  </>
);
const Pine: React.FC<{ x: number; y: number; s?: number }> = ({ x, y, s = 1 }) => (
  <path d={`M${x} ${y - 36 * s} l${11 * s} ${24 * s} h${-22 * s} Z M${x} ${y - 22 * s} l${14 * s} ${22 * s} h${-28 * s} Z`} fill="#2f6b3d" />
);
const Scenery: React.FC<{ kind: Dream['scenery'] }> = ({ kind }) => {
  if (kind === 'sea')
    return (
      <>
        <Sky id="fs-sky-s" top="#7cc6f2" bottom="#e6f6ff" />
        <circle cx="335" cy="45" r="18" fill="#fde68a" />
        <rect y="118" width="400" height="52" fill="#38a8d8" />
        <path d="M0 138 Q100 130 200 138 T400 136" stroke="#ffffff99" strokeWidth="2" fill="none" />
        <path d="M0 165 Q200 150 400 165 L400 260 L0 260 Z" fill="#f0d9a7" />
      </>
    );
  if (kind === 'city')
    return (
      <>
        <Sky id="fs-sky-c" top="#a5c8e8" bottom="#eef5fb" />
        {[0, 38, 70, 112, 150, 196, 236, 280, 322, 360].map((x, i) => (
          <rect key={i} x={x} y={70 + ((i * 37) % 55)} width="40" height="200" fill={i % 2 ? '#9fb0c4' : '#b4c2d3'} />
        ))}
        <path d="M0 150 h400" stroke="#cbd5e1" strokeWidth="2" />
        <rect y="196" width="400" height="64" fill="#d6d3d1" />
        <path d="M0 222 h400" stroke="#fafaf9" strokeWidth="2" strokeDasharray="14 10" />
      </>
    );
  if (kind === 'town')
    return (
      <>
        <Sky id="fs-sky-t" top="#f8d8a8" bottom="#fdf3e2" />
        <circle cx="70" cy="55" r="20" fill="#fbbf24" opacity="0.8" />
        {[10, 70, 300, 350].map((x, i) => (
          <g key={x}>
            <rect x={x} y={120 + (i % 2) * 8} width="44" height="70" fill={['#e7c9a5', '#d9b38c', '#e9d5b5', '#d6b48f'][i]} />
            <path d={`M${x - 4} ${122 + (i % 2) * 8} l26 -20 l26 20 Z`} fill="#a16207" />
          </g>
        ))}
        <circle cx="270" cy="150" r="22" fill="#4d7c0f" />
        <rect x="267" y="150" width="6" height="40" fill="#713f12" />
        <rect y="190" width="400" height="70" fill="#d6b98c" />
      </>
    );
  return (
    <>
      <Sky id="fs-sky-h" top="#9fd3ef" bottom="#e9f6fb" />
      <path d="M0 120 L60 60 L110 105 L170 40 L240 110 L300 55 L360 100 L400 80 L400 160 L0 160 Z" fill="#7b8fa6" />
      <path d="M60 60 L75 75 L48 73 Z M170 40 L188 58 L154 57 Z M300 55 L316 70 L285 70 Z" fill="#f8fafc" />
      <path d="M0 150 Q100 115 200 140 T400 130 L400 260 L0 260 Z" fill="#5f9c63" />
      {[20, 45, 370, 392].map((x, i) => (
        <Pine key={x} x={x} y={182 - (i % 2) * 8} />
      ))}
      <path d="M0 200 Q200 185 400 200 L400 260 L0 260 Z" fill="#6fae6c" />
    </>
  );
};

// ------------------------------------------------------------------ the home, built stage by stage
const Building: React.FC<{ home: Dream['home']; name: string; stage: number; fill: number; lit: boolean }> = ({
  home,
  name,
  stage,
  fill,
  lit,
}) => {
  const top = home === 'apartment' ? 40 : 105;
  const wall = home === 'cafe' ? '#9a6b45' : home === 'house' ? '#f5f5f4' : '#e2e8f0';
  const roof = home === 'cafe' ? '#6b3f26' : home === 'house' ? '#b45309' : '#64748b';
  if (stage === 0)
    return (
      <g>
        <path d="M215 200 L365 200 M215 200 L215 190 M265 200 L265 190 M315 200 L315 190 M365 200 L365 190" stroke="#78350f" strokeWidth="2" />
        <path d="M215 192 Q240 196 265 192 T315 192 T365 192" stroke="#d6d3d1" strokeWidth="1.5" fill="none" />
        <rect x="248" y="140" width="84" height="34" rx="3" fill="#fef3c7" stroke="#78350f" strokeWidth="2" />
        <rect x="286" y="174" width="6" height="26" fill="#78350f" />
        <text x="290" y="154" textAnchor="middle" fontSize="8" fill="#78350f" fontFamily="system-ui, sans-serif">
          Coming soon
        </text>
        <text x="290" y="166" textAnchor="middle" fontSize="9" fontWeight="700" fill="#78350f" fontFamily="system-ui, sans-serif">
          {(name || 'Your home').slice(0, 16)}
        </text>
      </g>
    );
  if (stage === 1) {
    const posts = Math.max(2, Math.round(2 + fill * 5));
    return (
      <g>
        <rect x="210" y="194" width="160" height="8" fill="#a8a29e" />
        {Array.from({ length: posts }, (_, i) => (
          <rect key={i} x={215 + (i * 145) / 6} y={top + (200 - top) * (1 - Math.min(1, 0.4 + fill))} width="5" height={(200 - top) * Math.min(1, 0.4 + fill) - 6} fill="#c08a52" />
        ))}
        {fill > 0.5 && <path d={`M215 ${top + 30} H365`} stroke="#c08a52" strokeWidth="4" />}
        <path d={`M375 200 V${top + 10} M395 200 V${top + 10} M375 ${top + 40} H395 M375 ${top + 80} H395 M375 ${top + 120} H395`} stroke="#9ca3af" strokeWidth="2" />
      </g>
    );
  }
  const painted = stage >= 3;
  return (
    <g>
      {home === 'apartment' ? (
        <>
          <rect x="230" y={top} width="120" height={200 - top} fill={painted ? wall : '#d6d3d1'} />
          {stage === 2 && <rect x="230" y={200 - (200 - top) * fill} width="120" height={(200 - top) * fill} fill={wall} />}
          {[0, 1, 2, 3, 4].map((r) =>
            [0, 1, 2].map((c) => (
              <rect key={`${r}-${c}`} x={242 + c * 36} y={top + 12 + r * 30} width="22" height="18" fill={lit && r === 3 ? '#fde68a' : '#93c5fd'} opacity={stage >= 2 ? 1 : 0.4} />
            )),
          )}
          <rect x="236" y={top + 116} width="108" height="4" fill="#475569" />
        </>
      ) : (
        <>
          <rect x="215" y={top} width="150" height={200 - top} fill={painted ? wall : '#d6d3d1'} />
          {stage === 2 && <rect x="215" y={200 - (200 - top) * fill} width="150" height={(200 - top) * fill} fill={wall} />}
          {home === 'cafe' && painted && [115, 130, 145, 160, 175, 190].map((y) => <path key={y} d={`M215 ${y} H365`} stroke="#7f5535" strokeWidth="1" />)}
          <path d={`M205 ${top + 3} L290 ${top - 43} L375 ${top + 3} Z`} fill={painted ? roof : '#a8a29e'} />
          <rect x="232" y="130" width="34" height="30" fill={lit ? '#fde68a' : '#475569'} stroke="#57534e" strokeWidth="2" />
          <rect x="315" y="140" width="28" height="60" fill={painted ? '#5b3a24' : '#78716c'} />
          {(stage >= 3 || home === 'cafe') && (stage > 2 || fill > 0.7) && (
            <>
              <rect x="250" y={top - 25} width="80" height="20" rx="3" fill="#fef3c7" stroke="#6b3f26" />
              <text x="290" y={top - 11} textAnchor="middle" fontSize="10" fontWeight="700" fill="#6b3f26" fontFamily="system-ui, sans-serif">
                {(name || (home === 'cafe' ? 'My café' : 'Home')).slice(0, 16)}
              </text>
            </>
          )}
        </>
      )}
      {lit && (
        <>
          <path d={`M215 ${top + 5} Q250 ${top + 17} 290 ${top + 5} T365 ${top + 5}`} stroke="#78350f" strokeWidth="1" fill="none" />
          {[225, 245, 265, 285, 305, 325, 345].map((x, i) => (
            <circle key={x} cx={x} cy={top + 9 + (i % 2) * 3} r="2.5" fill="#fcd34d" />
          ))}
          {[222, 240, 340, 358].map((x) => (
            <g key={x}>
              <rect x={x - 5} y="190" width="10" height="10" fill="#b45309" />
              <circle cx={x} cy="186" r="5" fill={x % 2 ? '#f472b6' : '#facc15'} />
            </g>
          ))}
        </>
      )}
    </g>
  );
};

const PlaceSign: React.FC<{ text: string }> = ({ text }) =>
  text ? (
    <g>
      <rect x="372" y="206" width="4" height="40" fill="#78350f" />
      <path d="M318 206 h56 l8 8 l-8 8 h-56 Z" fill="#fef9c3" stroke="#78350f" />
      <text x="346" y="218" textAnchor="middle" fontSize="9" fontWeight="700" fill="#78350f" fontFamily="system-ui, sans-serif">
        {text.slice(0, 12)}
      </text>
    </g>
  ) : null;

/** Everyone in the scene: you always; the people you live with once the family has arrived. */
const People: React.FC<{ dream: Dream; age: number; family: boolean }> = ({ dream, age, family }) => {
  const woman = dream.me === 'woman';
  const w = family ? dream.with : [];
  const fig: React.ReactNode[] = [];
  let x = w.includes('parents') ? 125 : 95;
  if (w.includes('parents')) {
    fig.push(<Person key="p1" x={38} y={244} age={Math.min(92, age + 28)} shirt="#7c3aed" />);
    fig.push(<Person key="p2" x={78} y={246} age={Math.min(92, age + 26)} woman shirt="#0f766e" flip />);
  }
  fig.push(<Person key="me" x={x} y={240} age={age} woman={woman} shirt={woman ? '#be123c' : '#1d4ed8'} />);
  if (w.includes('partner')) {
    x += 52;
    fig.push(<Person key="pt" x={x} y={242} age={age - 2} woman={!woman} shirt={woman ? '#0f766e' : '#c2410c'} flip />);
  }
  return (
    <>
      {fig}
      {w.includes('kids') && (
        <g>
          <g transform={`translate(${x + 30} 104) scale(0.6)`}>
            <Person x={0} y={240} age={Math.max(8, age - 32)} shirt="#16a34a" />
          </g>
          <g transform={`translate(${x - 16} 108) scale(0.55)`}>
            <Person x={0} y={240} age={Math.max(6, age - 34)} woman shirt="#f59e0b" />
          </g>
        </g>
      )}
    </>
  );
};

/** The scene's layers, for a camera or a film to move around in (400 × 260 units). */
export const DreamLayers: React.FC<{ dream: Dream; age: number; stage: number; fill: number; t?: number }> = ({
  dream,
  age,
  stage,
  fill,
  t = 0,
}) => (
  <>
    <Scenery kind={dream.scenery} />
    <Ambient t={t} kind={dream.scenery} />
    <Building home={dream.home} name={dream.name || dream.place_name} stage={stage} fill={fill} lit={stage >= 4} />
    <PlaceSign text={dream.place_name} />
    <People dream={dream} age={age} family={stage >= 3} />
  </>
);

/** Clouds drifting and a few birds: the scene breathes in a film (t in seconds). */
const Ambient: React.FC<{ t: number; kind: Dream['scenery'] }> = ({ t, kind }) => {
  const cloud = (x0: number, y: number, s: number, speed: number) => {
    const x = ((x0 + t * speed) % 520) - 60;
    return (
      <g key={x0} transform={`translate(${x} ${y}) scale(${s})`} opacity="0.9">
        <ellipse cx="0" cy="0" rx="22" ry="9" fill="#ffffff" />
        <ellipse cx="14" cy="-5" rx="14" ry="9" fill="#ffffff" />
        <ellipse cx="-12" cy="-3" rx="11" ry="7" fill="#ffffff" />
      </g>
    );
  };
  const birds = kind === 'city' ? 0 : 3;
  return (
    <g>
      {cloud(40, 30, 1, 6)}
      {cloud(260, 52, 0.8, 4)}
      {cloud(420, 22, 0.6, 8)}
      {Array.from({ length: birds }, (_, i) => {
        const x = ((t * 18 + i * 22) % 480) - 40;
        const y = 70 + i * 7 + Math.sin(t * 2 + i) * 3;
        const w = Math.sin(t * 8 + i) * 2.5;
        return <path key={i} d={`M${x - 5} ${y - w} Q${x - 2} ${y - 2} ${x} ${y} Q${x + 2} ${y - 2} ${x + 5} ${y - w}`} stroke="#334155" strokeWidth="1.2" fill="none" />;
      })}
    </g>
  );
};

/** Where your face is in the scene, for a camera to move in on. */
export const meAt = (dream: Dream, stage: number) => ({ x: stage >= 3 && dream.with.includes('parents') ? 125 : 95, y: 152 });

export const DreamScene: React.FC<{ dream: Dream; age: number; stage: number; fill: number; className?: string; label?: string }> = ({
  dream,
  age,
  stage,
  fill,
  className,
  label,
}) => (
  <svg viewBox="0 0 400 260" className={className} role="img" aria-label={label ?? `Your dream at the stage ${stage + 1} of 5, you at ${Math.floor(age)}`}>
    <DreamLayers dream={dream} age={age} stage={stage} fill={fill} />
  </svg>
);

/** Kept for the story strip: the full dream at its final stage. */
export const FutureSelf: React.FC<{ dream: Dream; age: number; className?: string; label?: string }> = (p) => (
  <DreamScene {...p} stage={4} fill={1} />
);

/** Just your face at an age: for the month-by-month strip. */
export const FutureFace: React.FC<{ dream: Dream; age: number; className?: string }> = ({ dream, age, className }) => (
  <svg viewBox="52 110 80 80" className={className} role="img" aria-label={`You at ${Math.floor(age)}`}>
    <rect x="52" y="110" width="80" height="80" fill="#eef2f7" />
    <Person x={92} y={238} age={age} woman={dream.me === 'woman'} shirt={dream.me === 'woman' ? '#be123c' : '#1d4ed8'} />
  </svg>
);
