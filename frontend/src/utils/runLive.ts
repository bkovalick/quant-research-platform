import axios from "axios"
import type { RunProgress } from "./runExperiment"

const API = "http://localhost:8000"
const POLL_MS = 500

export const runLive = async (endpoint: string, callback: (data: any) => void) => {
  const poll = async () => {
    try {
      const response = await axios.get(`${API}/${endpoint}`)
      callback(response.data)
    } catch (error) {
      console.error(error)
    } finally {
      setTimeout(poll, POLL_MS)
    }
  }
  poll()
}

/**
 * One holding in the broker account, as GET /portfolio returns it (snake_case, like the rest
 * of the API). The first four come from the broker; the backend computes the rest from them.
 * Price-based fields are null when the broker has no price, so the UI shows a dash, not a 0.
 */
export interface Position {
  symbol: string
  quantity: number                    // negative for a short
  average_cost: number                // per share
  last_price: number | null
  previous_close: number | null       // yesterday's close: the base for today's change

  market_value: number | null         // quantity * last_price
  cost_basis: number                  // quantity * average_cost
  total_gain: number | null           // market_value - cost_basis, dollars
  total_gain_pct: number | null       // total_gain / |cost_basis|, as a fraction (0.05 = 5%)
  todays_gain: number | null          // quantity * (last_price - previous_close), dollars
  todays_change_pct: number | null    // last_price / previous_close - 1, as a fraction
  weight: number | null               // market_value / account equity

  // Only filled in when one strategy is shown
  target_weight: number | null
  drift: number | null                // weight - target_weight
}

export interface Deployment {
  name: string                        // the strategy's name: the deployment's id
  account: string
  status: "pending" | "active" | "paused"
  schedule: string
  created_at: string
  inception_date: string | null       // null until its first orders are submitted
  last_rebalance: string | null
  next_rebalance: string | null
  config_hash: string | null
  git_commit: string | null
}

/** The broker account, or one strategy's part of it: cash plus positions. */
/** An order sent to the broker that hasn't finished: waiting for the open, or partly filled. */
export interface PendingOrder {
  symbol: string
  side: "buy" | "sell"
  quantity: number
  filled_quantity: number
  status: string
}

export interface Portfolio {
  cash: number
  equity: number                      // cash + sum of market values
  last_equity: number | null          // equity at the previous close: the base for today's change
  positions: Position[]
  as_of: string                       // ISO timestamp of the broker snapshot
  deployments: Deployment[]
  pending_orders: PendingOrder[]      // only filled in for a chosen strategy
}

/** One strategy's cash and positions, or the whole account's when no strategy is given. */
export async function fetchPortfolio(strategy?: string): Promise<Portfolio> {
  return (await axios.get<Portfolio>(`${API}/portfolio`, { params: { deployment: strategy || undefined } })).data
}

/** Connect the Alpaca paper account. The backend checks the keys and keeps them; the page never reads them back. */
export async function connectAlpaca(key: string, secret: string): Promise<void> {
  await axios.post(`${API}/alpaca-keys`, { key, secret })
}

const PREVIEW_POLL_MS = 2000   // a preview replays the strategy for minutes; no need to ask twice a second

/** What a rebalance preview computed (RebalanceResult.to_dict() on the backend). */
export interface RebalancePreview {
  strategy_name: string
  reason: "initial" | "scheduled" | "manual"
  as_of: string                         // market date the targets are for (last close)
  computed_at: string                   // when it ran: submit only accepts today's preview
  submitted: boolean
  target_weights: Record<string, number>
  orders: { symbol: string; side: "buy" | "sell"; quantity: number; estimated_value: number | null }[]
  cash: number
  equity: number
  positions: number
}

/** The preview plus the job id: submitting the orders needs the id. */
export interface PreviewOutcome {
  jobId: string
  preview: RebalancePreview
}

export async function deployStrategy(config: unknown): Promise<{ job_id: string }> {
  return (await axios.post(`${API}/deployments`, config)).data
}

/** Start a new preview from an earlier rebalance job's strategy; returns the new job's id. */
export async function rebalanceStrategy(name: string): Promise<{ job_id: string }> {
  return (await axios.post(`${API}/deployments/${encodeURIComponent(name)}/rebalance`)).data
}

/** Send a finished preview's orders. Errors carry the reason in error.response.data.detail. */
export async function submitOrders(jobId: string): Promise<{ id: string; symbol: string | null; status: string }[]> {
  return (await axios.post(`${API}/deployments/${jobId}/submit_orders`)).data
}

/** Save the current positions of a strategy, or of the whole account, as an Excel file (Positions and Summary sheets). */
export async function downloadPositionsExcel(strategy?: string): Promise<void> {
  const res = await axios.get(`${API}/portfolio.xlsx`, { params: { deployment: strategy || undefined }, responseType: "blob" })
  saveBlob(res.data, `positions_${strategy || "account"}_${new Date().toISOString().slice(0, 10)}.xlsx`)
}

function saveBlob(data: BlobPart, filename: string) {
  const url = window.URL.createObjectURL(new Blob([data]))
  const link = document.createElement("a")
  link.href = url
  link.setAttribute("download", filename)
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(url)
}

/** Save a finished preview's orders as an Excel file (Orders and Summary sheets). */
export async function downloadOrdersExcel(jobId: string, preview: RebalancePreview): Promise<void> {
  const res = await axios.get(`${API}/deployments/${jobId}/orders.xlsx`, { responseType: "blob" })
  saveBlob(res.data, `orders_${preview.strategy_name}_${preview.as_of}.xlsx`)
}

/** Deploy: start the initial preview, report progress, resolve with the orders to review. */
export async function runDeploymentWithProgress(
  config: unknown,
  onProgress: (p: RunProgress) => void,
): Promise<PreviewOutcome> {
  const { job_id } = await deployStrategy(config)
  return { jobId: job_id, preview: await waitForPreview(job_id, onProgress) }
}

/** Rebalance now: start a new preview job (a new id) and wait for it like a deploy. */
export async function runRebalanceWithProgress(
  deploymentName: string,
  onProgress: (p: RunProgress) => void,
): Promise<PreviewOutcome> {
  const { job_id } = await rebalanceStrategy(deploymentName)
  return { jobId: job_id, preview: await waitForPreview(job_id, onProgress) }
}

/** Rebalance jobs share the experiment job store, so progress and result come from /experiments. */
async function waitForPreview(jobId: string, onProgress: (p: RunProgress) => void): Promise<RebalancePreview> {
  for (;;) {
    const progress = (await axios.get<RunProgress>(`${API}/experiments/${jobId}`)).data
    onProgress(progress)
    if (progress.status === "done") break
    if (progress.status === "failed") throw new Error(progress.error ?? "Rebalance failed")
    await new Promise(r => setTimeout(r, PREVIEW_POLL_MS))
  }
  return (await axios.get<RebalancePreview>(`${API}/experiments/${jobId}/result`)).data
}
