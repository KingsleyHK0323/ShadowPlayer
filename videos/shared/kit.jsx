import React from "react";
import { Img, staticFile } from "remotion";
import { gsap } from "gsap";

export const colors = {
  bg: "#061017",
  ink: "#f1fbff",
  muted: "#aec6d1",
  aqua: "#8df3f4",
  mint: "#94f8bf",
  gold: "#ffce8d",
  panel: "#10222c",
};

export const clamp = (t) => {
  const value = Number.isFinite(t) ? t : 0;
  return Math.min(1, Math.max(0, value));
};

const easeCurve = gsap.parseEase("power3.inOut");
export const ease = (t) => easeCurve(clamp(t));

export function Cursor({ x, y, press = 0 }) {
  const pressed = clamp(press);
  const ringSize = 7 + 15 * pressed;

  return (
    <svg
      aria-hidden="true"
      width="42"
      height="52"
      viewBox="0 0 42 52"
      style={{
        position: "absolute",
        left: x,
        top: y,
        overflow: "visible",
        pointerEvents: "none",
        transform: `scale(${1 - pressed * 0.08})`,
        transformOrigin: "8px 8px",
        zIndex: 90,
      }}
    >
      {pressed > 0 ? (
        <circle
          cx="10"
          cy="10"
          r={ringSize}
          fill="none"
          stroke={colors.aqua}
          strokeWidth="2.5"
          opacity={0.72 * pressed}
        />
      ) : null}
      <path
        d="M4 3 L4 34 L12 26 L19 43 L26 40 L19 23 L31 22 Z"
        fill={colors.ink}
        stroke={colors.bg}
        strokeWidth="3"
        strokeLinejoin="round"
      />
      <path
        d="M8 11 L8 25 L12 21 L18 34"
        fill="none"
        stroke={colors.aqua}
        strokeWidth="2"
        strokeLinecap="round"
        opacity="0.9"
      />
    </svg>
  );
}

export function Brand({ x, y, size = 80 }) {
  return (
    <div
      aria-hidden="true"
      style={{
        position: "absolute",
        left: x,
        top: y,
        width: size,
        height: size,
        pointerEvents: "none",
        zIndex: 12,
      }}
    >
      <Img
        src={staticFile("shadowplayer-app-icon.png")}
        alt=""
        style={{ width: "100%", height: "100%", objectFit: "contain" }}
      />
    </div>
  );
}

// OpenAI-Codex
