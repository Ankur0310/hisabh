import React, { useEffect, useRef, useState } from 'react';
import { Dream, DreamLayers, meAt } from './FutureSelf';

/** This month's story as one short film (9:16), one continuous shot: the camera comes down from the sky onto your
 *  plot, watches this month build it (or the light dim and the work pause), then time-lapses to the life you wrote.
 *  The same frames are played here and can be rendered to a video file. Nothing leaves the device. */
export interface FilmScene {
  kind: 'today' | 'month' | 'step' | 'journey' | 'life';
  title: string;
  narration: string;
  age: number;
  before: number; // the person's age when the scene starts
  seconds: number;
  build: [number, number]; // stage + fill, from -> to
  light: [number, number]; // 1 bright, from -> to
  mood?: 'good' | 'steady' | 'bad';
}
export interface Film {
  month: string;
  dream: Dream;
  scenes: FilmScene[];
}

export const W = 360;
export const H = 640;
const IN = 0.6; // fade in from black
const OUT = 0.9; // and out at the end
const LAPSE = 9; // how much faster the clouds move in the time-lapse

const ease = (u: number) => (u < 0 ? 0 : u > 1 ? 1 : u * u * (3 - 2 * u));
const lerp = (a: number, b: number, u: number) => a + (b - a) * u;

/** How long each scene lasts: long enough to say its words. */
export const durations = (f: Film) => f.scenes.map((s) => Math.max(s.seconds, s.narration.split(/\s+/).length / 2.6 + 1.4));
export const length = (f: Film) => durations(f).reduce((a, b) => a + b, 0);

type Cam = { x: number; y: number; k: number }; // centre in scene units, k = pixels per unit
const SKY: Cam = { x: 250, y: -130, k: 1.1 };
const shot = (s: FilmScene, f: Film): Cam => {
  const me = meAt(f.dream, 4);
  return {
    today: { x: 215, y: 150, k: 1.4 },
    month: { x: 250, y: 160, k: 2.2 },
    step: { x: 240, y: 155, k: 1.9 },
    journey: { x: 200, y: 150, k: 0.92 },
    life: { x: me.x + 25, y: 180, k: 2.2 }, // faces above the words
  }[s.kind];
};

export interface Frame {
  i: number;
  u: number; // 0–1 through this scene
  local: number; // seconds into this scene
  build: number;
  light: number;
  age: number;
  cam: Cam;
  amb: number; // the clouds' clock: runs fast in the time-lapse
  working: boolean; // the builder at work (false: sitting with chai)
  glow: number; // warm light of a good month
  fade: number;
  words: number;
}

export function frameAt(f: Film, t: number): Frame {
  const d = durations(f);
  let i = 0;
  let start = 0;
  let lapsed = 0;
  while (i < d.length - 1 && t >= start + d[i]) {
    if (f.scenes[i].kind === 'journey') lapsed += d[i];
    start += d[i++];
  }
  const local = Math.max(0, t - start);
  const u = Math.min(1, local / d[i]);
  const s = f.scenes[i];
  const e = ease(u);
  const from = i ? shot(f.scenes[i - 1], f) : SKY;
  const to = shot(s, f);
  const cam = { x: lerp(from.x, to.x, e), y: lerp(from.y, to.y, e), k: lerp(from.k, to.k, e) };
  const grow = s.kind === 'journey' ? ease(u * 1.15) : ease((u - 0.15) / 0.7);
  let light = lerp(s.light[0], s.light[1], ease(u * 1.6));
  if (s.kind === 'journey') light *= 1 - 0.18 * Math.sin(u * Math.PI * 6) ** 2; // days and nights going by
  const total = length(f);
  return {
    i,
    u,
    local,
    build: lerp(s.build[0], s.build[1], grow),
    light,
    age: lerp(s.before, s.age, s.kind === 'journey' ? ease(u * 1.1) : e),
    cam,
    amb: t + LAPSE * (lapsed + (s.kind === 'journey' ? local : 0)),
    working: s.kind === 'month' ? s.mood !== 'bad' : s.kind === 'step' ? u > 0.55 : true,
    glow: s.kind === 'life' ? 0.5 + 0.5 * e : s.kind === 'month' && s.mood !== 'bad' ? Math.sin(u * Math.PI) : 0,
    fade: Math.max(t < IN ? 1 - t / IN : 0, total - t < OUT ? 1 - (total - t) / OUT : 0),
    words: Math.floor(local / 0.32) + 1,
  };
}

const wrap = (text: string, n: number) => {
  const lines: string[] = [];
  let line = '';
  for (const w of text.split(/\s+/)) {
    if ((line + ' ' + w).trim().length > n) {
      lines.push(line.trim());
      line = w;
    } else line += ' ' + w;
  }
  if (line.trim()) lines.push(line.trim());
  return lines;
};

const GROUND = { hills: '#6fae6c', sea: '#f0d9a7', city: '#d6d3d1', town: '#d6b98c' };
const TOP = { hills: '#9fd3ef', sea: '#7cc6f2', city: '#a5c8e8', town: '#f8d8a8' };

/** The sky above the scene and the ground below it, so the camera can go wide or come down from high up. */
const Beyond: React.FC<{ kind: Dream['scenery']; amb: number }> = ({ kind, amb }) => (
  <>
    <rect x="-200" y="-900" width="800" height="905" fill={TOP[kind]} />
    <rect x="-200" y="252" width="800" height="700" fill={GROUND[kind]} />
    {[0, 1].map((j) => (
      <g key={j} transform={`translate(${((j * 260 + amb * 5) % 560) - 80} ${-260 + j * 120}) scale(1.4)`} opacity="0.85">
        <ellipse cx="0" cy="0" rx="26" ry="10" fill="#ffffff" />
        <ellipse cx="16" cy="-6" rx="16" ry="10" fill="#ffffff" />
      </g>
    ))}
  </>
);

/** The sun, and a cloud that covers it when a month cost time. */
const Sun: React.FC<{ light: number; amb: number }> = ({ light, amb }) => {
  const cover = ease((1 - light) / 0.4);
  return (
    <g>
      <circle cx="265" cy="26" r="15" fill="#fde68a" />
      <circle cx="265" cy="26" r="24" fill="#fde68a" opacity={0.25 * (1 - cover)} />
      <g transform={`translate(${lerp(400, 266, cover) + Math.sin(amb) * 2} 30) scale(0.75)`} opacity={cover}>
        <ellipse cx="0" cy="0" rx="40" ry="16" fill="#94a3b8" />
        <ellipse cx="-18" cy="-10" rx="22" ry="14" fill="#a8b3c4" />
        <ellipse cx="16" cy="-12" rx="20" ry="13" fill="#a8b3c4" />
      </g>
    </g>
  );
};

/** The builder: hammering on a good day; on a paused one, sitting on the bricks with a cup of chai. */
const Builder: React.FC<{ working: boolean; t: number }> = ({ working, t }) => {
  const swing = Math.sin(t * 9) * 35;
  return (
    <g transform="translate(192 206)">
      {[0, 1, 2].map((r) => [0, 1, 2 - r].slice(0, 3 - r).map((c) => <rect key={`${r}${c}`} x={-6 + c * 13 + r * 6} y={-7 - r * 7} width="12" height="6" fill="#b45309" stroke="#7c2d12" strokeWidth="0.6" />))}
      {working ? (
        <g transform="translate(-22 0)">
          <rect x="-5" y="-22" width="4" height="22" fill="#334155" />
          <rect x="1" y="-22" width="4" height="22" fill="#334155" />
          <rect x="-7" y="-42" width="14" height="22" rx="3" fill="#f97316" />
          <circle cx="0" cy="-49" r="6.5" fill="#d9a27a" />
          <path d="M-8 -50 Q0 -62 8 -50 Z" fill="#facc15" />
          <g transform={`rotate(${swing - 20} 5 -38)`}>
            <rect x="4" y="-40" width="16" height="3.5" rx="1.5" fill="#d9a27a" />
            <rect x="18" y="-46" width="3" height="14" fill="#78350f" />
            <rect x="15" y="-48" width="9" height="5" fill="#475569" />
          </g>
          {Math.sin(t * 9) > 0.8 && <circle cx="30" cy="-18" r="2.5" fill="#fef3c7" opacity="0.9" />}
        </g>
      ) : (
        <g transform="translate(14 -20)">
          <rect x="-7" y="-20" width="14" height="20" rx="3" fill="#f97316" />
          <path d="M-5 0 h12 v4 h-12 Z M5 0 v14 M-3 0 v14" stroke="#334155" strokeWidth="4" />
          <circle cx="0" cy="-27" r="6.5" fill="#d9a27a" />
          <path d="M-8 -28 Q0 -40 8 -28 Z" fill="#facc15" />
          <rect x="7" y="-14" width="6" height="7" rx="1" fill="#f8fafc" />
          {[0, 1].map((j) => (
            <path key={j} d={`M${9 + j * 3} -17 q-2 -${4 + ((t * 2 + j) % 1) * 4} 1 -${8 + ((t * 2 + j) % 1) * 4}`} stroke="#f1f5f9" strokeWidth="1" fill="none" opacity={0.7 - ((t * 2 + j) % 1) * 0.6} />
          ))}
        </g>
      )}
    </g>
  );
};

/** One frame of the film, as SVG. */
export const FilmFrame: React.FC<{ film: Film; t: number; className?: string }> = ({ film, t, className }) => {
  const fr = frameAt(film, t);
  const s = film.scenes[fr.i];
  const { k } = fr.cam;
  const hw = W / 2 / k;
  const cx = Math.min(400 - hw, Math.max(hw, fr.cam.x));
  const stage = Math.min(4, Math.floor(fr.build + 1e-6));
  const fill = stage >= 4 ? 1 : fr.build - stage;
  const lines = wrap(s.narration.split(/\s+/).slice(0, fr.words).join(' '), 28);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className={className} role="img" aria-label={s.narration}>
      <defs>
        <linearGradient id="film-shade" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#000000" stopOpacity="0" />
          <stop offset="1" stopColor="#000000" stopOpacity="0.75" />
        </linearGradient>
      </defs>
      <g transform={`translate(${W / 2} ${H / 2}) scale(${k}) translate(${-cx} ${-fr.cam.y})`}>
        <Beyond kind={film.dream.scenery} amb={fr.amb} />
        <DreamLayers dream={film.dream} age={fr.age} stage={stage} fill={fill} t={fr.amb} />
        {stage < 3 && <Builder working={fr.working} t={t} />}
        <Sun light={fr.light} amb={fr.amb} />
      </g>
      <rect width={W} height={H} fill="#f59e0b" opacity={0.14 * fr.glow} />
      <rect width={W} height={H} fill="#1e293b" opacity={(1 - fr.light) * 0.85} />
      <rect y={H - 210} width={W} height="210" fill="url(#film-shade)" />
      {lines.map((ln, j) => (
        <text key={j} x={W / 2} y={H - 40 - (lines.length - 1 - j) * 28} fontSize="20" fontWeight="600" fill="#ffffff" textAnchor="middle" fontFamily="system-ui, sans-serif">
          {ln}
        </text>
      ))}
      <text x={W - 14} y="26" fontSize="11" fill="#ffffffaa" textAnchor="end" fontFamily="system-ui, sans-serif">
        hisabh
      </text>
      <rect width={W} height={H} fill="#000000" opacity={fr.fade} />
    </svg>
  );
};

/** The player on the plan page: plays the film, reads the words aloud with the browser's own voice. */
export const StoryFilm: React.FC<{ film: Film; className?: string }> = ({ film, className }) => {
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(false);
  const raf = useRef<number | null>(null);
  const spoken = useRef(-1);
  const total = length(film);
  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    const tick = (now: number) => {
      setT((x) => {
        const next = x + (now - last) / 1000;
        last = now;
        if (next >= total) {
          setPlaying(false);
          return total;
        }
        return next;
      });
      raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => {
      if (raf.current) cancelAnimationFrame(raf.current);
    };
  }, [playing, total]);
  const i = frameAt(film, t).i;
  useEffect(() => {
    if (!playing || spoken.current === i) return;
    spoken.current = i;
    try {
      window.speechSynthesis?.cancel();
      const u = new SpeechSynthesisUtterance(film.scenes[i].narration);
      u.lang = 'en-IN';
      u.rate = 0.95;
      window.speechSynthesis?.speak(u);
    } catch {
      /* reading aloud is a nicety */
    }
  }, [i, playing, film]);
  const toggle = () => {
    if (playing) {
      setPlaying(false);
      try {
        window.speechSynthesis?.cancel();
      } catch {
        /* nothing to stop */
      }
      return;
    }
    if (t >= total) setT(0);
    spoken.current = -1;
    setPlaying(true);
  };
  return (
    <button type="button" onClick={toggle} className={`relative block overflow-hidden rounded-2xl ${className ?? ''}`} aria-label={playing ? 'Pause the story' : 'Play the story'}>
      <FilmFrame film={film} t={t} className="block w-full" />
      {!playing && (
        <span className="absolute inset-0 flex items-center justify-center">
          <span className="flex h-16 w-16 items-center justify-center rounded-full bg-white/90 text-2xl text-slate-900 shadow-lg">{t >= total ? '↻' : '▶'}</span>
        </span>
      )}
    </button>
  );
};
