import React from 'react';
import { Brand, colors, clamp, ease } from '../shared/kit.jsx';

const WIDTH = 1920;
const HEIGHT = 1080;
const TAU = Math.PI * 2;

const cubicPoint = (a, b, c, d, t) => {
  const u = 1 - t;
  return {
    x: u * u * u * a[0] + 3 * u * u * t * b[0] + 3 * u * t * t * c[0] + t * t * t * d[0],
    y: u * u * u * a[1] + 3 * u * u * t * b[1] + 3 * u * t * t * c[1] + t * t * t * d[1],
  };
};

const route = (t) => cubicPoint([380, 650], [620, 370], [1220, 360], [1500, 630], t);

function SignalCatchMove({ t }) {
  const travel = ease(clamp(t));
  const ballX = 510 + travel * 820;
  const ballY = 390 + Math.sin(travel * Math.PI) * 92;
  const paddleX = 650 + ease(clamp((t - 0.08) / 0.84)) * 510;
  return (
    <g>
      <path d="M335 655 C520 500 760 485 945 520 S1245 625 1510 450" fill="none" stroke={colors.aqua} strokeOpacity=".18" strokeWidth="6" />
      <path d="M335 655 C520 500 760 485 945 520 S1245 625 1510 450" fill="none" stroke={colors.aqua} strokeOpacity=".62" strokeWidth="3" strokeDasharray="3 18" />
      <path d={`M ${paddleX - 112} 755 Q ${paddleX} 720 ${paddleX + 112} 755`} fill="none" stroke={colors.ink} strokeOpacity=".9" strokeWidth="16" strokeLinecap="round" />
      <circle cx={ballX} cy={ballY} r="58" fill="url(#trailer-aqua-glow)" />
      <circle cx={ballX} cy={ballY} r="19" fill={colors.aqua} />
      <circle cx={ballX - 6} cy={ballY - 7} r="5" fill={colors.ink} />
      <path d={`M ${ballX - 98} ${ballY + 58} Q ${ballX - 58} ${ballY + 92} ${ballX - 18} ${ballY + 96}`} fill="none" stroke={colors.gold} strokeWidth="4" strokeOpacity=".88" strokeLinecap="round" />
    </g>
  );
}

function TeachSteps({ t }) {
  const progress = ease(clamp(t));
  const x = 420 + progress * 990;
  const y = 620 - Math.sin(progress * Math.PI) * 175;
  return (
    <g>
      <path d="M330 690 C580 680 685 440 900 470 S1210 700 1500 420" fill="none" stroke={colors.panel} strokeWidth="44" strokeLinecap="round" />
      <path d="M330 690 C580 680 685 440 900 470 S1210 700 1500 420" fill="none" stroke={colors.aqua} strokeWidth="7" strokeLinecap="round" />
      {[0, 0.5, 1].map((step, i) => {
        const point = route(step);
        const active = Math.abs(progress - step) < 0.2;
        return (
          <g key={i} opacity={active ? 1 : 0.7}>
            <circle cx={point.x} cy={point.y} r={active ? 35 : 22} fill={active ? colors.gold : colors.panel} stroke={active ? colors.gold : colors.muted} strokeWidth="4" />
            <circle cx={point.x} cy={point.y} r="7" fill={colors.ink} />
          </g>
        );
      })}
      <circle cx={x} cy={y} r="14" fill={colors.ink} />
      <circle cx={x} cy={y} r="38" fill="none" stroke={colors.aqua} strokeOpacity=".52" strokeWidth="3" />
      <path d={`M ${x} ${y + 42} L ${x} ${y + 92}`} stroke={colors.gold} strokeWidth="4" strokeLinecap="round" />
    </g>
  );
}

function AlignedInput({ t }) {
  const progress = clamp(t);
  const playheadX = 340 + progress * 1160;
  const dots = [
    [390, 585], [535, 585], [680, 585], [825, 585], [970, 585], [1115, 585], [1260, 585], [1405, 585],
  ];
  return (
    <g>
      <path d="M320 585 H1510" stroke={colors.muted} strokeOpacity=".25" strokeWidth="4" />
      <path d="M340 585 C410 585 418 475 470 475 S535 700 585 700 S660 500 718 500 S790 642 845 642 S915 455 972 455 S1035 690 1095 690 S1170 495 1227 495 S1302 630 1358 630 S1430 510 1500 510" fill="none" stroke={colors.aqua} strokeWidth="9" strokeLinecap="round" strokeLinejoin="round" />
      {dots.map(([x, y], i) => (
        <g key={i}>
          <line x1={x} y1="620" x2={x} y2={i % 2 ? 730 : 680} stroke={colors.gold} strokeOpacity=".64" strokeWidth="4" />
          <circle cx={x} cy="585" r="13" fill={colors.gold} />
        </g>
      ))}
      <path d={`M ${playheadX} 390 V 780`} stroke={colors.ink} strokeOpacity=".72" strokeWidth="3" />
      <circle cx={playheadX} cy="585" r="24" fill={colors.aqua} stroke={colors.ink} strokeWidth="5" />
      <path d="M360 770 H1485" stroke={colors.mint} strokeOpacity=".38" strokeWidth="5" strokeDasharray="2 20" strokeLinecap="round" />
    </g>
  );
}

function ImitateRoute({ t }) {
  const progress = ease(clamp(t));
  const demo = route(progress);
  const imitate = cubicPoint([410, 690], [660, 400], [1220, 390], [1510, 600], progress);
  return (
    <g>
      <path d="M380 650 C620 370 1220 360 1500 630" fill="none" stroke="url(#trailer-route)" strokeOpacity=".92" strokeWidth="7" strokeLinecap="round" />
      <path d="M410 690 C660 400 1220 390 1510 600" fill="none" stroke={colors.mint} strokeOpacity=".68" strokeWidth="7" strokeLinecap="round" strokeDasharray="17 18" />
      <circle cx={demo.x} cy={demo.y} r="37" fill={colors.aqua} fillOpacity=".2" stroke={colors.aqua} strokeWidth="4" />
      <circle cx={demo.x} cy={demo.y} r="11" fill={colors.aqua} />
      <circle cx={imitate.x} cy={imitate.y} r="30" fill={colors.mint} fillOpacity=".2" stroke={colors.mint} strokeWidth="4" />
      <circle cx={imitate.x} cy={imitate.y} r="10" fill={colors.mint} />
      <path d={`M${demo.x} ${demo.y} L${imitate.x} ${imitate.y}`} stroke={colors.gold} strokeWidth="3" strokeDasharray="5 12" />
    </g>
  );
}

function CompareAttempts({ t }) {
  const sweep = ease(clamp(t));
  const topX = 450 + sweep * 900;
  const bottomX = 470 + sweep * 860;
  return (
    <g>
      <path d="M350 450 C590 320 820 325 1010 415 S1310 500 1510 360" fill="none" stroke={colors.aqua} strokeWidth="10" strokeLinecap="round" />
      <path d="M350 710 C590 580 820 585 1010 675 S1310 760 1510 620" fill="none" stroke={colors.mint} strokeWidth="10" strokeLinecap="round" />
      <path d="M350 450 C590 320 820 325 1010 415 S1310 500 1510 360" fill="none" stroke={colors.ink} strokeOpacity=".12" strokeWidth="34" />
      <path d="M350 710 C590 580 820 585 1010 675 S1310 760 1510 620" fill="none" stroke={colors.ink} strokeOpacity=".1" strokeWidth="34" />
      <circle cx={topX} cy={450 - Math.sin(sweep * Math.PI) * 120} r="23" fill={colors.aqua} />
      <circle cx={bottomX} cy={710 - Math.sin(sweep * Math.PI) * 120} r="23" fill={colors.mint} />
      <path d="M 820 365 V 625" stroke={colors.gold} strokeOpacity=".75" strokeWidth="3" strokeDasharray="8 18" />
      <circle cx="820" cy="365" r="18" fill={colors.gold} />
      <circle cx="820" cy="625" r="18" fill={colors.gold} />
    </g>
  );
}

function UnsupportedStop({ t }) {
  const approach = Math.min(1, ease(clamp(t / 0.72)));
  const point = cubicPoint([380, 660], [650, 370], [1000, 370], [1165, 570], approach);
  return (
    <g>
      <path d="M350 680 C620 390 970 365 1175 570" fill="none" stroke={colors.aqua} strokeWidth="9" strokeLinecap="round" />
      <path d="M1175 570 C1300 700 1420 700 1530 600" fill="none" stroke={colors.muted} strokeOpacity=".38" strokeWidth="7" strokeDasharray="12 20" strokeLinecap="round" />
      <path d="M1220 455 V690" stroke={colors.gold} strokeWidth="8" strokeLinecap="round" />
      <path d="M1196 478 L1244 526 M1244 478 L1196 526" stroke={colors.gold} strokeWidth="6" strokeLinecap="round" />
      <circle cx={point.x} cy={point.y} r="38" fill={colors.aqua} fillOpacity=".18" stroke={colors.aqua} strokeWidth="5" />
      <circle cx={point.x} cy={point.y} r="12" fill={colors.ink} />
      <path d="M1265 575 H1440" stroke={colors.muted} strokeOpacity=".18" strokeWidth="4" strokeDasharray="4 18" />
    </g>
  );
}

function SelectedWindow({ t }) {
  const focus = 0.5 + 0.5 * Math.sin(TAU * t);
  return (
    <g transform="translate(0 120) scale(1 0.8)">
      <rect x="380" y="270" width="950" height="520" rx="28" fill={colors.panel} stroke={colors.muted} strokeOpacity=".35" strokeWidth="5" />
      <rect x="500" y="350" width="930" height="520" rx="28" fill={colors.bg} stroke={colors.muted} strokeOpacity=".2" strokeWidth="5" />
      <rect x="610" y="205" width="910" height="535" rx="26" fill="#102a34" stroke={colors.aqua} strokeOpacity=".76" strokeWidth="7" />
      <path d="M610 285 H1520" stroke={colors.aqua} strokeOpacity=".35" strokeWidth="4" />
      <circle cx="650" cy="245" r="8" fill={colors.aqua} />
      <circle cx="680" cy="245" r="8" fill={colors.muted} fillOpacity=".75" />
      <circle cx="710" cy="245" r="8" fill={colors.muted} fillOpacity=".45" />
      <path d="M790 620 C940 455 1125 440 1360 545" fill="none" stroke={colors.aqua} strokeWidth="8" strokeLinecap="round" />
      <circle cx={935 + focus * 260} cy={520 + Math.sin(TAU * t) * 48} r="30" fill={colors.gold} />
      <path d="M1480 332 h-60 M1480 332 v60" stroke={colors.ink} strokeWidth="7" strokeLinecap="round" />
    </g>
  );
}

function SelectRegion({ t }) {
  const pulse = 0.6 + 0.4 * (0.5 + 0.5 * Math.sin(TAU * t));
  return (
    <g>
      <rect x="405" y="255" width="1120" height="570" rx="30" fill={colors.panel} stroke={colors.muted} strokeOpacity=".38" strokeWidth="5" />
      <path d="M520 670 C700 520 900 470 1090 530 S1330 690 1450 450" fill="none" stroke={colors.muted} strokeOpacity=".32" strokeWidth="9" />
      <circle cx="870" cy="520" r="62" fill={colors.aqua} fillOpacity=".64" />
      <path d="M920 570 C1040 610 1100 630 1180 700" fill="none" stroke={colors.gold} strokeWidth="5" strokeDasharray="8 15" />
      <rect x="780" y="405" width="560" height="275" rx="18" fill="none" stroke={colors.aqua} strokeWidth="8" strokeOpacity={pulse} />
      <path d="M780 475 v-70 h70 M1270 405 h70 v70 M780 610 v70 h70 M1270 680 h70 v-70" fill="none" stroke={colors.ink} strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="1340" cy="680" r="18" fill={colors.gold} />
    </g>
  );
}

function MaskedRegion({ t }) {
  const reveal = ease(clamp(t));
  const maskX = 1140 - reveal * 25;
  return (
    <g>
      <rect x="410" y="255" width="1120" height="570" rx="30" fill={colors.panel} stroke={colors.aqua} strokeOpacity=".5" strokeWidth="5" />
      <path d="M520 670 C700 520 900 470 1090 530 S1330 690 1450 450" fill="none" stroke={colors.aqua} strokeWidth="9" />
      <circle cx="870" cy="520" r="62" fill={colors.gold} fillOpacity=".86" />
      <rect x={maskX} y="350" width="250" height="250" rx="12" fill="#02070b" stroke={colors.muted} strokeWidth="4" />
      <path d="M1175 395 h55 M1202 368 v55" stroke={colors.muted} strokeOpacity=".42" strokeWidth="5" strokeLinecap="round" />
      <path d="M480 300 H1485" stroke={colors.muted} strokeOpacity=".18" strokeWidth="3" strokeDasharray="3 16" />
    </g>
  );
}

function OptionalSuggestion({ t }) {
  const orbit = 0.5 + 0.5 * Math.sin(TAU * t);
  return (
    <g>
      <circle cx="520" cy="540" r="120" fill="url(#trailer-aqua-glow)" />
      <circle cx="520" cy="540" r="55" fill={colors.panel} stroke={colors.aqua} strokeWidth="6" />
      <path d="M520 492 v96 M472 540 h96" stroke={colors.aqua} strokeWidth="5" strokeLinecap="round" />
      <path d="M575 540 C690 540 725 440 830 440" fill="none" stroke={colors.aqua} strokeWidth="5" strokeDasharray="8 15" />
      <path d="M575 540 C690 540 725 640 830 640" fill="none" stroke={colors.muted} strokeOpacity=".38" strokeWidth="5" strokeDasharray="8 15" />
      <rect x="830" y="365" width="510" height="150" rx="32" fill={colors.panel} stroke={colors.gold} strokeWidth="5" />
      <path d="M895 415 h250 M895 460 h360" stroke={colors.muted} strokeOpacity=".58" strokeWidth="10" strokeLinecap="round" />
      <circle cx="1370" cy="440" r={25 + orbit * 8} fill={colors.gold} fillOpacity=".78" />
      <path d="M875 575 C1010 575 1170 575 1340 575" fill="none" stroke={colors.mint} strokeOpacity=".55" strokeWidth="4" />
      <circle cx="915" cy="575" r="10" fill={colors.mint} />
    </g>
  );
}

function HumanReview({ t }) {
  const hoverX = 1185 + Math.sin(TAU * t) * 15;
  return (
    <g>
      <path d="M400 560 C600 560 700 430 875 430" fill="none" stroke={colors.gold} strokeWidth="6" strokeDasharray="5 16" />
      <rect x="790" y="345" width="360" height="170" rx="30" fill={colors.panel} stroke={colors.gold} strokeWidth="5" />
      <circle cx="868" cy="430" r="23" fill={colors.gold} />
      <path d="M920 397 h165 M920 445 h125" stroke={colors.muted} strokeOpacity=".72" strokeWidth="10" strokeLinecap="round" />
      <path d="M1150 430 C1290 430 1330 335 1480 335 M1150 430 C1290 430 1330 525 1480 525" fill="none" stroke={colors.aqua} strokeWidth="5" strokeDasharray="8 14" />
      <circle cx="1500" cy="335" r="35" fill={colors.panel} stroke={colors.mint} strokeWidth="5" />
      <path d="M1482 335 l13 13 26-28" fill="none" stroke={colors.mint} strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="1500" cy="525" r="35" fill={colors.panel} stroke={colors.muted} strokeWidth="5" />
      <path d="M1487 512 l26 26 M1513 512 l-26 26" stroke={colors.muted} strokeWidth="5" strokeLinecap="round" />
      <path d="M1230 455 C1220 438 1200 432 1189 447 L1170 474 C1162 485 1170 500 1183 500 H1225 L1245 548" fill="none" stroke={colors.ink} strokeWidth="10" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={hoverX} cy="432" r="11" fill={colors.gold} />
    </g>
  );
}

function ExportPackage({ t }) {
  const progress = ease(clamp(t));
  const packageX = 680 + progress * 180;
  return (
    <g>
      <path d="M405 690 H1460" stroke={colors.aqua} strokeOpacity=".2" strokeWidth="5" />
      <path d="M470 590 h260 l65 55 h300 v165 H470 Z" fill={colors.panel} stroke={colors.aqua} strokeWidth="5" strokeLinejoin="round" />
      <rect x={packageX} y="360" width="330" height="220" rx="22" fill="#0d1d25" stroke={colors.gold} strokeWidth="5" />
      <path d={`M${packageX + 165} 390 V550`} stroke={colors.gold} strokeOpacity=".8" strokeWidth="5" strokeDasharray="8 12" />
      <path d={`M${packageX + 90} 435 H${packageX + 240} M${packageX + 90} 475 H${packageX + 240}`} stroke={colors.muted} strokeOpacity=".62" strokeWidth="10" strokeLinecap="round" />
      <path d={`M${packageX + 165} 590 V650`} stroke={colors.ink} strokeWidth="4" strokeDasharray="4 11" />
      <circle cx="1325" cy="690" r="34" fill={colors.mint} fillOpacity=".8" />
      <path d="M1308 690 l12 12 25-27" fill="none" stroke={colors.bg} strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
    </g>
  );
}

function Artwork({ sceneId, t }) {
  switch (sceneId) {
    case 'start-with-a-move': return <SignalCatchMove t={t} />;
    case 'teach-a-round': return <TeachSteps t={t} />;
    case 'aligned-actions': return <AlignedInput t={t} />;
    case 'imitate-signal': return <ImitateRoute t={t} />;
    case 'compare-attempts': return <CompareAttempts t={t} />;
    case 'stop-unknown': return <UnsupportedStop t={t} />;
    case 'select-window': return <SelectedWindow t={t} />;
    case 'choose-region': return <SelectRegion t={t} />;
    case 'mask-before-review': return <MaskedRegion t={t} />;
    case 'optional-ai': return <OptionalSuggestion t={t} />;
    case 'review-suggestion': return <HumanReview t={t} />;
    case 'export-and-try': return <ExportPackage t={t} />;
    default: return <SignalCatchMove t={t} />;
  }
}

const TITLE_LAYOUT = {
  'start-with-a-move': { left: 250, top: 112, width: 1120, align: 'left', direction: -1, accent: colors.aqua },
  'teach-a-round': { left: 1020, top: 112, width: 570, align: 'right', direction: 1, accent: colors.gold },
  'aligned-actions': { left: 285, top: 112, width: 860, align: 'left', direction: -1, accent: colors.aqua },
  'imitate-signal': { left: 1060, top: 112, width: 530, align: 'right', direction: 1, accent: colors.mint },
  'compare-attempts': { left: 280, top: 112, width: 820, align: 'left', direction: -1, accent: colors.gold },
  'stop-unknown': { left: 250, top: 112, width: 1100, align: 'left', direction: -1, accent: colors.aqua },
  'select-window': { left: 260, top: 112, width: 900, align: 'left', direction: -1, accent: colors.mint },
  'choose-region': { left: 1000, top: 112, width: 590, align: 'right', direction: 1, accent: colors.aqua },
  'mask-before-review': { left: 280, top: 112, width: 730, align: 'left', direction: -1, accent: colors.gold },
  'optional-ai': { left: 1110, top: 112, width: 480, align: 'right', direction: 1, accent: colors.gold },
  'review-suggestion': { left: 280, top: 112, width: 780, align: 'left', direction: -1, accent: colors.mint },
};

function KineticTitle({ text, sceneId, t }) {
  const layout = TITLE_LAYOUT[sceneId] || TITLE_LAYOUT['start-with-a-move'];
  const entry = ease(clamp((t - 0.012) / 0.14));
  const underline = 72 + 235 * entry + 13 * Math.sin(TAU * t);
  return (
    <div style={{ position: 'absolute', left: layout.left, top: layout.top, width: layout.width, textAlign: layout.align, color: colors.ink, fontFamily: 'Inter, Arial, sans-serif' }}>
      <div style={{ fontSize: 88, lineHeight: 0.96, fontWeight: 800, letterSpacing: '0.01em', textTransform: 'uppercase', whiteSpace: 'nowrap', opacity: 0.24 + 0.76 * entry, scale: 0.92 + 0.08 * entry, translate: `${layout.direction * 54 * (1 - entry)}px ${18 * (1 - entry)}px`, textShadow: '0 4px 28px rgba(0, 0, 0, 0.82)' }}>
        {text}
      </div>
      <div style={{ display: 'inline-block', width: underline, height: 5, marginTop: 12, borderRadius: 999, background: layout.accent, opacity: 0.52 + 0.48 * entry }} />
    </div>
  );
}

function FinalCTA({ title, t }) {
  const entry = ease(clamp((t - 0.01) / 0.17));
  const shimmer = 0.72 + 0.28 * (0.5 + 0.5 * Math.sin(TAU * t));
  return (
    <div style={{ position: 'absolute', left: 230, top: 100, width: 1350, color: colors.ink, fontFamily: 'Inter, Arial, sans-serif' }}>
      <Brand x={230 + 42 * (1 - entry)} y={102} size={74} />
      <div style={{ marginLeft: 98, fontSize: 72, lineHeight: 0.94, fontWeight: 800, letterSpacing: '-0.025em', opacity: 0.34 + 0.66 * entry, translate: `0px ${22 * (1 - entry)}px`, textShadow: '0 4px 28px rgba(0, 0, 0, 0.86)' }}>
        ShadowPlayer
      </div>
      <div style={{ marginLeft: 98, marginTop: 14, fontSize: 46, lineHeight: 1, fontWeight: 800, letterSpacing: '0.035em', textTransform: 'uppercase', color: colors.aqua, opacity: shimmer * entry, translate: `0px ${26 * (1 - entry)}px`, whiteSpace: 'nowrap' }}>
        {title} · GITHUB RELEASES
      </div>
      <div style={{ width: 330 + 70 * entry, height: 5, marginLeft: 98, marginTop: 12, borderRadius: 999, background: colors.gold, opacity: 0.38 + 0.62 * entry }} />
    </div>
  );
}

export default function Shot({ scene, index, frame, globalFrame, durationInFrames, totalFrames, fps, scenes }) {
  const duration = Math.max(1, Number.isFinite(durationInFrames) ? durationInFrames : 1);
  const local = clamp((Number.isFinite(frame) ? frame : 0) / Math.max(1, duration - 1));
  const sceneId = scene && typeof scene.id === 'string' ? scene.id : '';
  const phase = clamp(local);
  const frameIn = 0.86 + 0.14 * ease(clamp((frame || 0) / Math.min(18, duration)));
  void index;
  void globalFrame;
  void totalFrames;
  void fps;
  void scenes;

  return (
    <div aria-hidden="true" style={{ position: 'absolute', left: 0, top: 0, width: WIDTH, height: HEIGHT, overflow: 'hidden', background: colors.bg, opacity: frameIn }}>
      <svg width={WIDTH} height={HEIGHT} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} preserveAspectRatio="xMidYMid meet" aria-hidden="true">
        <defs>
          <radialGradient id="trailer-aqua-glow">
            <stop offset="0%" stopColor={colors.aqua} stopOpacity=".78" />
            <stop offset="52%" stopColor={colors.aqua} stopOpacity=".24" />
            <stop offset="100%" stopColor={colors.aqua} stopOpacity="0" />
          </radialGradient>
          <linearGradient id="trailer-route" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor={colors.aqua} stopOpacity=".16" />
            <stop offset="50%" stopColor={colors.aqua} />
            <stop offset="100%" stopColor={colors.mint} stopOpacity=".72" />
          </linearGradient>
          <radialGradient id="trailer-vignette">
            <stop offset="28%" stopColor={colors.bg} stopOpacity="0" />
            <stop offset="100%" stopColor={colors.bg} stopOpacity=".78" />
          </radialGradient>
        </defs>
        <rect width={WIDTH} height={HEIGHT} fill={colors.bg} />
        <ellipse cx="1040" cy="540" rx="690" ry="390" fill="url(#trailer-aqua-glow)" opacity=".18" />
        <path d="M190 815 C410 760 570 835 785 795 S1180 740 1640 815" fill="none" stroke={colors.muted} strokeOpacity=".1" strokeWidth="3" />
        <rect width={WIDTH} height={HEIGHT} fill="url(#trailer-vignette)" />
        <g opacity={0.94}>
          <Artwork sceneId={sceneId} t={phase} />
        </g>
        <path d="M350 825 H1570" stroke={colors.aqua} strokeOpacity=".18" strokeWidth="2" />
      </svg>
      {sceneId === 'export-and-try' ? (
        <FinalCTA title={scene && typeof scene.titleText === 'string' ? scene.titleText : 'GET THE WINDOWS BETA'} t={phase} />
      ) : (
        <>
          <Brand x={112} y={88} size={84} />
          <KineticTitle text={scene && typeof scene.titleText === 'string' ? scene.titleText : 'MOVE'} sceneId={sceneId} t={phase} />
        </>
      )}
    </div>
  );
}

// OpenAI-Codex
