import React from "react";
import { Img, staticFile } from "remotion";
import { gsap } from "gsap";
import { Brand, Cursor, clamp, colors, ease } from "../shared/kit.jsx";

const WIDTH = 1920;
const HEIGHT = 1080;
const SOURCE_WIDTH = 1440;
const SOURCE_HEIGHT = 810;
const SCREEN_BORDER = 1;
const SHORT_TOP_CAPTURE_HEIGHT = 632;
const SCREEN = { left: 240, top: 142, width: 1440, height: 758 };
const softEase = gsap.parseEase("power2.inOut");
const mix = (from, to, progress) => gsap.utils.interpolate(from, to, progress);
const within = (value, limit) => Math.max(-limit, Math.min(limit, value));

function chapterFor(scenes, activeIndex) {
  let title = "Find your way";
  let number = 0;
  for (let current = 0; current <= activeIndex && current < scenes.length; current += 1) {
    if (scenes[current]?.chapter) {
      number += 1;
      title = scenes[current].chapter;
    }
  }
  const total = scenes.reduce((count, item) => count + (item?.chapter ? 1 : 0), 0);
  return { title, number: Math.max(1, number), total: Math.max(1, total) };
}

function chapterMarkers(scenes, width) {
  const totalBeats = scenes.reduce((sum, item) => sum + Math.max(0, Number(item?.beats) || 0), 0);
  if (!totalBeats) return [];

  let passedBeats = 0;
  const markers = [];
  for (const item of scenes) {
    if (item?.chapter) markers.push((passedBeats / totalBeats) * width);
    passedBeats += Math.max(0, Number(item?.beats) || 0);
  }
  return markers;
}

export default function Shot({ scene, index, frame, globalFrame, durationInFrames, totalFrames, fps, scenes }) {
  const sceneList = Array.isArray(scenes) ? scenes : [];
  const activeIndex = Math.max(0, Math.min(sceneList.length - 1, Number(index) || 0));
  const activeScene = scene || sceneList[activeIndex] || {};
  const camera = activeScene.camera || {};
  const cursor = activeScene.cursor || {};
  const localFrame = Number.isFinite(frame) ? frame : 0;
  const frameCount = Math.max(1, Number(durationInFrames) || 1);
  const localProgress = clamp(localFrame / Math.max(1, frameCount - 1));
  const progress = clamp(ease(softEase(localProgress)));
  const target = activeScene.target && typeof activeScene.target === "object" ? activeScene.target : {};
  const targetXValue = Number(target.x);
  const targetYValue = Number(target.y);
  const targetX = Number.isFinite(targetXValue) ? clamp(targetXValue) : 0.5;
  const targetY = Number.isFinite(targetYValue) ? clamp(targetYValue) : 0.5;
  const topAlignedShortCapture = activeScene.id === "home-overview" || activeScene.id === "site-navigation";
  const zoomRange = Array.isArray(camera.zoom) ? camera.zoom : [1.06, 1.14];
  const zoom = topAlignedShortCapture ? 1 : Math.max(1, Math.min(3.1, mix(zoomRange[0], zoomRange[1], progress)));
  const keepCaptureTop = topAlignedShortCapture || activeScene.id === "app-home";
  const screenHeight = topAlignedShortCapture
    ? mix(SHORT_TOP_CAPTURE_HEIGHT - 12, SHORT_TOP_CAPTURE_HEIGHT, progress)
    : SCREEN.height;
  const cameraWidth = keepCaptureTop ? SCREEN.width - 2 * SCREEN_BORDER : SCREEN.width;
  const cameraHeight = keepCaptureTop ? screenHeight - 2 * SCREEN_BORDER : screenHeight;
  const fittedImageHeight = cameraWidth * SOURCE_HEIGHT / SOURCE_WIDTH;
  const visibleTargetY = keepCaptureTop
    ? clamp((targetY * fittedImageHeight) / cameraHeight)
    : clamp((targetY * SOURCE_HEIGHT - (SOURCE_HEIGHT - screenHeight) / 2) / screenHeight);
  const focusX = mix(0.5, targetX, progress);
  const focusY = mix(0.5, visibleTargetY, progress);
  const entryName = camera.entry || "left";
  const entryDirection = entryName === "right" ? 1 : entryName === "up" ? 0 : -1;
  const entryX = entryName === "up" ? 0 : entryDirection * 26 * (1 - progress);
  const entryY = entryName === "up" ? 18 * (1 - progress) : 0;
  const maxX = cameraWidth * (zoom - 1) * 0.5;
  const maxY = cameraHeight * (zoom - 1) * 0.5;
  const translateX = within((0.5 - focusX) * cameraWidth * zoom + entryX, maxX);
  const topAlignedY = Math.max(0, cameraHeight * (zoom - 1) * 0.5);
  const translateY = keepCaptureTop
    ? topAlignedY
    : within((0.5 - focusY) * cameraHeight * zoom + entryY, maxY);
  const imageOpacity = 0.78 + 0.22 * clamp(localProgress / 0.16);
  const cursorFrom = Array.isArray(cursor.from) ? cursor.from : [0.78, 0.72];
  const targetScreenX = 0.5 * cameraWidth + (targetX - 0.5) * cameraWidth * zoom + translateX;
  const targetScreenY = 0.5 * cameraHeight + (visibleTargetY - 0.5) * cameraHeight * zoom + translateY;
  const cursorX = SCREEN.left + (keepCaptureTop ? SCREEN_BORDER : 0) +
    mix(cursorFrom[0], targetScreenX / cameraWidth, progress) * cameraWidth;
  const cursorY = SCREEN.top + (keepCaptureTop ? SCREEN_BORDER : 0) +
    mix(cursorFrom[1], targetScreenY / cameraHeight, progress) * cameraHeight;
  const safeFps = Math.max(1, Number(fps) || 60);
  const clickCenter = Math.round(frameCount * 0.72);
  const clickHalfWidth = Math.max(1, Math.round(safeFps * 0.08));
  const press = clamp(1 - Math.abs(localFrame - clickCenter) / clickHalfWidth);
  const chapter = chapterFor(sceneList, activeIndex);
  const overallProgress = clamp((Number(globalFrame) || 0) / Math.max(1, (Number(totalFrames) || 1) - 1));
  const markers = chapterMarkers(sceneList, SCREEN.width);
  const captureId = typeof activeScene.capture === "string" ? activeScene.capture : "home-hero";
  const title = activeScene.title || "A guided path through ShadowPlayer";

  return (
    <div
      role="img"
      aria-label={title}
      style={{
        position: "absolute",
        inset: 0,
        width: WIDTH,
        height: HEIGHT,
        overflow: "hidden",
        background: `radial-gradient(ellipse at 50% 38%, #17313a 0%, ${colors.bg} 67%)`,
        color: colors.ink,
        fontFamily: "Inter, Arial, sans-serif",
      }}
    >
      <div
        aria-hidden="true"
        style={{
          position: "absolute",
          inset: 0,
          opacity: 0.44,
          background: "linear-gradient(118deg, transparent 0 54%, rgba(141,243,244,0.055) 54.1% 54.2%, transparent 54.3% 100%)",
        }}
      />

      <Brand x={66} y={20} size={56} />
      <div style={{ position: "absolute", left: 138, top: 12, width: 1450, color: colors.ink, fontSize: 46, fontWeight: 700, lineHeight: 1.08, whiteSpace: "nowrap", zIndex: 20 }}>
        {title}
      </div>
      <div style={{ position: "absolute", left: 138, top: 74, width: 1450, color: colors.aqua, fontSize: 44, fontWeight: 700, letterSpacing: 0.5, lineHeight: 1.08, fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap", zIndex: 20 }}>
        CHAPTER {String(chapter.number).padStart(2, "0")} / {String(chapter.total).padStart(2, "0")} · {chapter.title}
      </div>

      <div
        aria-hidden="true"
        style={{
          position: "absolute",
          left: SCREEN.left,
          top: 132,
          width: SCREEN.width,
          height: 3,
          overflow: "hidden",
          borderRadius: 3,
          background: "rgba(174,198,209,0.18)",
          zIndex: 8,
        }}
      >
        <div style={{ width: `${overallProgress * 100}%`, height: "100%", background: colors.aqua }} />
        {markers.map((left, markerIndex) => (
          <span key={`chapter-${markerIndex}`} style={{ position: "absolute", left, top: -2, width: 2, height: 7, background: colors.gold }} />
        ))}
      </div>

      <div
        style={{
          position: "absolute",
          left: SCREEN.left,
          top: SCREEN.top,
          width: SCREEN.width,
          height: screenHeight,
          boxSizing: "border-box",
          overflow: "hidden",
          border: "1px solid rgba(141,243,244,0.44)",
          borderRadius: 18,
          background: "#071117",
          boxShadow: "0 30px 96px rgba(0,0,0,0.42), 0 0 0 1px rgba(255,255,255,0.045)",
          zIndex: 4,
        }}
      >
        <Img
          src={staticFile(`site/${captureId}.png`)}
          alt=""
          style={{
            position: "absolute",
            inset: 0,
            width: "100%",
            height: "100%",
            objectFit: "cover",
            objectPosition: keepCaptureTop ? "center top" : "center center",
            opacity: imageOpacity,
            transform: `translate3d(${translateX}px, ${translateY}px, 0) scale(${zoom})`,
            transformOrigin: "center center",
          }}
        />
        <div
          aria-hidden="true"
          style={{
            position: "absolute",
            inset: 0,
            background: "linear-gradient(180deg, rgba(6,16,23,0.02) 58%, rgba(6,16,23,0.12) 100%)",
            boxShadow: "inset 0 0 0 1px rgba(255,255,255,0.07)",
            pointerEvents: "none",
          }}
        />
      </div>

      <Cursor x={cursorX} y={cursorY} press={press} />

    </div>
  );
}

// OpenAI-Codex
