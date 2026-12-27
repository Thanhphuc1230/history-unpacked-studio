import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export interface FormulaStep {
  code: string;
  label: string;
  direction: "up" | "left" | "down" | "right";
  accent: string;
}

export interface DailyWhyFormulaProps {
  badge: string;
  title: string;
  subtitle: string;
  steps: FormulaStep[];
  footerTip: string;
}

export const defaultDailyWhyFormulaProps: DailyWhyFormulaProps = {
  badge: "DAILY WHY · BƯỚC 2",
  title: "Chiêu Thần Thánh 4 Bước",
  subtitle: "Chỉ cần nhớ đúng 1 nhịp: Lên — Trái — Xuống — Phải",
  steps: [
    { code: "R", label: "Phải Lên", direction: "up", accent: "#E11D48" },
    { code: "U", label: "Trên Trái", direction: "left", accent: "#2563EB" },
    { code: "R'", label: "Phải Xuống", direction: "down", accent: "#D97706" },
    { code: "U'", label: "Trên Phải", direction: "right", accent: "#059669" },
  ],
  footerTip: "Lặp lại đúng 6 lần — khối Rubik sẽ quay về nguyên trạng ban đầu",
};

const ARROW_SYMBOL: Record<FormulaStep["direction"], string> = {
  up: "↑",
  left: "←",
  down: "↓",
  right: "→",
};

const AnimatedRubikFace: React.FC<{
  activeStep: number;
  direction: FormulaStep["direction"];
  accent: string;
  frame: number;
  fps: number;
}> = ({ activeStep, direction, accent, frame, fps }) => {
  const pulse = spring({
    frame: frame % 45,
    fps,
    config: { damping: 14, stiffness: 160 },
  });
  const baseColors = [
    "#FACC15",
    "#FACC15",
    "#EF4444",
    "#3B82F6",
    "#F97316",
    "#EF4444",
    "#22C55E",
    "#FFFFFF",
    "#FFFFFF",
  ];
  const activeCells =
    direction === "up" || direction === "down" ? [2, 5, 8] : [0, 1, 2];

  const shiftPx = interpolate(pulse, [0, 0.5, 1], [0, 10, 0]);
  const dx = direction === "left" ? -shiftPx : direction === "right" ? shiftPx : 0;
  const dy = direction === "up" ? -shiftPx : direction === "down" ? shiftPx : 0;

  return (
    <div
      style={{
        width: 340,
        height: 340,
        backgroundColor: "#FFFFFF",
        border: "6px solid #18181B",
        borderRadius: 28,
        boxShadow: "12px 12px 0px #18181B",
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        justifyContent: "center",
        position: "relative",
      }}
    >
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(3, 76px)",
          gridTemplateRows: "repeat(3, 76px)",
          gap: 10,
        }}
      >
        {baseColors.map((color, idx) => {
          const isMoving = activeStep >= 0 && activeCells.includes(idx);
          return (
            <div
              key={idx}
              style={{
                width: 76,
                height: 76,
                borderRadius: 12,
                backgroundColor: isMoving ? accent : color,
                border: "4px solid #18181B",
                transform: isMoving ? `translate(${dx}px, ${dy}px) scale(1.04)` : "none",
                boxShadow: isMoving ? "0 6px 0 rgba(24,24,27,0.25)" : "none",
              }}
            />
          );
        })}
      </div>

      {activeStep >= 0 && (
        <div
          style={{
            position: "absolute",
            bottom: -24,
            backgroundColor: accent,
            color: "#FFFFFF",
            border: "4px solid #18181B",
            borderRadius: 999,
            padding: "6px 22px",
            fontSize: 28,
            fontWeight: 900,
            letterSpacing: 1,
            boxShadow: "5px 5px 0 #18181B",
          }}
        >
          {ARROW_SYMBOL[direction]} BƯỚC {activeStep + 1}/4
        </div>
      )}
    </div>
  );
};

export const DailyWhyFormulaCard: React.FC<DailyWhyFormulaProps> = ({
  badge,
  title,
  subtitle,
  steps,
  footerTip,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();

  const headerEnter = spring({
    frame,
    fps,
    config: { damping: 16, stiffness: 120 },
  });
  const headerY = interpolate(headerEnter, [0, 1], [-40, 0]);
  const headerOpacity = interpolate(headerEnter, [0, 1], [0, 1]);

  // Step timeline: intro 0..24, each step 45 frames
  const activeStep =
    frame < 24 ? -1 : Math.min(steps.length - 1, Math.floor((frame - 24) / 45));
  const currentStepObj = steps[Math.max(0, activeStep)];
  const progressPct = interpolate(frame, [0, durationInFrames - 1], [0, 100], {
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        backgroundColor: "#F5F1E6",
        backgroundImage:
          "radial-gradient(rgba(24,24,27,0.08) 1.5px, transparent 1.5px)",
        backgroundSize: "28px 28px",
        fontFamily: "'Segoe UI', 'Roboto', 'Helvetica Neue', Arial, sans-serif",
        padding: "56px 84px",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        color: "#18181B",
      }}
    >
      {/* Header */}
      <div
        style={{
          transform: `translateY(${headerY}px)`,
          opacity: headerOpacity,
          display: "flex",
          flexDirection: "column",
          gap: 12,
        }}
      >
        <div
          style={{
            alignSelf: "flex-start",
            backgroundColor: "#FACC15",
            border: "4px solid #18181B",
            borderRadius: 12,
            padding: "6px 18px",
            fontSize: 22,
            fontWeight: 900,
            letterSpacing: 1.2,
            boxShadow: "5px 5px 0 #18181B",
          }}
        >
          {badge}
        </div>
        <div style={{ fontSize: 68, fontWeight: 900, lineHeight: 1.1 }}>
          {title}
        </div>
        <div style={{ fontSize: 30, fontWeight: 600, color: "#52525B" }}>
          {subtitle}
        </div>
      </div>

      {/* Main content: Animated Rubik visual + 4 kinetic step cards */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 56,
        }}
      >
        <AnimatedRubikFace
          activeStep={activeStep}
          direction={currentStepObj.direction}
          accent={currentStepObj.accent}
          frame={frame}
          fps={fps}
        />

        <div
          style={{
            flex: 1,
            display: "grid",
            gridTemplateColumns: "repeat(2, 1fr)",
            gap: 28,
          }}
        >
          {steps.map((st, i) => {
            const cardStart = 20 + i * 45;
            const pop = spring({
              frame: Math.max(0, frame - cardStart),
              fps,
              config: { damping: 14, stiffness: 150 },
            });
            const isActive = activeStep === i;
            const isVisible = frame >= cardStart;
            const scale = isVisible
              ? interpolate(pop, [0, 1], [0.75, isActive ? 1.05 : 1.0])
              : 0.92;

            return (
              <div
                key={st.code + i}
                style={{
                  opacity: isVisible ? 1 : 0.25,
                  transform: `scale(${scale})`,
                  backgroundColor: isActive ? st.accent : "#FFFFFF",
                  color: isActive ? "#FFFFFF" : "#18181B",
                  border: "5px solid #18181B",
                  borderRadius: 24,
                  padding: "28px 32px",
                  boxShadow: isActive
                    ? "12px 12px 0 #18181B"
                    : "6px 6px 0 #18181B",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                }}
              >
                <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                  <div
                    style={{
                      fontSize: 22,
                      fontWeight: 800,
                      opacity: isActive ? 0.9 : 0.55,
                    }}
                  >
                    NHỊP {i + 1} · {st.code}
                  </div>
                  <div style={{ fontSize: 40, fontWeight: 900 }}>
                    {st.label}
                  </div>
                </div>
                <div
                  style={{
                    width: 82,
                    height: 82,
                    borderRadius: 20,
                    backgroundColor: isActive ? "#18181B" : st.accent,
                    color: "#FFFFFF",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                    fontSize: 48,
                    fontWeight: 900,
                    border: "4px solid #18181B",
                  }}
                >
                  {ARROW_SYMBOL[st.direction]}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Footer tip + progress */}
      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            fontSize: 26,
            fontWeight: 700,
            color: "#3F3F46",
          }}
        >
          <span>Mẹo nhớ nhanh: {footerTip}</span>
          <span style={{ fontWeight: 900, color: "#18181B" }}>
            {Math.round(progressPct)}%
          </span>
        </div>
        <div
          style={{
            width: "100%",
            height: 16,
            backgroundColor: "#E4E0D2",
            borderRadius: 999,
            border: "3px solid #18181B",
            overflow: "hidden",
          }}
        >
          <div
            style={{
              width: `${progressPct}%`,
              height: "100%",
              backgroundColor: currentStepObj.accent,
            }}
          />
        </div>
      </div>
    </AbsoluteFill>
  );
};
