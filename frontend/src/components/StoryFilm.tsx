import React, { useEffect, useRef, useState } from 'react';
import { Dream, DreamLayers, meAt } from './FutureSelf';

/** This month's story as a short film (9:16): the camera moves through your dream, the house builds up from your
 *  good months, your age changes in front of you, and the words appear as they are spoken. The same frames are
 *  played here and can be rendered to a video file. Nothing leaves the device. */
export interface FilmScene {
  kind: 'life' | 'stage' | 'month' | 'step' | 'target' | 'goal' | 'move';
  title: string;
  narration: string;
  age: number;
  seconds: number;
  before?: number;
  target?: number;
  days?: number;
}
export interface Film {
  month: string;
  dream: Dream;
  level: { index: number; fill: number; name: string };
  scenes: FilmScene[];
}

export const W = 360;
export const H = 640;
const VIEW = { x: 0, y: 76, w: 360, h: 380 }; // the scene's window in the frame
const FADE = 0.4;

const ease = (u: number) => (u < 0 ? 0 : u > 1 ? 1 : u * u * (3 - 2 * u));
const lerp = (a: number, b: number, u: number) => a + (b - a) * u;

/** How long each scene lasts: long enough to read its words. */
export const durations = (f: Film) => f.scenes.map((s) => Math.max(s.seconds, s.narration.split(/\s+/).length / 2.6 + 1.4));
export const length = (f: Film) => durations(f).reduce((a, b) => a + b, 0);

export interface Frame {
  i: number;
  u: number; // 0–1 through this scene
  local: number; // seconds into this scene
  stage: number;
  fill: number;
  age: number;
  cam: { x: number; y: number; zoom: number };
  fade: number;
  words: number;
}

export function frameAt(f: Film, t: number): Frame {
  const d = durations(f);
  let i = 0;
  let start = 0;
  while (i < d.length - 1 && t >= start + d[i]) start += d[i++];
  const local = Math.max(0, t - start);
  const u = Math.min(1, local / d[i]);
  const s = f.scenes[i];
  const me = meAt(f.dream, 4);
  const wide = { x: 200, y: 140, zoom: 1 };
  let stage = 4;
  let fill = 1;
  let age = s.age;
  let cam = wide;
  const e = ease(u);
  switch (s.kind) {
    case 'life': // the dream, complete: drift in toward you
      cam = { x: lerp(200, me.x + 40, e), y: lerp(140, 165, e), zoom: lerp(1, 1.55, e) };
      break;
    case 'stage': {
      // today: watch your good months build it, from the empty plot to where you are
      const p = (f.level.index + f.level.fill) * ease(u * 1.4);
      stage = Math.min(f.level.index, Math.floor(p));
      fill = stage === f.level.index ? Math.min(f.level.fill, p - stage) : p - stage;
      cam = { x: lerp(270, 230, e), y: 140, zoom: lerp(1.3, 1.05, e) };
      break;
    }
    case 'month': // close on your face while the age changes
      age = lerp(s.before ?? s.age, s.age, ease((u - 0.2) / 0.5));
      cam = { x: me.x, y: me.y + 6, zoom: lerp(2.4, 2.9, e) };
      break;
    case 'step':
      stage = f.level.index;
      fill = f.level.fill;
      cam = { x: lerp(170, 230, e), y: 150, zoom: 1.3 };
      break;
    case 'target':
      cam = { x: 200, y: lerp(165, 140, e), zoom: lerp(1.7, 1, e) };
      break;
    case 'goal':
      cam = { x: lerp(230, 170, e), y: 150, zoom: 1.35 };
      break;
    case 'move':
      cam = { x: lerp(200, 205, e), y: 140, zoom: lerp(1.1, 1, e) };
      break;
  }
  const fade = Math.max(local < FADE && i > 0 ? 1 - local / FADE : 0, d[i] - local < FADE ? 1 - (d[i] - local) / FADE : 0, t < FADE ? 1 - t / FADE : 0);
  return { i, u, local, stage, fill, age, cam, fade, words: Math.floor(local / 0.32) + 1 };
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

const ageWords = (a: number) => {
  const y = Math.floor(a);
  const m = Math.floor((a - y) * 12);
  const wk = Math.round(((a - y) * 12 - m) * 4.35);
  return `${y}y ${m}m${wk ? ` ${wk}w` : ''}`;
};

/** One frame of the film, as SVG. */
export const FilmFrame: React.FC<{ film: Film; t: number; className?: string }> = ({ film, t, className }) => {
  const fr = frameAt(film, t);
  const s = film.scenes[fr.i];
  const d = durations(film);
  const k = (VIEW.h * fr.cam.zoom) / 260;
  const hw = VIEW.w / 2 / k;
  const hh = VIEW.h / 2 / k;
  const cx = Math.min(400 - hw, Math.max(hw, fr.cam.x));
  const cy = Math.min(260 - hh, Math.max(hh, fr.cam.y));
  const long = s.narration.length > 110;
  const shown = s.narration.split(/\s+/).slice(0, fr.words).join(' ');
  const lines = wrap(shown, long ? 32 : 26);
  const month = new Date(`${film.month}-01T00:00:00`).toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className={className} role="img" aria-label={s.narration}>
      <defs>
        <clipPath id="film-view">
          <rect x={VIEW.x} y={VIEW.y} width={VIEW.w} height={VIEW.h} rx="14" />
        </clipPath>
        <linearGradient id="film-bg" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#0f172a" />
          <stop offset="1" stopColor="#1e1b4b" />
        </linearGradient>
      </defs>
      <rect width={W} height={H} fill="url(#film-bg)" />
      {/* progress, like stories */}
      {d.map((_, j) => (
        <g key={j}>
          <rect x={12 + (j * (W - 24)) / d.length} y="14" width={(W - 24) / d.length - 4} height="3" rx="1.5" fill="#ffffff40" />
          <rect x={12 + (j * (W - 24)) / d.length} y="14" width={((W - 24) / d.length - 4) * (j < fr.i ? 1 : j === fr.i ? fr.u : 0)} height="3" rx="1.5" fill="#ffffff" />
        </g>
      ))}
      <text x="16" y="48" fontSize="15" fontWeight="600" fill="#ffffff" fontFamily="system-ui, sans-serif">
        {s.title}
      </text>
      <text x={W - 16} y="48" fontSize="12" fill="#c7d2fe" textAnchor="end" fontFamily="system-ui, sans-serif">
        {month}
      </text>
      <g clipPath="url(#film-view)">
        <g transform={`translate(${VIEW.x + VIEW.w / 2} ${VIEW.y + VIEW.h / 2}) scale(${k}) translate(${-cx} ${-cy})`}>
          <DreamLayers dream={film.dream} age={fr.age} stage={fr.stage} fill={fr.fill} t={t} />
        </g>
        <Overlay s={s} fr={fr} />
      </g>
      {lines.map((ln, j) => (
        <text key={j} x="20" y={490 + j * (long ? 25 : 30)} fontSize={long ? 18 : 22} fontWeight="600" fill="#ffffff" fontFamily="system-ui, sans-serif">
          {ln}
        </text>
      ))}
      <text x={W / 2} y={H - 18} fontSize="12" fill="#a5b4fc" textAnchor="middle" fontFamily="system-ui, sans-serif">
        hisabh · your dream life
      </text>
      <rect width={W} height={H} fill="#000000" opacity={fr.fade} />
    </svg>
  );
};

/** What floats over the scene: your age changing, the road to your target, the jar of days. */
const Overlay: React.FC<{ s: FilmScene; fr: Frame }> = ({ s, fr }) => {
  const by = VIEW.y + VIEW.h - 64;
  if (s.kind === 'month') {
    const younger = (s.before ?? s.age) > s.age;
    return (
      <g opacity={ease(fr.u * 4)}>
        <rect x="96" y={by} width="168" height="46" rx="23" fill="#0f172acc" />
        <text x="180" y={by + 30} textAnchor="middle" fontSize="20" fontWeight="700" fill={younger ? '#6ee7b7' : '#fda4af'} fontFamily="system-ui, sans-serif">
          {ageWords(fr.age)}
        </text>
      </g>
    );
  }
  if (s.kind === 'target' && s.target) {
    const u = ease(fr.u * 1.4);
    const freeX = 40 + ((s.age - 25) / 40) * 280;
    const tgtX = 40 + ((s.target - 25) / 40) * 280;
    return (
      <g opacity={ease(fr.u * 4)}>
        <rect x="20" y={by - 10} width="320" height="58" rx="14" fill="#0f172acc" />
        <path d={`M40 ${by + 22} H${lerp(40, 320, u)}`} stroke="#e2e8f0" strokeWidth="4" strokeLinecap="round" />
        {u > 0.5 && (
          <>
            <circle cx={freeX} cy={by + 22} r="7" fill="#34d399" />
            <text x={freeX} y={by + 4} textAnchor="middle" fontSize="12" fill="#6ee7b7" fontFamily="system-ui, sans-serif">
              free {Math.floor(s.age)}
            </text>
            <circle cx={tgtX} cy={by + 22} r="6" fill="#ffffff" />
            <text x={tgtX} y={by + 42} textAnchor="middle" fontSize="12" fill="#e2e8f0" fontFamily="system-ui, sans-serif">
              target {s.target}
            </text>
          </>
        )}
      </g>
    );
  }
  if (s.kind === 'move' && s.days) {
    const n = Math.min(8, Math.floor(fr.local * 3));
    const count = Math.round(s.days * ease(fr.u * 1.5));
    return (
      <g>
        <rect x="24" y={by - 50} width="96" height="96" rx="18" fill="#0f172acc" />
        <path d={`M44 ${by - 26} h56 v50 q0 12 -12 12 h-32 q-12 0 -12 -12 Z`} fill="#ffffff22" stroke="#e2e8f0" strokeWidth="2" />
        {Array.from({ length: n }, (_, j) => {
          const fall = Math.min(1, (fr.local * 3 - j) / 1.2);
          return <ellipse key={j} cx={60 + (j % 3) * 12} cy={lerp(by - 60, by + 24 - Math.floor(j / 3) * 7, ease(fall))} rx="7" ry="3.5" fill="#fbbf24" stroke="#b45309" />;
        })}
        <text x="72" y={by + 58} textAnchor="middle" fontSize="13" fill="#fde68a" fontFamily="system-ui, sans-serif">
          ₹10,000
        </text>
        <rect x="150" y={by - 30} width="186" height="56" rx="16" fill="#0f172acc" />
        <text x="243" y={by + 7} textAnchor="middle" fontSize="24" fontWeight="700" fill="#6ee7b7" fontFamily="system-ui, sans-serif">
          +{count} days free
        </text>
      </g>
    );
  }
  if (s.kind === 'step') {
    return (
      <g opacity={ease(fr.u * 4)}>
        <rect x="20" y={by} width="200" height="40" rx="20" fill="#059669" />
        <text x="120" y={by + 26} textAnchor="middle" fontSize="16" fontWeight="700" fill="#ffffff" fontFamily="system-ui, sans-serif">
          Your step for next month
        </text>
      </g>
    );
  }
  return null;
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
