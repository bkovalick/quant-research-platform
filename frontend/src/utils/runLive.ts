import axios from "axios"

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

  // The deployed strategy's view: null when no strategy targets this account
  target_weight: number | null
  drift: number | null                // weight - target_weight
}

/** The broker account: cash plus positions. */
export interface Portfolio {
  cash: number
  equity: number                      // cash + sum of market values
  positions: Position[]
  as_of: string                       // ISO timestamp of the broker snapshot
}

export async function fetchPortfolio(): Promise<Portfolio> {
  return (await axios.get<Portfolio>(`${API}/portfolio`)).data
}

export async function deployStrategy(strategyConfig: any): Promise<any> {
  return (await axios.post(`${API}/deployments`, strategyConfig)).data
}

export async function rebalanceStrategy(jobId: string): Promise<any> {
  return (await axios.post(`${API}/deployments/${jobId}/rebalance_strategy`)).data
}

export async function submitOrders(id: string): Promise<any> {
  return (await axios.post(`${API}/deployments/${id}/submit_orders`)).data
}