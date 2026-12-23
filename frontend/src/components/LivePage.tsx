// import { useMemo } from "react"
// import type { CSSProperties } from "react"
// import {
//   ResponsiveContainer, LineChart, Line, XAxis, YAxis, ReferenceLine,
//   BarChart, Bar, Cell, Tooltip, Legend,
// } from "recharts"
// import { formatStrategyName } from "../utils/strategyName"

interface Props {
  runs: any[]
  selectedRun: any | null
  onSelectRun: (run: any) => void
}

export default function LivePage({ selectedRun }: Props) {
  return (
    <div style={{ padding: "20px 24px" }}>
      <h1>Live Page</h1>
      <p>{selectedRun ? selectedRun.strategy_name : "No strategy selected"}</p>
    </div>
  )
}