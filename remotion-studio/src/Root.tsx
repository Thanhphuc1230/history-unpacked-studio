import React from "react";
import { Composition } from "remotion";
import {
  DailyWhyFormulaCard,
  defaultDailyWhyFormulaProps,
} from "./DailyWhyFormulaCard";
import {
  CapitalChroniclesChart,
  defaultCapitalChartProps,
} from "./CapitalChroniclesChart";

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="DailyWhyFormulaCard"
        component={DailyWhyFormulaCard}
        durationInFrames={240}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={defaultDailyWhyFormulaProps}
      />
      <Composition
        id="CapitalChroniclesChart"
        component={CapitalChroniclesChart}
        durationInFrames={240}
        fps={30}
        width={1920}
        height={1080}
        defaultProps={defaultCapitalChartProps}
      />
    </>
  );
};
