import React from "react";
import { Brand, Cursor, clamp, colors, ease } from "../shared/kit.jsx";

const NAV_ITEMS = ["Home", "Game Monitor", "Teach", "Imitate", "AI assist", "Learning data", "Settings"];
const PANEL = { left: 180, top: 236, width: 1560, height: 600 };

const textStyle = {
  color: colors.ink,
  fontFamily: "Inter, Arial, sans-serif",
  fontSize: 44,
  fontWeight: 600,
  lineHeight: 1.16,
  overflowWrap: "normal",
  wordBreak: "normal",
};

function SafeBreakText({ children }) {
  if (typeof children !== "string") return children;
  const parts = children.split(/([\/\\_-])/g);
  return parts.map((part, partIndex) => (
    <React.Fragment key={`${partIndex}-${part}`}>
      {part}
      {/[\/\\_-]/.test(part) ? <wbr /> : null}
    </React.Fragment>
  ));
}

function chapterFor(scenes, index) {
  let active = "Walkthrough";
  for (let i = 0; i <= index && i < scenes.length; i += 1) {
    if (scenes[i]?.chapter) active = scenes[i].chapter;
  }
  return active;
}

function Title({ children, style = {} }) {
  return <div style={{ ...textStyle, fontSize: 52, fontWeight: 800, ...style }}><SafeBreakText>{children}</SafeBreakText></div>;
}

function Tile({ label, detail = "", selected = false, tone = "aqua", style = {} }) {
  const accent = colors[tone] || colors.aqua;
  return (
    <div
      style={{
        ...textStyle,
        minWidth: 0,
        minHeight: 108,
        padding: "14px 16px",
        boxSizing: "border-box",
        borderRadius: 20,
        border: `3px solid ${selected ? accent : "#31505d"}`,
        background: selected ? "#102a33" : "#0b1b23",
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        gap: 6,
        ...style,
      }}
    >
      <div style={{ color: selected ? accent : colors.ink, fontSize: 44, fontWeight: 800 }}><SafeBreakText>{label}</SafeBreakText></div>
      {detail ? <div style={{ color: colors.muted, fontSize: 44, fontWeight: 500 }}><SafeBreakText>{detail}</SafeBreakText></div> : null}
    </div>
  );
}

function Action({ label, primary = false, style = {} }) {
  return (
    <div
      style={{
        ...textStyle,
        minWidth: 160,
        maxWidth: "100%",
        minHeight: 72,
        padding: "10px 18px",
        boxSizing: "border-box",
        display: "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        borderRadius: 16,
        border: `3px solid ${primary ? colors.aqua : "#58727d"}`,
        background: primary ? colors.aqua : "#0a171e",
        color: primary ? colors.bg : colors.ink,
        fontSize: 44,
        fontWeight: 800,
        textAlign: "center",
        lineHeight: 1.08,
        overflowWrap: "normal",
        wordBreak: "normal",
        ...style,
      }}
    >
      <SafeBreakText>{label}</SafeBreakText>
    </div>
  );
}

function ItemList({ items = [], checks = false, stacked = false, style = {} }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12, minWidth: 0, ...style }}>
      {items.map((item, itemIndex) => {
        const row = typeof item === "string" ? { label: item } : item;
        return (
          <div
            key={`${row.label}-${itemIndex}`}
            style={{
              ...textStyle,
              minHeight: 76,
              boxSizing: "border-box",
              display: "grid",
              gridTemplateColumns: checks ? "38px minmax(0, 1fr)" : row.detail && !stacked ? "minmax(0, 1fr) minmax(0, 1.08fr)" : "minmax(0, 1fr)",
              alignItems: "center",
              gap: 14,
              padding: "10px 14px",
              borderRadius: 14,
              border: "2px solid #28434e",
              background: "#0a171e",
            }}
          >
            {checks ? (
              <>
                <span
                  aria-hidden="true"
                  style={{
                    width: 34,
                    height: 34,
                    border: `3px solid ${row.selected ? colors.mint : "#79919a"}`,
                    borderRadius: 6,
                    background: row.selected ? colors.mint : "transparent",
                    boxSizing: "border-box",
                  }}
                />
                <div style={{ minWidth: 0, display: "flex", flexDirection: "column", gap: 5 }}>
                  <div style={{ fontSize: 44, fontWeight: 750 }}><SafeBreakText>{row.label}</SafeBreakText></div>
                  {row.detail ? <div style={{ color: colors.muted, fontSize: 44, fontWeight: 500 }}><SafeBreakText>{row.detail}</SafeBreakText></div> : null}
                </div>
              </>
            ) : (
              <>
                <div style={{ minWidth: 0, fontSize: 44, fontWeight: 750 }}><SafeBreakText>{row.label}</SafeBreakText></div>
                {row.detail ? <div style={{ minWidth: 0, color: colors.muted, fontSize: 44, fontWeight: 500 }}><SafeBreakText>{row.detail}</SafeBreakText></div> : null}
              </>
            )}
          </div>
        );
      })}
    </div>
  );
}

function WindowBar({ title }) {
  return (
    <div
      style={{
        ...textStyle,
        height: 76,
        minHeight: 76,
        padding: "0 28px",
        boxSizing: "border-box",
        display: "flex",
        alignItems: "center",
        justifyContent: "flex-start",
        gap: 12,
        borderBottom: "2px solid #27414b",
        background: "#0c1c24",
      }}
    >
      <div style={{ minWidth: 0, whiteSpace: "normal", overflowWrap: "normal", wordBreak: "normal" }}><SafeBreakText>{title}</SafeBreakText></div>
    </div>
  );
}

function AppShell({ page, children }) {
  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        minWidth: 0,
        boxSizing: "border-box",
        border: "2px solid #31505d",
        borderRadius: 22,
        background: "#0b171d",
        overflow: "visible",
      }}
    >
      <div
        style={{
          ...textStyle,
          height: 70,
          minHeight: 70,
          padding: "0 25px",
          boxSizing: "border-box",
          display: "flex",
          alignItems: "center",
          borderBottom: "2px solid #31505d",
          background: "#0d2029",
        }}
      >
        ShadowPlayer 1.0.0 Public Beta
      </div>
      <div style={{ display: "flex", height: "calc(100% - 70px)", minHeight: 0 }}>
        <div
          style={{
            width: 340,
            flex: "0 0 340px",
            padding: "14px 12px",
            boxSizing: "border-box",
            borderRight: "2px solid #27414b",
            display: "flex",
            flexDirection: "column",
            gap: 6,
          }}
        >
          {NAV_ITEMS.map((item) => (
            <div
              key={item}
              style={{
                ...textStyle,
                minHeight: 56,
                padding: "7px 13px",
                boxSizing: "border-box",
                display: "flex",
                alignItems: "center",
                borderRadius: 10,
                border: item === page ? `2px solid ${colors.aqua}` : "2px solid transparent",
                background: item === page ? "#102a33" : "transparent",
                color: item === page ? colors.aqua : colors.muted,
                fontSize: 44,
                fontWeight: item === page ? 800 : 600,
              }}
            >
              {item}
            </div>
          ))}
        </div>
        <div style={{ minWidth: 0, flex: 1, padding: "10px 16px", boxSizing: "border-box" }}>
          {children}
        </div>
      </div>
    </div>
  );
}

function WindowFrame({ ui, children }) {
  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        minWidth: 0,
        boxSizing: "border-box",
        border: "2px solid #31505d",
        borderRadius: 22,
        background: "#0b171d",
        overflow: "visible",
      }}
    >
      <WindowBar title={ui.window || ui.heading || "ShadowPlayer 1.0.0 Public Beta"} />
      <div style={{ height: "calc(100% - 76px)", minHeight: 0, padding: 16, boxSizing: "border-box" }}>{children}</div>
    </div>
  );
}

function AppContent({ ui, children, page = ui.page || "Home" }) {
  return (
    <AppShell page={page}>
      <div style={{ height: "100%", minHeight: 0, display: "flex", flexDirection: "column" }}>
        <WindowBar title={ui.heading || page} />
        <div style={{ minHeight: 0, height: "calc(100% - 76px)" }}>{children}</div>
      </div>
    </AppShell>
  );
}

function Buttons({ actions = [], actionStyle = {} }) {
  return (
    <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16 }}>
      {actions.map((label, actionIndex) => (
        <Action key={`${label}-${actionIndex}`} label={label} primary={actionIndex === 0} style={actionStyle} />
      ))}
    </div>
  );
}

function MainContent({ scene, frame, durationInFrames, fps }) {
  const ui = scene.ui || {};
  const items = ui.items || [];
  const displayItems = ui.layout === "preferences"
    ? items.map((item) => item.label === "Display language"
      ? { ...item, detail: "Examples: English (US), English (UK), Traditional Chinese, Simplified Chinese" }
      : item)
    : items;
  const actions = ui.actions || [];
  const itemList = <ItemList items={displayItems} checks={ui.layout === "workspace" || ui.layout === "preferences"} stacked={ui.layout === "teach-start" || ui.layout === "monitor-stop"} />;
  const actionRow = <Buttons actions={actions} />;

  if (["release", "release-tag"].includes(ui.layout)) {
    return (
      <WindowFrame ui={ui}>
        <div style={{ height: "100%", display: "grid", gridTemplateColumns: "1.12fr 0.88fr", gap: 26, alignItems: "stretch" }}>
          <div style={{ minWidth: 0, display: "flex", flexDirection: "column", justifyContent: "center", gap: 22 }}>
            <Title style={{ fontSize: 50 }}>{ui.heading}</Title>
            <ItemList items={items} />
          </div>
          <div style={{ minWidth: 0, display: "flex", flexDirection: "column", justifyContent: "center", gap: 18 }}>
            <Tile label="v1.0.0" detail="Published release tag" selected />
            <Tile label="Latest releases" detail="Pointer only · verify the selected tag" tone="gold" />
            {actionRow}
          </div>
        </div>
      </WindowFrame>
    );
  }

  if (ui.layout === "installer-choice") {
    return (
      <WindowFrame ui={ui}>
        <div style={{ height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", gap: 20 }}>
          <Title>{ui.heading}</Title>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24, minHeight: 0 }}>
            {items.map((item) => (
              <Tile key={item.label} label={item.label} detail={item.detail} selected={item.label.includes("exe")} />
            ))}
          </div>
          {actionRow}
        </div>
      </WindowFrame>
    );
  }

  if (ui.layout === "verify") {
    return (
      <WindowFrame ui={ui}>
        <div style={{ height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", gap: 18 }}>
          <Title>{ui.heading}</Title>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 22 }}>
            {items.map((item) => <Tile key={item.label} label={item.label} detail={item.detail} />)}
          </div>
          <Tile label={actions[0]} detail="Unsigned installer · never bypass a warning" tone="gold" />
        </div>
      </WindowFrame>
    );
  }

  if (ui.layout === "install") {
    return (
      <WindowFrame ui={ui}>
        <div style={{ height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", gap: 16 }}>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 20 }}>
            {items.map((item) => <Tile key={item.label} label={item.label} detail={item.detail} />)}
          </div>
          {actionRow}
        </div>
      </WindowFrame>
    );
  }

  if (["notice", "notice-choice"].includes(ui.layout)) {
    return (
      <WindowFrame ui={ui}>
        <div style={{ height: "100%", display: "grid", placeItems: "center" }}>
          <div
            style={{
              width: "82%",
              minHeight: 350,
              padding: "28px 34px",
              boxSizing: "border-box",
              border: "3px solid #597681",
              borderRadius: 24,
              background: "#10222c",
              display: "flex",
              flexDirection: "column",
              justifyContent: "center",
              gap: 20,
            }}
          >
            <Title>{ui.heading}</Title>
            <ItemList items={displayItems} checks />
            <Buttons actions={actions} />
          </div>
        </div>
      </WindowFrame>
    );
  }

  if (ui.layout === "preferences") {
    return (
      <WindowFrame ui={ui}>
        <div style={{ height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", gap: 16 }}>
          <ItemList items={displayItems} checks />
          {actionRow}
        </div>
      </WindowFrame>
    );
  }

  if (ui.layout === "about-source") {
    return (
      <AppContent ui={ui} page="Settings">
        <div style={{ height: "100%", display: "grid", gridTemplateColumns: "1fr 0.9fr", gap: 20, alignItems: "center" }}>
          <ItemList items={items} />
          <div style={{ minWidth: 0, display: "flex", flexDirection: "column", gap: 20 }}>
            <Tile label="If missing or mismatched" detail="Stop and report before relying on this copy" tone="gold" />
            <Buttons actions={actions} actionStyle={{ lineHeight: 1.24, minHeight: 108 }} />
          </div>
        </div>
      </AppContent>
    );
  }

  if (["monitor-entry", "monitor-list", "scope-map", "monitor-stop"].includes(ui.layout)) {
    return (
      <AppContent ui={ui} page={ui.page || "Game Monitor"}>
        <div style={{ height: "100%", display: "grid", gridTemplateColumns: "1fr 0.92fr", gap: 20, alignItems: "stretch" }}>
          <div style={{ minWidth: 0, display: "flex", flexDirection: "column", justifyContent: "center", gap: 16 }}>
            {itemList}
            {ui.layout !== "monitor-stop" ? actionRow : null}
          </div>
          {ui.layout === "scope-map" ? <ScopeDiagram frame={frame} durationInFrames={durationInFrames} /> : (
            <div style={{ minWidth: 0, display: "flex", flexDirection: "column", justifyContent: "center", gap: 18 }}>
              <MonitorDiagram selected={ui.layout === "monitor-list"} stopped={ui.layout === "monitor-stop"} stopLabel={actions[0] || "Stop"} frame={frame} durationInFrames={durationInFrames} />
            </div>
          )}
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "home-practice") {
    return (
      <AppContent ui={ui} page="Home">
        <div style={{ height: "100%", display: "grid", gridTemplateColumns: "1fr 0.9fr", gap: 24, alignItems: "center" }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
            <Tile label="Try Signal Catch" detail="Open the in-app practice canvas" selected />
            {actionRow}
          </div>
          <PracticeField frame={frame} durationInFrames={durationInFrames} fps={fps} compact />
        </div>
      </AppContent>
    );
  }

  if (["teach-start", "practice-canvas"].includes(ui.layout)) {
    return (
      <AppContent ui={ui} page="Teach">
        <div style={{ height: "100%", display: "grid", gridTemplateColumns: "1.18fr 0.82fr", gap: 22, alignItems: "stretch" }}>
          <PracticeField frame={frame} durationInFrames={durationInFrames} fps={fps} showControls={false} />
          <div style={{ minWidth: 0, display: "flex", flexDirection: "column", justifyContent: "center", gap: 17 }}>
            {itemList}
            {actionRow}
          </div>
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "model-threshold") {
    return (
      <AppContent ui={ui} page="Teach">
        <div style={{ height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", gap: 14 }}>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 18 }}>
            {items.map((item) => <Tile key={item.label} label={item.label} detail={item.detail} selected />)}
          </div>
          {actionRow}
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "supplement-review") {
    return (
      <AppContent ui={ui} page="Teach">
        <div style={{ height: "100%", display: "grid", placeItems: "center" }}>
          <StepStrip labels={items.map((item) => item.label)} active={2} frame={frame} durationInFrames={durationInFrames} />
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "imitate-start") {
    return (
      <AppContent ui={ui} page="Imitate">
        <div style={{ height: "100%", display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24, alignItems: "center" }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
            {itemList}
            {actionRow}
          </div>
          <PathDiagram frame={frame} durationInFrames={durationInFrames} variant="single" />
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "imitate-paths") {
    return (
      <AppContent ui={ui} page="Imitate">
        <div style={{ height: "100%", minWidth: 0 }}>
          <PathDiagram frame={frame} durationInFrames={durationInFrames} variant="split" />
        </div>
      </AppContent>
    );
  }

  if (["unknown-stop", "practice-stop", "stop-compare"].includes(ui.layout)) {
    return (
      <AppContent ui={ui} page={ui.page || "Imitate"}>
        <div style={{ height: "100%", display: "grid", gridTemplateColumns: "1fr 1fr", gap: 22, alignItems: "center" }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            {ui.layout === "stop-compare" ? <Tile label="Use the Stop control for the active page" detail="Game Monitor and Imitate stop different work" selected /> : (
              <>
                {items.map((item) => <Tile key={item.label} label={item.label} detail={item.detail} tone={item.label.toLowerCase().includes("unknown") ? "gold" : "aqua"} />)}
                {actionRow}
              </>
            )}
          </div>
          {ui.layout === "stop-compare" ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
              {items.map((item) => <Tile key={item.label} label={item.label} detail={item.detail} selected={item.label === "Imitate"} />)}
            </div>
          ) : <PracticeField frame={frame} durationInFrames={durationInFrames} fps={fps} compact showControls={false} />}
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "workspace") {
    return (
      <AppContent ui={ui} page="Learning data">
        <div style={{ height: "100%", display: "grid", gridTemplateColumns: "0.88fr 1.12fr", gap: 22, alignItems: "stretch" }}>
          <FileTree frame={frame} durationInFrames={durationInFrames} />
          <ItemList items={items} checks />
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "export") {
    return (
      <AppContent ui={ui} page="Learning data">
        <div style={{ height: "100%", display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24, alignItems: "center" }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
            {itemList}
            {actionRow}
          </div>
          <div style={{ minWidth: 0, padding: 20, border: "3px solid #31505d", borderRadius: 20, display: "flex", flexDirection: "column", justifyContent: "center", gap: 16, background: "#0a171e" }}>
            <Tile label="Example filename" detail="signal-catch-copy.zip" selected />
          </div>
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "export-review") {
    return (
      <AppContent ui={ui} page="Learning data">
        <div style={{ height: "100%", display: "grid", placeItems: "center" }}>
          <div style={{ width: "86%", padding: "24px 28px", boxSizing: "border-box", border: "3px solid #597681", borderRadius: 22, background: "#10222c", display: "flex", flexDirection: "column", gap: 16 }}>
            <Title style={{ fontSize: 48 }}>{ui.heading}</Title>
            <ItemList items={items} />
            <Buttons actions={actions} />
          </div>
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "reload-start") {
    return (
      <AppContent ui={ui} page="Learning data">
        <div style={{ height: "100%", display: "grid", gridTemplateColumns: "1fr 0.9fr", gap: 20, alignItems: "center" }}>
          <ItemList items={items} />
          <div style={{ minWidth: 0, display: "flex", flexDirection: "column", gap: 16 }}>
            <Tile label="Local ZIP" detail="Choose the saved file" selected />
            {actionRow}
          </div>
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "replacement-review") {
    return (
      <AppContent ui={ui} page="Learning data">
        <div style={{ height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", gap: 16 }}>
          <ItemList items={items} />
          <Buttons actions={actions} />
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "loaded-summary") {
    return (
      <AppContent ui={ui} page="Learning data">
        <div style={{ height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", gap: 16 }}>
          <ItemList items={items} />
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "ai-optional") {
    return (
      <AppContent ui={ui} page="AI assist">
        <div style={{ height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", gap: 20 }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: 18 }}>
            {items.map((item) => <Tile key={item.label} label={item.label} detail={item.detail} style={{ minHeight: 132 }} />)}
          </div>
          <div style={{ display: "flex", justifyContent: "center" }}>{actionRow}</div>
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "privacy") {
    return (
      <AppContent ui={ui} page="AI assist">
        <div style={{ height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", gap: 12 }}>
          <StepStrip labels={["Review", "Confirm", "Then send"]} active={1} frame={frame} durationInFrames={durationInFrames} />
          <ItemList items={displayItems} />
          <div style={{ display: "flex", justifyContent: "center" }}>{actionRow}</div>
        </div>
      </AppContent>
    );
  }

  if (ui.layout === "finish") {
    const finishDuration = Math.max(1, Number.isFinite(durationInFrames) ? durationInFrames : 1);
    const finishFrame = Number.isFinite(frame) ? frame : 0;
    const finishProgress = clamp(finishFrame / finishDuration);
    const closeProgress = ease(clamp((finishProgress - 0.4) / 0.28));
    const zipProgress = ease(clamp((finishProgress - 0.68) / 0.24));
    const closePress = clamp(1 - Math.abs(finishFrame - finishDuration * 0.38) / Math.max(5, (Number.isFinite(fps) ? fps : 60) * 0.16));
    const zipItem = items.find((item) => item && typeof item === "object" && item.label === "Exported learning ZIP");
    const appItems = items.filter((item) => item !== zipItem);

    return (
      <div style={{ position: "relative", width: "100%", height: "100%", overflow: "visible" }}>
        {finishProgress < 0.68 ? (
          <div style={{ position: "absolute", inset: 0, zIndex: 0, transform: `translateY(${-22 * closeProgress}px)`, opacity: 1 - closeProgress }}>
            <WindowFrame ui={ui}>
              <div style={{ height: "100%", display: "grid", gridTemplateColumns: "1fr 0.85fr", gap: 24, alignItems: "center" }}>
                <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
                  <Title>{ui.heading}</Title>
                  {appItems.map((item) => <Tile key={item.label} label={item.label} detail={item.detail} />)}
                </div>
                <div style={{ display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 22 }}>
                  <Action
                    label="Close app"
                    primary
                    style={{
                      borderColor: closePress > 0.1 ? colors.mint : colors.aqua,
                      background: closePress > 0.1 ? colors.mint : colors.aqua,
                      boxShadow: closePress > 0.1 ? `0 0 0 8px ${colors.gold}` : "none",
                    }}
                  />
                </div>
              </div>
              <Brand x={1450} y={8} size={60} />
            </WindowFrame>
          </div>
        ) : null}
        {zipItem ? (
          <div
            style={{
              position: "absolute",
              zIndex: 1,
              left: 1010 - 500 * zipProgress,
              top: 390 - 140 * zipProgress,
              width: 520,
            }}
          >
            <Tile label={zipItem.label} detail={zipItem.detail} selected tone="mint" style={{ minHeight: 160 }} />
          </div>
        ) : null}
      </div>
    );
  }

  return (
    <AppContent ui={ui}>
      <div style={{ height: "100%", display: "flex", flexDirection: "column", justifyContent: "center", gap: 18 }}>
        <ItemList items={items} />
        {actionRow}
      </div>
    </AppContent>
  );
}

function MonitorDiagram({ selected, frame, durationInFrames, stopped = false, stopLabel = "Stop" }) {
  const p = ease(clamp(frame / Math.max(1, durationInFrames * 0.55)));
  return (
    <div style={{ ...textStyle, height: "100%", padding: 22, boxSizing: "border-box", borderRadius: 18, border: "2px solid #31505d", background: "#08141a", display: "flex", flexDirection: "column", justifyContent: "center", gap: 14 }}>
      <div style={{ fontSize: 44, color: colors.muted }}>{stopped ? "Preview status" : "Illustrated window selector"}</div>
      {stopped ? (
        <>
          <Tile label="One-shot preview" detail="Stopped · selection cleared" />
          <Action label={stopLabel} primary />
        </>
      ) : ["Window example A", "Window example B"].map((label, index) => (
        <Tile key={label} label={label} detail="Fictional example" selected={selected && index === 0 && p > 0.35} />
      ))}
    </div>
  );
}

function ScopeDiagram({ frame, durationInFrames }) {
  const p = ease(clamp(frame / Math.max(1, durationInFrames * 0.62)));
  return (
    <div style={{ height: "100%", minHeight: 0, padding: 20, boxSizing: "border-box", borderRadius: 18, border: "2px solid #31505d", background: "#08141a", display: "flex", flexDirection: "column", justifyContent: "center", gap: 12 }}>
      <svg width="100%" height="230" viewBox="0 0 600 310" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Illustrated selected-window and screen-region boundaries">
        <rect x="30" y="20" width="540" height="270" rx="16" fill="#10222c" stroke="#476571" strokeWidth="4" />
        <rect x="95" y="74" width="310" height="160" rx="12" fill="#17323c" stroke={colors.aqua} strokeWidth="5" />
        <rect x="245" y="105" width={210 * p} height="130" rx="10" fill="none" stroke={colors.gold} strokeWidth="5" strokeDasharray="14 10" />
        <circle cx="405" cy="82" r="11" fill={colors.aqua} />
      </svg>
      <Tile label="One selected window" detail="May include other windows" selected />
    </div>
  );
}

function PracticeField({ frame, durationInFrames, fps, compact = false, showControls = true }) {
  const p = ease(clamp(frame / Math.max(1, durationInFrames * 0.7)));
  const pulse = Math.sin((frame / Math.max(1, fps)) * 2.1) * 2.6;
  const width = compact ? 650 : 740;
  return (
    <div style={{ height: "100%", minHeight: 0, padding: 15, boxSizing: "border-box", borderRadius: 18, border: `3px solid ${colors.aqua}`, background: "#07151c", display: "flex", flexDirection: "column", justifyContent: "center", gap: 12 }}>
      <div style={{ ...textStyle, fontSize: 44, color: colors.muted }}>Signal Catch · in-app canvas</div>
      <svg width="100%" height={compact ? "170" : "210"} viewBox={`0 0 ${width} 345`} preserveAspectRatio="xMidYMid meet" role="img" aria-label="Illustrated Signal Catch practice canvas">
        <rect x="5" y="5" width={width - 10} height="335" rx="16" fill="#0a2029" stroke="#31505d" strokeWidth="4" />
        <path d={`M120 50 Q${width * 0.5} ${80 + pulse} ${width - 140} 225`} fill="none" stroke="#345b66" strokeWidth="5" strokeDasharray="11 14" />
        <circle cx={120 + (width - 260) * p} cy={55 + 170 * p} r="23" fill={colors.gold} stroke="#fff0d4" strokeWidth="4" />
        <rect x={width * 0.5 - 86 + 48 * Math.sin((frame / Math.max(1, fps)) * 1.4)} y="275" width="172" height="23" rx="11" fill={colors.aqua} />
        <path d={`M${width * 0.5 - 86} 316 H${width * 0.5 + 86}`} stroke="#6b8994" strokeWidth="4" />
      </svg>
      {showControls ? (
        <div style={{ display: "flex", justifyContent: "center", gap: 16, flexWrap: "wrap" }}>
          <Action label="← Left" />
          <Action label="Right →" />
        </div>
      ) : null}
    </div>
  );
}

function PathDiagram({ frame, durationInFrames, variant = "split" }) {
  const p = ease(clamp(frame / Math.max(1, durationInFrames * 0.72)));
  const spread = variant === "single" ? 0 : 72 * p;
  const cx = 640;
  return (
    <div style={{ height: "100%", minHeight: 0, padding: 10, boxSizing: "border-box", border: "2px solid #31505d", borderRadius: 18, background: "#08141a", display: "flex", flexDirection: "column", justifyContent: "center", gap: 10 }}>
      <svg width="100%" height="250" viewBox="0 0 1280 350" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Illustrative paths on the in-app practice canvas">
        <rect x="5" y="5" width="1270" height="340" rx="17" fill="#0a2029" stroke="#31505d" strokeWidth="4" />
        <path d={`M150 255 C340 245 360 ${205 - spread} 540 ${205 - spread} S860 ${250 - spread} 1100 105`} fill="none" stroke={colors.aqua} strokeWidth="12" strokeLinecap="round" strokeDasharray={`${Math.max(0.03, p) * 1150} 1200`} />
        {variant !== "single" ? <path d={`M150 255 C340 245 360 ${205 + spread} 540 ${205 + spread} S850 ${155 + spread} 1100 260`} fill="none" stroke={colors.gold} strokeWidth="10" strokeLinecap="round" strokeDasharray={`${Math.max(0.03, p) * 1150} 1200`} /> : null}
        <circle cx="150" cy="255" r="16" fill={colors.ink} />
        <circle cx="1100" cy="105" r="17" fill={colors.aqua} />
        {variant !== "single" ? <circle cx="1100" cy="260" r="15" fill={colors.gold} /> : null}
      </svg>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
        <div style={{ ...textStyle, minHeight: 76, padding: "10px 12px", boxSizing: "border-box", display: "grid", placeItems: "center", textAlign: "center", border: `2px solid ${colors.aqua}`, borderRadius: 12 }}>Player reference</div>
        {variant !== "single" ? <div style={{ ...textStyle, minHeight: 76, padding: "10px 12px", boxSizing: "border-box", display: "grid", placeItems: "center", textAlign: "center", border: `2px solid ${colors.gold}`, borderRadius: 12, color: colors.gold }}>Model prediction</div> : <div style={{ ...textStyle, minHeight: 76, padding: "10px 12px", boxSizing: "border-box", display: "grid", placeItems: "center", textAlign: "center", border: "2px solid #58727d", borderRadius: 12 }}>In-app canvas only</div>}
      </div>
      {variant !== "single" ? <div style={{ ...textStyle, textAlign: "center", color: colors.muted }}>Illustrative paths · Signal Catch only</div> : null}
    </div>
  );
}

function FileTree({ frame, durationInFrames }) {
  const p = ease(clamp(frame / Math.max(1, durationInFrames * 0.68)));
  const nodes = [
    { label: "Learning data", detail: "Workspace", color: colors.aqua, selected: true },
    { label: "samples.json", detail: "Selected examples", color: colors.ink, selected: false },
    { label: "KNN model", detail: "In learning ZIP", color: colors.mint, selected: false },
  ];
  return (
    <div style={{ height: "100%", padding: 14, boxSizing: "border-box", border: "2px solid #31505d", borderRadius: 18, background: "#08141a", display: "flex", flexDirection: "column", justifyContent: "center", gap: 10 }}>
      {nodes.map((node, index) => (
        <div key={node.label} style={{ ...textStyle, minHeight: 80, marginInlineStart: index ? 26 : 0, width: index ? "calc(100% - 26px)" : "100%", padding: "8px 14px", boxSizing: "border-box", display: "flex", flexDirection: "column", justifyContent: "center", alignItems: "flex-start", gap: 3, border: `2px solid ${node.selected ? colors.aqua : "#31505d"}`, borderRadius: 12, background: "#0a171e", transform: `translateX(-${(1 - p) * (index ? 8 : 0)}px)` }}>
          <span style={{ minWidth: 0, color: node.color, fontWeight: 750 }}><SafeBreakText>{node.label}</SafeBreakText></span>
          <span style={{ minWidth: 0, color: colors.muted }}><SafeBreakText>{node.detail}</SafeBreakText></span>
        </div>
      ))}
    </div>
  );
}

function StepStrip({ labels = [], active = 0, frame, durationInFrames, style = {} }) {
  const p = ease(clamp(frame / Math.max(1, durationInFrames * 0.65)));
  return (
    <div style={{ display: "grid", gridTemplateColumns: `repeat(${Math.max(1, labels.length)}, minmax(0, 1fr))`, gap: 10, alignItems: "stretch", minWidth: 0, ...style }}>
      {labels.map((label, index) => <Tile key={`${label}-${index}`} label={label} selected={index === Math.min(active, Math.floor(p * labels.length))} tone={index === labels.length - 1 ? "gold" : "aqua"} style={{ minWidth: 0, minHeight: 92, padding: "10px 12px", overflowWrap: "normal", wordBreak: "normal", textAlign: "center" }} />)}
    </div>
  );
}

export default function Shot({ scene, index, frame, globalFrame, durationInFrames, totalFrames, fps, scenes }) {
  const localFrame = Math.max(0, Number.isFinite(frame) ? frame : 0);
  const safeDuration = Math.max(1, Number.isFinite(durationInFrames) ? durationInFrames : 1);
  const safeFps = Math.max(1, Number.isFinite(fps) ? fps : 60);
  const entrance = ease(clamp(localFrame / Math.min(30, safeDuration)));
  const pointerProgress = ease(clamp((localFrame - 5) / Math.max(1, Math.min(safeDuration * 0.58, safeFps * 2.1))));
  const globalProgress = clamp((Number.isFinite(globalFrame) ? globalFrame : 0) / Math.max(1, (Number.isFinite(totalFrames) ? totalFrames : 1) - 1));
  const ui = scene?.ui || {};
  const finishProgress = ui.layout === "finish" ? clamp(localFrame / safeDuration) : 0;
  const finishZipProgress = ui.layout === "finish" ? ease(clamp((finishProgress - 0.68) / 0.24)) : 0;
  const finishFollow = ui.layout === "finish" ? ease(clamp((finishProgress - 0.54) / 0.14)) : 0;
  const target = ui.layout === "finish" ? [0.826, 0.5266] : (Array.isArray(ui.focus) ? ui.focus : [0.7, 0.6]);
  const finishButtonX = PANEL.left + 140 + clamp(target[0]) * (PANEL.width - 280);
  const targetX = ui.layout === "finish"
    ? finishButtonX + (PANEL.left + 1010 + 32 - finishButtonX) * finishFollow - 500 * finishZipProgress
    : finishButtonX;
  const finishButtonY = PANEL.top + 130 + clamp(target[1]) * (PANEL.height - 205);
  const targetY = ui.layout === "finish"
    ? finishButtonY + (PANEL.top + 390 - 26 - finishButtonY) * finishFollow - 140 * finishZipProgress
    : finishButtonY;
  const startX = PANEL.left + 180;
  const startY = PANEL.top + PANEL.height - 90;
  const cursorX = startX + (targetX - startX) * pointerProgress + Math.sin(localFrame / safeFps * 1.35) * 2.2;
  const cursorY = startY + (targetY - startY) * pointerProgress + Math.cos(localFrame / safeFps * 1.1) * 1.8;
  const pressAt = safeDuration * (ui.layout === "finish" ? 0.38 : 0.58);
  const press = ui.gesture === "click" ? clamp(1 - Math.abs(localFrame - pressAt) / Math.max(5, safeFps * 0.16)) : 0;
  const activeChapter = chapterFor(scenes || [], index);
  const sceneNumber = String(index + 1).padStart(2, "0");
  const sceneCount = String((scenes || []).length || 32).padStart(2, "0");
  const panelDrift = Math.sin((Number.isFinite(globalFrame) ? globalFrame : 0) / safeFps / 8) * 2;
  const hidePointer = ui.gesture === "keys" || (ui.layout === "finish" && finishProgress >= 0.98);

  return (
    <div
      aria-label={scene?.visual || scene?.title || "ShadowPlayer tutorial scene"}
      style={{
        position: "absolute",
        inset: 0,
        width: 1920,
        height: 1080,
        overflow: "hidden",
        color: colors.ink,
        fontFamily: "Inter, Arial, sans-serif",
        background: "radial-gradient(ellipse at 54% 52%, #12313a 0%, #09171e 48%, #061017 100%)",
      }}
    >
      <div aria-hidden="true" style={{ position: "absolute", left: 0, top: 0, width: 1920, height: 1080, background: "linear-gradient(116deg, transparent 0 66%, rgba(141,243,244,0.035) 66.1% 66.35%, transparent 66.45% 100%)" }} />
      <Brand x={74} y={48} size={76} />
      <div style={{ ...textStyle, position: "absolute", left: 166, top: 58, fontSize: 44, fontWeight: 800, letterSpacing: 2 }}>SHADOWPLAYER</div>
      <div style={{ ...textStyle, position: "absolute", left: 650, top: 58, width: 700, color: colors.muted, fontSize: 44, textAlign: "center" }}>{activeChapter}</div>
      <div style={{ ...textStyle, position: "absolute", left: 1370, top: 58, width: 300, fontSize: 44, fontVariantNumeric: "tabular-nums", textAlign: "right" }}>SHOT {sceneNumber} / {sceneCount}</div>
      <Title style={{ position: "absolute", left: 96, top: 138, width: 1510, fontSize: 52 }}>{scene?.title || "ShadowPlayer tutorial"}</Title>

      <div
        style={{
          position: "absolute",
          left: PANEL.left,
          top: PANEL.top + panelDrift + 10 * (1 - entrance),
          width: PANEL.width,
          height: PANEL.height,
          opacity: 1,
          transform: `scale(${0.992 + 0.008 * entrance})`,
          transformOrigin: "center center",
          zIndex: 10,
        }}
      >
        <MainContent scene={scene} frame={localFrame} durationInFrames={safeDuration} fps={safeFps} />
      </div>

      <svg
        aria-hidden="true"
        style={{ position: "absolute", inset: 0, width: 1920, height: 1080, pointerEvents: "none", zIndex: 30 }}
      >
        <rect x="178" y="870" width="1564" height="7" rx="4" fill="#243c46" />
        <rect x="178" y="870" width={1564 * globalProgress} height="7" rx="4" fill={colors.aqua} opacity="0.8" />
        <circle cx={178 + 1564 * globalProgress} cy="873.5" r="9" fill={colors.ink} />
      </svg>
      {!hidePointer ? <Cursor x={cursorX - 7} y={cursorY - 7} press={press} /> : null}
    </div>
  );
}

// OpenAI-Codex
