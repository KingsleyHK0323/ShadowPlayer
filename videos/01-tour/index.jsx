import React from "react";
import { Brand, clamp, colors, Cursor, ease } from "../shared/kit.jsx";

const lerp = (a, b, t) => a + (b - a) * t;

function Backdrop({ frame = 0, glow = colors.aqua, offset = 0 }) {
  const drift = Math.sin((frame + offset) / 54) * 9;
  return (
    <>
      <div
        aria-hidden="true"
        style={{
          position: "absolute",
          inset: 0,
          background:
            "radial-gradient(ellipse at 53% 42%, #15333b 0%, #0b1d26 38%, #061017 82%)",
        }}
      />
      <svg
        aria-hidden="true"
        viewBox="0 0 1920 1080"
        style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}
      >
        <path
          d={"M-120 725 C190 635 320 730 560 650 S1015 560 1240 645 S1650 730 2050 585"}
          fill="none"
          stroke={glow}
          strokeWidth="2"
          opacity="0.08"
          transform={"translate(0 " + drift + ")"}
        />
        <path
          d="M-80 805 C230 720 440 820 700 730 S1100 650 1325 735 S1735 815 2010 690"
          fill="none"
          stroke="#b2d6dc"
          strokeWidth="1.5"
          opacity="0.07"
          transform={"translate(0 " + -drift + ")"}
        />
        <path
          d="M-40 850 C255 805 425 875 660 820 S1070 735 1320 808 S1690 875 1990 775"
          fill="none"
          stroke="#a7c2cb"
          strokeWidth="1"
          opacity="0.045"
        />
      </svg>
    </>
  );
}

function Platform({ x, y, width = 560, height = 210, accent = colors.aqua }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 600 250"
      style={{
        position: "absolute",
        left: x,
        top: y,
        width,
        height,
        overflow: "visible",
        pointerEvents: "none",
      }}
    >
      <polygon points="300,70 590,150 300,230 10,150" fill="#07121a" opacity="0.78" />
      <polygon points="10,105 300,185 300,230 10,150" fill="#0b1b23" />
      <polygon points="300,185 590,105 590,150 300,230" fill="#09161e" />
      <polygon points="300,25 590,105 300,185 10,105" fill="#17313a" />
      <path
        d="M10 105 L300 185 L590 105"
        fill="none"
        stroke={accent}
        strokeWidth="3"
        opacity="0.66"
      />
      <path
        d="M70 105 L300 168 L525 105"
        fill="none"
        stroke="#d9edf0"
        strokeWidth="1.5"
        opacity="0.16"
      />
    </svg>
  );
}

function Capsule({ x, y, scale = 1, angle = 0, opacity = 1, tint = colors.aqua }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 100 120"
      style={{
        position: "absolute",
        left: x - 50,
        top: y - 60,
        width: 100 * scale,
        height: 120 * scale,
        overflow: "visible",
        pointerEvents: "none",
        opacity,
        transform: "rotate(" + angle + "deg)",
        transformOrigin: "50% 60%",
      }}
    >
      <ellipse cx="50" cy="105" rx="33" ry="9" fill="#02080d" opacity="0.45" />
      <rect x="26" y="26" width="48" height="72" rx="24" fill="#0c2931" />
      <rect x="29" y="18" width="42" height="72" rx="21" fill={tint} />
      <path
        d="M38 25 C42 20 53 19 59 24 L59 74 C53 80 44 80 38 75 Z"
        fill="#e5ffff"
        opacity="0.34"
      />
      <path d="M34 62 L66 62" stroke="#0d5860" strokeWidth="4" opacity="0.55" />
      <circle cx="50" cy="35" r="5" fill={colors.ink} opacity="0.9" />
    </svg>
  );
}

function Signal({ x, y, size = 78, progress = 1 }) {
  const pulse = 0.55 + ease(progress) * 0.35;
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 120 120"
      style={{
        position: "absolute",
        left: x - size / 2,
        top: y - size / 2,
        width: size,
        height: size,
        overflow: "visible",
        pointerEvents: "none",
      }}
    >
      <circle cx="60" cy="60" r="42" fill="none" stroke={colors.gold} strokeWidth="2" opacity={pulse * 0.42} />
      <circle cx="60" cy="60" r="29" fill="none" stroke={colors.gold} strokeWidth="3" opacity={pulse} />
      <path d="M60 40 L80 60 L60 80 L40 60 Z" fill={colors.gold} />
      <circle cx="60" cy="60" r="7" fill={colors.ink} />
    </svg>
  );
}

function Track({ d, progress = 1, color = colors.gold, width = 5, opacity = 0.95, dash = "1" }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 1920 1080"
      style={{ position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none" }}
    >
      <path
        d={d}
        fill="none"
        stroke={color}
        strokeWidth={width}
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeDasharray={dash}
        strokeDashoffset={dash === "1" ? 1 - clamp(progress) : 0}
        pathLength={dash === "1" ? 1 : undefined}
        opacity={opacity}
      />
    </svg>
  );
}

function Marker({ x, y, size = 24, color = colors.mint, opacity = 1 }) {
  return (
    <div
      aria-hidden="true"
      style={{
        position: "absolute",
        left: x - size / 2,
        top: y - size / 2,
        width: size,
        height: size,
        borderRadius: "50%",
        border: "3px solid " + color,
        background: "#08171d",
        boxShadow: "inset 0 0 0 5px #08171d",
        opacity,
      }}
    />
  );
}

function Wordmark({ x, y, children, size = 48, color = colors.ink, weight = 700, letterSpacing = 2.4 }) {
  return (
    <div
      aria-hidden="true"
      style={{
        position: "absolute",
        left: x,
        top: y,
        color,
        fontFamily: "Inter, Arial, sans-serif",
        fontSize: size,
        fontWeight: weight,
        lineHeight: 1.08,
        letterSpacing,
        textShadow: color === colors.ink ? "0 2px 16px rgba(0,0,0,0.38)" : "none",
        whiteSpace: "nowrap",
        pointerEvents: "none",
      }}
    >
      {children}
    </div>
  );
}

function SceneOne({ p, frame }) {
  const x = lerp(380, 1370, p);
  const y = 650 - Math.sin(p * Math.PI) * 190;
  return (
    <>
      <Backdrop frame={frame} />
      <Platform x={130} y={650} width={650} height={228} accent={colors.gold} />
      <Platform x={1120} y={530} width={620} height={218} />
      <Track d="M405 660 C590 615 620 420 845 414 C1040 410 1100 595 1370 610" progress={p} />
      <Capsule x={610} y={588} scale={0.8} opacity={0.15} angle={-18} />
      <Capsule x={900} y={420} scale={0.9} opacity={0.24} angle={8} />
      <Capsule x={x} y={y} scale={1.12} angle={lerp(-18, 8, p)} tint={colors.ink} />
      <Signal x={1450} y={548} size={96} progress={p} />
      <Brand x={112} y={84} size={70} />
      <Wordmark x={202} y={91} size={54}>ShadowPlayer</Wordmark>
      <Wordmark x={116} y={226} size={46}>START WITH A DEMONSTRATION</Wordmark>
    </>
  );
}

function SceneTwo({ p, frame }) {
  const points = [340, 620, 900, 1180, 1460];
  const runnerY = p < 0.32
    ? lerp(660, 535, ease(p / 0.32))
    : p < 0.66
      ? lerp(535, 650, ease((p - 0.32) / 0.34))
      : lerp(650, 590, ease((p - 0.66) / 0.34));
  return (
    <>
      <Backdrop frame={frame} glow={colors.gold} offset={18} />
      <Platform x={210} y={590} width={1450} height={275} accent={colors.gold} />
      <Track d="M330 660 C525 620 600 530 770 535 C945 540 1015 660 1190 650 C1320 643 1390 585 1530 590" progress={p} width={20} opacity={0.12} />
      <Track d="M330 660 C525 620 600 530 770 535 C945 540 1015 660 1190 650 C1320 643 1390 585 1530 590" progress={p} width={8} />
      {points.map((x, index) => {
        const lit = clamp((p * 1.42 - index * 0.17) / 0.58);
        return (
          <React.Fragment key={x}>
            <Marker x={x} y={index % 2 === 0 ? 640 : 550} color={colors.gold} opacity={0.25 + lit * 0.75} size={30 + lit * 13} />
            <Capsule
              x={x}
              y={(index % 2 === 0 ? 640 : 550) - lit * 10}
              scale={0.58}
              opacity={0.12 + lit * 0.38}
              tint={colors.ink}
            />
          </React.Fragment>
        );
      })}
      <Capsule x={lerp(330, 1530, p)} y={runnerY} scale={1.04} angle={lerp(-12, 10, p)} tint={colors.ink} />
      <Signal x={1550} y={560} size={76} progress={p} />
      <Wordmark x={1280} y={246} size={46}>ONE EXAMPLE</Wordmark>
    </>
  );
}

function SceneThree({ p, frame }) {
  const reveal = ease(p);
  return (
    <>
      <Backdrop frame={frame} glow={colors.aqua} offset={38} />
      <Platform x={395} y={408} width={1130} height={420} accent={colors.aqua} />
      <div aria-hidden="true" style={{ position: "absolute", inset: 0, background: "rgba(2, 8, 13, 0.5)" }} />
      <div aria-hidden="true" style={{ position: "absolute", left: 330, top: 230, width: 1260, height: 525, borderRadius: 34, background: "radial-gradient(ellipse, rgba(22,59,66,0.52), rgba(6,16,23,0.18))", opacity: reveal, transform: "scale(" + (0.96 + reveal * 0.04) + ")", transformOrigin: "center" }} />
      <div aria-hidden="true" style={{ position: "absolute", left: 330, top: 230, width: 1260, height: 525, border: "4px solid " + colors.aqua, borderRadius: 34, boxShadow: "0 0 0 2px rgba(3,12,17,0.55)", opacity: 0.35 + reveal * 0.65, transform: "scale(" + (0.96 + reveal * 0.04) + ")", transformOrigin: "center" }} />
      <Track d="M430 625 C620 560 750 480 900 500 S1190 670 1490 570" progress={p} color={colors.gold} width={9} />
      <Capsule x={lerp(445, 1470, p)} y={605 - Math.sin(p * Math.PI) * 150} scale={1.12} tint={colors.ink} />
      <Signal x={1430} y={548} size={74} progress={p} />
      <Wordmark x={380} y={250} size={48}>CHOOSE THE VIEW</Wordmark>
    </>
  );
}

function SceneFour({ p, frame }) {
  const x = lerp(420, 1360, p);
  const y = 650 - Math.sin(p * Math.PI) * 235;
  return (
    <>
      <Backdrop frame={frame} glow={colors.gold} offset={63} />
      <Platform x={170} y={660} width={540} height={190} accent={colors.aqua} />
      <Platform x={1210} y={550} width={530} height={190} accent={colors.gold} />
      <path d="M550 655 C700 610 725 480 850 445 C1000 400 1110 555 1320 600" fill="none" stroke="#15343d" strokeWidth="22" strokeLinecap="round" opacity="0.75" />
      <Track d="M550 655 C700 610 725 480 850 445 C1000 400 1110 555 1320 600" progress={p} color={colors.gold} width={5} />
      <Capsule x={x} y={y} scale={1.08} angle={lerp(-18, 14, p)} tint={colors.ink} />
      <Signal x={1380} y={520} size={110} progress={p} />
      <div aria-hidden="true" style={{ position: "absolute", left: 1352, top: 575, width: 56, height: 95, borderRadius: "50%", border: "2px solid " + colors.gold, opacity: 0.22 + 0.35 * ease(p), transform: "scaleY(0.3)" }} />
      <Wordmark x={145} y={246} size={48}>SIGNAL CATCH</Wordmark>
    </>
  );
}

function SceneFive({ p, frame }) {
  const sample = clamp((p - 0.18) / 0.25);
  return (
    <>
      <Backdrop frame={frame} glow={colors.aqua} offset={91} />
      <Platform x={210} y={585} width={1420} height={270} accent={colors.aqua} />
      <Track d="M350 645 C520 600 625 515 780 540 S1015 690 1175 645 S1390 545 1570 585" progress={p} color={colors.gold} width={9} opacity={0.82} />
      {[0, 1, 2].map((index) => {
        const x = 515 + index * 440;
        const active = clamp((p - 0.12 - index * 0.22) / 0.25);
        return (
          <React.Fragment key={index}>
            <div
              aria-hidden="true"
              style={{
                position: "absolute",
                left: x - 47,
                top: 670 + active * 31,
                width: 94,
                height: 66,
                borderRadius: 20,
                border: "3px solid " + (active > 0.2 ? colors.gold : "#52727b"),
                background: "linear-gradient(145deg, #27414a, #0b1b23)",
                boxShadow: "0 " + (15 - active * 7) + "px 0 #061017, inset 0 2px 0 rgba(240,251,255,0.25)",
                transform: "rotate(-9deg) scale(" + (1 - active * 0.05) + ")",
              }}
            />
            <Marker x={x + 98} y={560 - index * 40} size={27 + active * 12} color={colors.aqua} opacity={0.3 + active * 0.7} />
          </React.Fragment>
        );
      })}
      <Capsule x={lerp(440, 1300, p)} y={560 - Math.sin(p * Math.PI) * 145} scale={1.02} tint={colors.ink} />
      <Cursor x={460} y={610 - sample * 15} press={sample} />
      <Wordmark x={1480} y={255} size={54}>TEACH</Wordmark>
    </>
  );
}

function SceneSix({ p, frame }) {
  const fold = ease(p);
  return (
    <>
      <Backdrop frame={frame} glow={colors.mint} offset={120} />
      <Platform x={160} y={630} width={520} height={205} accent={colors.gold} />
      <Track d="M390 612 C570 540 670 530 795 545" progress={p} color={colors.gold} width={6} />
      <Capsule x={460} y={565} scale={0.72} tint={colors.ink} />
      <svg
        aria-hidden="true"
        viewBox="0 0 620 520"
        style={{ position: "absolute", left: 760, top: 250, width: 620, height: 520, overflow: "visible" }}
      >
        <path d="M80 260 L310 80 L540 260 L310 440 Z" fill="#102832" stroke={colors.aqua} strokeWidth="3" opacity="0.76" />
        <path d="M130 260 L310 120 L490 260 L310 400 Z" transform={"translate(0 " + lerp(34, 0, fold) + ")"} fill="#153943" stroke={colors.mint} strokeWidth="2.5" opacity={0.52 + fold * 0.32} />
        <path d="M185 260 L310 165 L435 260 L310 355 Z" transform={"translate(0 " + lerp(56, 0, fold) + ")"} fill="#1b4a51" stroke={colors.ink} strokeWidth="2" opacity={0.42 + fold * 0.4} />
        <path d="M80 260 L310 260 L540 260 M310 80 L310 440" fill="none" stroke={colors.gold} strokeWidth="3" opacity={0.35 + fold * 0.55} />
        <circle cx="310" cy="260" r={lerp(10, 24, fold)} fill={colors.mint} />
      </svg>
      <Track d="M1270 510 C1395 460 1495 470 1630 545" progress={p} color={colors.mint} width={4} />
      <Marker x={1610} y={535} size={32} color={colors.mint} opacity={0.25 + fold * 0.75} />
      <Wordmark x={145} y={246} size={48}>LOCAL MODEL</Wordmark>
    </>
  );
}

function SceneSeven({ p, frame }) {
  const diverge = ease(clamp((p - 0.3) / 0.7));
  const playerX = lerp(400, 1450, p);
  const playerY = 625 - Math.sin(p * Math.PI) * 170;
  return (
    <>
      <Backdrop frame={frame} glow={colors.aqua} offset={150} />
      <Platform x={200} y={615} width={1450} height={255} accent={colors.aqua} />
      <Track d="M330 635 C560 610 650 475 870 492 C1060 506 1160 650 1510 585" progress={p} color={colors.gold} width={4} opacity={0.66} />
      <Track d="M330 680 C560 650 675 520 875 535 C1090 550 1190 700 1510 625" progress={p} color={colors.aqua} width={6} />
      <Capsule x={lerp(410, 1460, p)} y={playerY + 58 * diverge} scale={0.78} opacity={0.35} tint={colors.gold} />
      <Capsule x={playerX} y={playerY - 24 * diverge} scale={0.94} tint={colors.ink} />
      <Signal x={1520} y={595} size={90} progress={p} />
      <Marker x={1000} y={470 + diverge * 75} size={26} color={colors.gold} opacity={0.78} />
      <Wordmark x={1490} y={246} size={54}>IMITATE</Wordmark>
    </>
  );
}

function SceneEight({ p, frame }) {
  const hold = ease(clamp((p - 0.35) / 0.45));
  return (
    <>
      <Backdrop frame={frame} glow={colors.gold} offset={177} />
      <Platform x={170} y={610} width={800} height={235} accent={colors.aqua} />
      <Track d="M345 640 C540 560 670 540 880 605" progress={p} color={colors.aqua} width={6} />
      <Capsule x={480} y={565} scale={0.78} tint={colors.ink} />
      <Signal x={845} y={604} size={75} progress={p} />
      <Track d="M850 602 C1000 548 1060 460 1208 438" progress={p} color={colors.gold} width={4} opacity={0.82} />
      <div
        aria-hidden="true"
        style={{
          position: "absolute",
          left: 1160,
          top: 300,
          width: 360,
          height: 260,
          borderRadius: 48,
          border: "3px solid " + colors.gold,
          background: "linear-gradient(150deg, rgba(43,61,60,0.92), rgba(10,23,29,0.96))",
          boxShadow: "0 25px 60px rgba(0,0,0,0.24)",
          opacity: 0.3 + hold * 0.7,
          transform: "translateY(" + (1 - hold) * 26 + "px)",
        }}
      >
        <div aria-hidden="true" style={{ position: "absolute", left: 42, top: 48, width: 108, height: 34, borderRadius: 18, background: colors.gold, opacity: 0.86 }} />
        <div aria-hidden="true" style={{ position: "absolute", left: 42, top: 110, width: 250, height: 12, borderRadius: 8, background: colors.ink, opacity: 0.68 }} />
        <div aria-hidden="true" style={{ position: "absolute", left: 42, top: 146, width: 188, height: 10, borderRadius: 8, background: colors.muted, opacity: 0.48 }} />
        <div aria-hidden="true" style={{ position: "absolute", right: 38, bottom: 32, width: 58, height: 58, borderRadius: "50%", border: "3px solid " + colors.aqua, opacity: 0.92 }} />
      </div>
      <Cursor x={1370} y={470} press={clamp((p - 0.76) / 0.16)} />
      <Wordmark x={145} y={246} size={50}>OPTIONAL AI</Wordmark>
    </>
  );
}

function SceneNine({ p, frame }) {
  const choice = ease(clamp((p - 0.45) / 0.45));
  return (
    <>
      <Backdrop frame={frame} glow={colors.mint} offset={205} />
      <Platform x={220} y={620} width={1390} height={255} accent={colors.mint} />
      <Track d="M365 650 C560 590 680 530 845 565 C1010 600 1160 625 1510 548" progress={p} color={colors.mint} width={11} opacity={0.9} />
      <Track d="M365 650 C565 700 700 730 845 665 C1025 585 1170 705 1510 690" progress={p} color={colors.muted} width={7} opacity={0.62} />
      <Capsule x={lerp(430, 1410, p)} y={580 - Math.sin(p * Math.PI) * 145} scale={1.15} tint={colors.ink} />
      <Marker x={1010} y={590} size={44} color={colors.mint} opacity={0.3 + choice * 0.7} />
      <div aria-hidden="true" style={{ position: "absolute", left: 1422, top: 500, width: 68, height: 68, borderRadius: 18, border: "4px solid " + colors.mint, transform: "rotate(45deg)", opacity: 0.3 + choice * 0.7 }} />
      <div aria-hidden="true" style={{ position: "absolute", left: 1428, top: 660, width: 56, height: 56, borderRadius: "50%", border: "2px dashed " + colors.muted, opacity: 0.42 }} />
      <Cursor x={1080} y={510} press={clamp((p - 0.82) / 0.13)} />
      <Wordmark x={145} y={246} size={48}>REVIEW FIRST</Wordmark>
    </>
  );
}

function SceneTen({ p, frame }) {
  const open = ease(p);
  return (
    <>
      <Backdrop frame={frame} glow={colors.aqua} offset={230} />
      <svg
        aria-hidden="true"
        viewBox="0 0 1040 620"
        style={{ position: "absolute", left: 445, top: 220, width: 1040, height: 620 }}
      >
        <path d="M80 190 L520 310 L960 190 L960 445 L520 565 L80 445 Z" fill="#0c1c24" stroke="#51717a" strokeWidth="3" />
        <path d="M80 190 L520 310 L520 565 L80 445 Z" fill="#15313a" stroke={colors.aqua} strokeWidth="3" />
        <path d="M520 310 L960 190 L960 445 L520 565 Z" fill="#0b2028" stroke="#6a8990" strokeWidth="3" />
        <path d="M80 190 L520 310 L960 190 L520 70 Z" transform={"translate(0 " + -open * 62 + ")"} fill="#1b3b42" stroke={colors.gold} strokeWidth="3" opacity={0.58 + open * 0.4} />
        <path d="M168 255 L520 352 L870 255" fill="none" stroke={colors.ink} strokeWidth="4" opacity="0.55" />
        <path d="M170 325 L460 405 M170 370 L460 450 M575 380 L875 300 M575 425 L875 345" fill="none" stroke={colors.muted} strokeWidth="3" opacity="0.42" />
        <path d="M260 138 L520 210 L780 138" fill="none" stroke={colors.mint} strokeWidth="4" opacity="0.75" />
        <path d="M110 435 C260 390 390 420 520 460 S770 495 930 420" fill="none" stroke={colors.aqua} strokeWidth="9" strokeLinecap="round" strokeDasharray="1" strokeDashoffset={1 - open} pathLength="1" />
        <circle cx={lerp(112, 928, open)} cy={455 - Math.sin(open * Math.PI) * 46} r={lerp(12, 23, open)} fill={colors.aqua} />
        <circle cx="520" cy="312" r={lerp(12, 27, open)} fill={colors.gold} />
      </svg>
      <Track d="M285 585 C420 510 510 515 635 560" progress={p} color={colors.aqua} width={5} />
      <Track d="M1290 560 C1450 510 1530 535 1650 600" progress={p} color={colors.mint} width={4} />
      <Signal x={1600} y={600} size={76} progress={p} />
      <Wordmark x={145} y={178} size={48}>LEARNING ZIP</Wordmark>
    </>
  );
}

function SceneEleven({ p, frame }) {
  const bridge = ease(p);
  return (
    <>
      <Backdrop frame={frame} glow={colors.aqua} offset={255} />
      <div
        aria-hidden="true"
        style={{
          position: "absolute",
          left: 195,
          top: 365,
          width: 560,
          height: 320,
          borderRadius: "34px 34px 24px 24px",
          background: "linear-gradient(150deg, #e1edef, #9bb4bd)",
          boxShadow: "0 32px 45px rgba(0,0,0,0.24)",
          transform: "rotate(-5deg)",
        }}
      >
        <div
          aria-hidden="true"
          style={{
            position: "absolute",
            left: 278,
            top: 28,
            width: 238,
            height: 262,
            borderRadius: "5px 24px 18px 5px",
            background: "linear-gradient(135deg, #f1fbff, #a9c1c9)",
            boxShadow: "inset 3px 0 0 rgba(34,61,70,0.26), 0 14px 22px rgba(0,0,0,0.13)",
            transform: "perspective(720px) rotateY(" + lerp(-34, 0, bridge) + "deg)",
            transformOrigin: "left center",
            opacity: 0.38 + bridge * 0.62,
          }}
        />
        <div aria-hidden="true" style={{ position: "absolute", left: 48, top: 62, width: 445, height: 3, background: "#35535d", opacity: 0.55 }} />
        <div aria-hidden="true" style={{ position: "absolute", left: 48, top: 104, width: 390, height: 3, background: "#35535d", opacity: 0.4 }} />
        <div aria-hidden="true" style={{ position: "absolute", left: 48, top: 146, width: 420, height: 3, background: "#35535d", opacity: 0.42 }} />
        <div aria-hidden="true" style={{ position: "absolute", left: 48, top: 188, width: 330, height: 3, background: "#35535d", opacity: 0.35 }} />
        <div aria-hidden="true" style={{ position: "absolute", left: 48, top: 230, width: 385, height: 3, background: "#35535d", opacity: 0.4 }} />
      </div>
      <div aria-hidden="true" style={{ position: "absolute", left: 290, top: 690, width: 380, height: 28, borderRadius: "50%", background: "#02080d", opacity: 0.5, transform: "rotate(-5deg)" }} />
      <div
        aria-hidden="true"
        style={{
          position: "absolute",
          left: 1100,
          top: 285,
          width: 570,
          height: 390,
          borderRadius: 28,
          border: "8px solid #385761",
          background: "linear-gradient(145deg, #07131a, #132c34)",
          boxShadow: "0 38px 55px rgba(0,0,0,0.35)",
          transform: "perspective(900px) rotateY(-7deg)",
        }}
      >
        <div aria-hidden="true" style={{ position: "absolute", left: 35, top: 32, right: 35, bottom: 34, borderRadius: 10, overflow: "hidden", background: "radial-gradient(ellipse at 58% 44%, #24545a, #0b1b23 72%)" }}>
          <div aria-hidden="true" style={{ position: "absolute", left: 36, right: 36, bottom: 58, height: 44, background: "#17363c", transform: "skewX(-22deg)", borderTop: "3px solid " + colors.aqua }} />
          <svg aria-hidden="true" viewBox="0 0 500 310" style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}>
            <path d="M55 220 C120 190 160 150 220 165 S315 225 430 140" fill="none" stroke={colors.aqua} strokeWidth="8" strokeLinecap="round" strokeDasharray="1" strokeDashoffset={1 - bridge} pathLength="1" />
            <path d="M58 245 C140 220 170 182 235 194 S330 245 438 170" fill="none" stroke={colors.gold} strokeWidth="2.5" opacity="0.58" />
            <path d="M22 250 C115 230 168 252 245 226 S365 210 478 232" fill="none" stroke="#b8d5dc" strokeWidth="2" opacity="0.22" />
          </svg>
          <Capsule x={lerp(90, 355, bridge)} y={184 - Math.sin(bridge * Math.PI) * 58} scale={0.42} angle={lerp(-14, 10, bridge)} tint={colors.ink} />
          <Signal x={425} y={139} size={60} progress={bridge} />
          <div aria-hidden="true" style={{ position: "absolute", left: 88, top: 58, width: 92, height: 5, background: colors.aqua, opacity: 0.45 }} />
        </div>
      </div>
      <Track d="M680 520 C805 455 970 460 1100 500" progress={p} color={colors.aqua} width={22} opacity={0.12 + bridge * 0.09} />
      <Track d="M680 520 C805 455 970 460 1100 500" progress={p} color={colors.aqua} width={8} opacity={0.62 + bridge * 0.34} />
      <Signal x={lerp(700, 1080, bridge)} y={500 - Math.sin(bridge * Math.PI) * 52} size={72} progress={bridge} />
      <div aria-hidden="true" style={{ position: "absolute", left: 752, top: 470, width: 310, height: 72, border: "2px solid " + colors.gold, borderRadius: "50%", transform: "rotate(-8deg) scaleX(" + (0.4 + bridge * 0.6) + ")", opacity: 0.18 + bridge * 0.6 }} />
      <Wordmark x={245} y={305} size={46}>WEBSITE</Wordmark>
      <Wordmark x={1125} y={222} size={46}>WINDOWS APP</Wordmark>
    </>
  );
}

function SceneTwelve({ p, frame }) {
  const settle = ease(p);
  const x = lerp(450, 720, settle);
  return (
    <>
      <Backdrop frame={frame} glow={colors.mint} offset={285} />
      <Platform x={180} y={635} width={620} height={220} accent={colors.gold} />
      <Platform x={1160} y={535} width={560} height={205} accent={colors.aqua} />
      <Track d="M455 630 C650 555 775 475 960 475 C1145 475 1225 565 1450 560" progress={p} color={colors.aqua} width={5} />
      <Track d="M455 645 C685 595 865 560 1040 555 C1190 552 1290 595 1450 560" progress={p} color={colors.gold} width={2.5} opacity={0.62} />
      <Capsule x={x} y={575 - Math.sin(p * Math.PI) * 80} scale={1} tint={colors.ink} />
      <Signal x={1470} y={540} size={96} progress={p} />
      <Brand x={112} y={84} size={70} />
      <div aria-hidden="true" style={{ position: "absolute", left: 140, top: 334, width: 180, height: 3, background: colors.mint, opacity: 0.7 * settle }} />
      <div aria-hidden="true" style={{ position: "absolute", left: 140 + 180 * settle, top: 330, width: 11, height: 11, borderRadius: "50%", background: colors.mint, opacity: 0.9 * settle }} />
      <Wordmark x={145} y={246} size={50}>OPEN THE GUIDE</Wordmark>
    </>
  );
}

const renderers = {
  "one-move": SceneOne,
  "clear-example": SceneTwo,
  "personal-choice": SceneThree,
  "signal-catch": SceneFour,
  "teach-rhythm": SceneFive,
  "local-model": SceneSix,
  "imitation-preview": SceneSeven,
  "optional-assistance": SceneEight,
  "review-boundary": SceneNine,
  "learning-bundle": SceneTen,
  "website-and-app": SceneEleven,
  "next-step": SceneTwelve,
};

export default function Shot({ scene, index, frame, globalFrame, durationInFrames, totalFrames, fps, scenes }) {
  const count = Array.isArray(scenes) ? scenes.length : 12;
  const safeIndex = Number.isFinite(index) ? Math.max(0, Math.min(count - 1, index)) : 0;
  const sceneId = scene && typeof scene.id === "string" ? scene.id : "";
  const draw = renderers[sceneId] || [SceneOne, SceneTwo, SceneThree, SceneFour, SceneFive, SceneSix, SceneSeven, SceneEight, SceneNine, SceneTen, SceneEleven, SceneTwelve][safeIndex] || SceneOne;
  const finalFrame = Math.max(1, Number.isFinite(durationInFrames) ? durationInFrames - 1 : 1);
  const p = ease(clamp(frame / finalFrame));
  const ambientFrame = Number.isFinite(globalFrame) ? globalFrame : frame;
  const motionScale = Number.isFinite(fps) && fps > 0 ? Math.min(1, fps / 60) : 1;
  const timelineSize = Number.isFinite(totalFrames) ? totalFrames : 0;

  return (
    <div
      aria-hidden="true"
      data-shot={sceneId || "untitled"}
      data-scene-count={count}
      data-timeline-size={timelineSize}
      style={{
        position: "absolute",
        inset: 0,
        width: 1920,
        height: 1080,
        overflow: "hidden",
        background: colors.bg,
        pointerEvents: "none",
      }}
    >
      {draw({ p, frame: ambientFrame, motionScale })}
    </div>
  );
}

// Original visual design and code: OpenAI-Codex. Website content: CC BY-NC-SA 4.0.
