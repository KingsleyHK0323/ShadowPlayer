import React from 'react';
import { colors, clamp, ease } from '../shared/kit.jsx';

const WIDTH = 1920;
const HEIGHT = 1080;
const TAU = Math.PI * 2;
const CURVE = [[770, 790], [850, 430], [1370, 390], [1535, 705]];

function pointOnCurve(t) {
  const u = 1 - t;
  const [a, b, c, d] = CURVE;
  return {
    x: u * u * u * a[0] + 3 * u * u * t * b[0] + 3 * u * t * t * c[0] + t * t * t * d[0],
    y: u * u * u * a[1] + 3 * u * u * t * b[1] + 3 * u * t * t * c[1] + t * t * t * d[1],
  };
}

export default function Shot({ scene, index, frame, globalFrame, durationInFrames, totalFrames, fps, scenes }) {
  const lastFrame = Math.max(1, totalFrames - 1);
  const normalizedFrame = clamp((Number.isFinite(globalFrame) ? globalFrame : 0) / lastFrame);
  const loop = normalizedFrame >= 1 ? 0 : normalizedFrame;
  const playerProgress = 0.5 - 0.5 * Math.cos(TAU * loop);
  const shadowProgress = 0.5 - 0.5 * Math.cos(TAU * loop + Math.PI / 2);
  const guideProgress = 0.5 - 0.5 * Math.cos(TAU * loop - Math.PI / 2);
  const player = pointOnCurve(ease(clamp(playerProgress)));
  const shadow = pointOnCurve(ease(clamp(shadowProgress)));
  const guide = pointOnCurve(ease(clamp(guideProgress)));
  const pulse = 0.5 + 0.5 * Math.sin(TAU * loop);
  const contourShift = Math.sin(TAU * loop) * 8;
  void scene;
  void index;
  void frame;
  void durationInFrames;
  void fps;
  void scenes;

  return (
    <div aria-hidden="true" style={{ position: 'absolute', left: 0, top: 0, width: WIDTH, height: HEIGHT, overflow: 'hidden', background: colors.bg }}>
      <svg width={WIDTH} height={HEIGHT} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="xMidYMid meet" aria-hidden="true">
        <defs>
          <radialGradient id="hero-world-light" cx="62%" cy="58%" r="68%">
            <stop offset="0%" stopColor="#173844" stopOpacity=".86" />
            <stop offset="44%" stopColor="#0b2029" stopOpacity=".92" />
            <stop offset="100%" stopColor={colors.bg} stopOpacity="1" />
          </radialGradient>
          <radialGradient id="hero-core-glow">
            <stop offset="0%" stopColor={colors.aqua} stopOpacity=".78" />
            <stop offset="42%" stopColor={colors.aqua} stopOpacity=".24" />
            <stop offset="100%" stopColor={colors.aqua} stopOpacity="0" />
          </radialGradient>
          <linearGradient id="hero-orbit" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor={colors.aqua} stopOpacity=".06" />
            <stop offset="50%" stopColor={colors.aqua} stopOpacity=".8" />
            <stop offset="100%" stopColor={colors.mint} stopOpacity=".14" />
          </linearGradient>
          <linearGradient id="hero-trail" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor={colors.mint} stopOpacity=".08" />
            <stop offset="45%" stopColor={colors.mint} stopOpacity=".56" />
            <stop offset="100%" stopColor={colors.aqua} stopOpacity=".92" />
          </linearGradient>
        </defs>
        <rect width={WIDTH} height={HEIGHT} fill={colors.bg} />
        <circle cx={1250 + contourShift} cy="700" r="565" fill="url(#hero-world-light)" />
        <ellipse cx="1210" cy="720" rx="460" ry="310" fill="none" stroke="#19343d" strokeWidth="3" />
        <ellipse cx="1210" cy="720" rx="385" ry="252" fill="none" stroke="#1c3c45" strokeOpacity=".56" strokeWidth="2" transform="rotate(-18 1210 720)" />
        <ellipse cx="1220" cy="725" rx="320" ry="198" fill="none" stroke="#244b54" strokeOpacity=".34" strokeWidth="2" transform="rotate(22 1220 725)" />
        <path d="M 650 835 C 760 480 1170 350 1550 660" fill="none" stroke="#15313a" strokeWidth="42" strokeOpacity=".38" strokeLinecap="round" />
        <path d="M 650 835 C 760 480 1170 350 1550 660" fill="none" stroke="url(#hero-orbit)" strokeWidth="5" strokeLinecap="round" />
        <path d="M 730 875 C 905 700 1260 575 1615 785" fill="none" stroke="#8df3f4" strokeOpacity=".1" strokeWidth="2" />
        <path d={`M ${shadow.x} ${shadow.y} L ${player.x} ${player.y}`} stroke="url(#hero-trail)" strokeWidth="7" strokeLinecap="round" />
        <path d={`M ${player.x} ${player.y} Q ${(player.x + guide.x) / 2} ${(player.y + guide.y) / 2 - 38} ${guide.x} ${guide.y}`} fill="none" stroke={colors.gold} strokeOpacity=".48" strokeWidth="3" strokeDasharray="5 16" strokeLinecap="round" />
        <circle cx={shadow.x} cy={shadow.y} r="55" fill="url(#hero-core-glow)" opacity=".52" />
        <circle cx={shadow.x} cy={shadow.y} r="13" fill={colors.mint} fillOpacity=".66" />
        <circle cx={shadow.x} cy={shadow.y} r="24" fill="none" stroke={colors.mint} strokeOpacity=".45" strokeWidth="3" />
        <circle cx={guide.x} cy={guide.y} r={25 + pulse * 7} fill="none" stroke={colors.gold} strokeOpacity=".66" strokeWidth="3" />
        <circle cx={guide.x} cy={guide.y} r="6" fill={colors.gold} />
        <circle cx={player.x} cy={player.y} r="92" fill="url(#hero-core-glow)" />
        <circle cx={player.x} cy={player.y} r="27" fill={colors.aqua} />
        <circle cx={player.x - 7} cy={player.y - 8} r="8" fill={colors.ink} fillOpacity=".92" />
        <ellipse cx="1210" cy="955" rx={210 + pulse * 25} ry={28 + pulse * 5} fill="none" stroke={colors.aqua} strokeOpacity=".14" strokeWidth="3" />
        <ellipse cx="1210" cy="955" rx={155 + pulse * 18} ry="16" fill="none" stroke={colors.mint} strokeOpacity=".12" strokeWidth="2" />
      </svg>
    </div>
  );
}

// OpenAI-Codex
