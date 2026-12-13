import React from 'react';

/** The future you, drawn: the life you wrote (a café in the hills, a home by the sea…) and you in it at the age
 *  you'd be free at. The scene never changes month to month; only the people in it age or grow younger. */
export interface Dream {
  me: 'man' | 'woman';
  partner: boolean;
  place: 'hills' | 'beach' | 'city';
  has: 'cafe' | 'home' | 'none';
  name: string;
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

const Hills: React.FC = () => (
  <>
    <defs>
      <linearGradient id="fs-sky-h" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#9fd3ef" />
        <stop offset="1" stopColor="#e9f6fb" />
      </linearGradient>
    </defs>
    <rect width="400" height="260" fill="url(#fs-sky-h)" />
    <path d="M0 120 L60 60 L110 105 L170 40 L240 110 L300 55 L360 100 L400 80 L400 160 L0 160 Z" fill="#7b8fa6" />
    <path d="M60 60 L75 75 L48 73 Z M170 40 L188 58 L154 57 Z M300 55 L316 70 L285 70 Z" fill="#f8fafc" />
    <path d="M0 150 Q100 115 200 140 T400 130 L400 260 L0 260 Z" fill="#5f9c63" />
    {[20, 45, 340, 368, 385].map((x, i) => (
      <path key={i} d={`M${x} ${150 - (i % 2) * 8} l12 30 h-24 Z M${x} ${136 - (i % 2) * 8} l9 22 h-18 Z`} fill="#2f6b3d" />
    ))}
    <path d="M0 200 Q200 185 400 200 L400 260 L0 260 Z" fill="#6fae6c" />
  </>
);
const Beach: React.FC = () => (
  <>
    <defs>
      <linearGradient id="fs-sky-b" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stopColor="#7cc6f2" />
        <stop offset="1" stopColor="#e6f6ff" />
      </linearGradient>
    </defs>
    <rect width="400" height="260" fill="url(#fs-sky-b)" />
    <circle cx="330" cy="50" r="20" fill="#fde68a" />
    <rect y="120" width="400" height="50" fill="#38a8d8" />
    <path d="M0 140 Q100 132 200 140 T400 138" stroke="#ffffff99" strokeWidth="2" fill="none" />
    <path d="M0 165 Q200 150 400 165 L400 260 L0 260 Z" fill="#f0d9a7" />
    <path d="M40 170 Q46 120 60 95" stroke="#7c5a3a" strokeWidth="5" fill="none" />
    <path d="M60 95 q-30 -5 -40 10 M60 95 q-10 -25 -35 -25 M60 95 q20 -20 40 -12 M60 95 q30 0 35 20" stroke="#2f7d4a" strokeWidth="6" fill="none" strokeLinecap="round" />
  </>
);
const City: React.FC = () => (
  <>
    <rect width="400" height="260" fill="#cfe3f3" />
    {[0, 45, 80, 130, 190, 240, 290, 340].map((x, i) => (
      <rect key={i} x={x} y={60 + ((i * 37) % 60)} width="44" height="200" fill={i % 2 ? '#94a3b8' : '#a8b5c6'} />
    ))}
    <rect y="190" width="400" height="70" fill="#d6d3d1" />
  </>
);

const Cafe: React.FC<{ name: string }> = ({ name }) => (
  <g>
    <rect x="215" y="105" width="150" height="95" fill="#9a6b45" />
    {[115, 130, 145, 160, 175, 190].map((y) => (
      <path key={y} d={`M215 ${y} H365`} stroke="#7f5535" strokeWidth="1" />
    ))}
    <path d="M205 108 L290 62 L375 108 Z" fill="#6b3f26" />
    <rect x="250" y="80" width="80" height="20" rx="3" fill="#fef3c7" stroke="#6b3f26" />
    <text x="290" y="94" textAnchor="middle" fontSize="10" fontWeight="700" fill="#6b3f26" fontFamily="system-ui, sans-serif">
      {(name || 'My café').slice(0, 16)}
    </text>
    <rect x="232" y="130" width="34" height="30" fill="#fde68a" stroke="#6b3f26" strokeWidth="2" />
    <rect x="315" y="140" width="28" height="60" fill="#5b3a24" />
    <path d="M215 110 Q250 122 290 110 T365 110" stroke="#78350f" strokeWidth="1" fill="none" />
    {[225, 245, 265, 285, 305, 325, 345].map((x, i) => (
      <circle key={x} cx={x} cy={114 + (i % 2) * 3} r="2.5" fill="#fcd34d" />
    ))}
  </g>
);
const Home: React.FC = () => (
  <g>
    <rect x="225" y="110" width="130" height="90" fill="#f5f5f4" />
    <path d="M215 112 L290 66 L365 112 Z" fill="#b45309" />
    <rect x="240" y="130" width="30" height="26" fill="#bae6fd" stroke="#78716c" strokeWidth="2" />
    <rect x="305" y="140" width="28" height="60" fill="#92400e" />
  </g>
);

export const FutureSelf: React.FC<{ dream: Dream; age: number; className?: string; label?: string }> = ({
  dream,
  age,
  className,
  label,
}) => {
  const woman = dream.me === 'woman';
  return (
    <svg viewBox="0 0 400 260" className={className} role="img" aria-label={label ?? `You at ${Math.floor(age)}`}>
      {dream.place === 'beach' ? <Beach /> : dream.place === 'city' ? <City /> : <Hills />}
      {dream.has === 'cafe' ? <Cafe name={dream.name} /> : dream.has === 'home' ? <Home /> : null}
      {/* the two of you at a table outside */}
      <Person x={dream.partner ? 92 : 120} y={238} age={age} woman={woman} shirt={woman ? '#be123c' : '#1d4ed8'} />
      {dream.partner && <Person x={168} y={240} age={age - 2} woman={!woman} shirt={woman ? '#0f766e' : '#c2410c'} flip />}
      <rect x={dream.partner ? 70 : 90} y="214" width={dream.partner ? 120 : 70} height="8" rx="2" fill="#78350f" />
      <rect x={dream.partner ? 126 : 121} y="222" width="8" height="38" fill="#78350f" />
      <g>
        <rect x={dream.partner ? 112 : 115} y="204" width="10" height="10" rx="2" fill="#fafaf9" />
        {dream.partner && <rect x="140" y="204" width="10" height="10" rx="2" fill="#fafaf9" />}
      </g>
    </svg>
  );
};

/** Just your face at an age: for the month-by-month strip. */
export const FutureFace: React.FC<{ dream: Dream; age: number; className?: string }> = ({ dream, age, className }) => (
  <svg viewBox="52 110 80 80" className={className} role="img" aria-label={`You at ${Math.floor(age)}`}>
    <rect x="52" y="110" width="80" height="80" fill="#eef2f7" />
    <Person x={92} y={238} age={age} woman={dream.me === 'woman'} shirt={dream.me === 'woman' ? '#be123c' : '#1d4ed8'} />
  </svg>
);
