import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export interface ChartBar {
  year: string;
  value: number;
  display: string;
  highlight?: boolean;
}

export interface CapitalChroniclesChartProps {
  tag: string;
  headline: string;
  metricLabel: string;
  targetNumber: number;
  numberPrefix: string;
  numberSuffix: string;
  bars: ChartBar[];
  verdict: string;
}

export const defaultCapitalChartProps: CapitalChroniclesChartProps = {
  tag: "CAPITAL CHRONICLES · FINANCIAL AUTOPSY",
  headline: "How Kodak's Market Value Collapsed",
  metricLabel: "PEAK MARKET CAP WIPED OUT",
  targetNumber: 31,
  numberPrefix: "$",
  numberSuffix: "B",
  bars: [
    { year: "1996", value: 31, display: "$31B" },
    { year: "2000", value: 18, display: "$18B" },
    { year: "2004", value: 9.2, display: "$9.2B" },
    { year: "2008", value: 1.8, display: "$1.8B" },
    { year: "2012", value: 0.1, display: "$0.1B", highlight: true },
  ],
  verdict: "Invented the digital camera in 1975 — filed for bankruptcy in 2012.",
};

export const CapitalChroniclesChart: React.FC<CapitalChroniclesChartProps> = ({
  tag,
  headline,
  metricLabel,
  targetNumber,
  numberPrefix,
  numberSuffix,
  bars,
  verdict,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const headerSpring = spring({ frame, fps, config: { damping: 18, stiffness: 110 } });
  const countProgress = interpolate(frame, [10, 75], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const currentNum = Math.round(targetNumber * countProgress);
  const maxVal = Math.max(...bars.map((b) => b.value), 1);

  const verdictOpacity = interpolate(frame, [145, 175], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        background: "linear-gradient(135deg, #090D16 0%, #111827 55%, #1E1B18 100%)",
        fontFamily: "'Segoe UI', 'Roboto', 'Helvetica Neue', Arial, sans-serif",
        padding: "64px 92px",
        color: "#F8FAFC",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
      }}
    >
      {/* Top Row: Tag + Headline + Animated Big Counter */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "flex-start",
          opacity: headerSpring,
          transform: `translateY(${interpolate(headerSpring, [0, 1], [-30, 0])}px)`,
        }}
      >
        <div style={{ maxWidth: 1050, display: "flex", flexDirection: "column", gap: 14 }}>
          <div
            style={{
              fontSize: 22,
              fontWeight: 800,
              letterSpacing: 3,
              color: "#F59E0B",
            }}
          >
            {tag}
          </div>
          <div style={{ fontSize: 64, fontWeight: 900, lineHeight: 1.08 }}>
            {headline}
          </div>
        </div>

        <div
          style={{
            backgroundColor: "rgba(239, 68, 68, 0.14)",
            border: "2px solid rgba(239, 68, 68, 0.65)",
            borderRadius: 20,
            padding: "22px 36px",
            textAlign: "right",
            minWidth: 340,
          }}
        >
          <div style={{ fontSize: 18, fontWeight: 700, letterSpacing: 2, color: "#FCA5A5" }}>
            {metricLabel}
          </div>
          <div style={{ fontSize: 82, fontWeight: 900, color: "#EF4444", lineHeight: 1.05 }}>
            {numberPrefix}
            {currentNum}
            {numberSuffix}
          </div>
        </div>
      </div>

      {/* Animated Bar Chart */}
      <div
        style={{
          flex: 1,
          display: "flex",
          alignItems: "flex-end",
          justifyContent: "space-between",
          gap: 36,
          padding: "48px 36px 24px 36px",
          margin: "28px 0",
          backgroundColor: "rgba(255,255,255,0.03)",
          border: "1px solid rgba(255,255,255,0.1)",
          borderRadius: 24,
        }}
      >
        {bars.map((bar, i) => {
          const barSpring = spring({
            frame: Math.max(0, frame - (24 + i * 18)),
            fps,
            config: { damping: 16, stiffness: 100 },
          });
          const heightPx = Math.max(24, Math.round((bar.value / maxVal) * 340 * barSpring));
          return (
            <div
              key={bar.year}
              style={{
                flex: 1,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 14,
              }}
            >
              <div
                style={{
                  fontSize: 32,
                  fontWeight: 900,
                  color: bar.highlight ? "#EF4444" : "#F8FAFC",
                  opacity: barSpring,
                }}
              >
                {bar.display}
              </div>
              <div
                style={{
                  width: "72%",
                  height: heightPx,
                  borderRadius: "14px 14px 4px 4px",
                  background: bar.highlight
                    ? "linear-gradient(180deg, #EF4444 0%, #991B1B 100%)"
                    : "linear-gradient(180deg, #F59E0B 0%, #B45309 100%)",
                  boxShadow: bar.highlight
                    ? "0 0 28px rgba(239,68,68,0.45)"
                    : "0 0 20px rgba(245,158,11,0.22)",
                }}
              />
              <div
                style={{
                  fontSize: 26,
                  fontWeight: 800,
                  color: bar.highlight ? "#FCA5A5" : "#94A3B8",
                }}
              >
                {bar.year}
              </div>
            </div>
          );
        })}
      </div>

      {/* Verdict Footer */}
      <div
        style={{
          opacity: verdictOpacity,
          borderLeft: "6px solid #F59E0B",
          paddingLeft: 24,
          fontSize: 30,
          fontWeight: 700,
          color: "#E2E8F0",
        }}
      >
        {verdict}
      </div>
    </AbsoluteFill>
  );
};
