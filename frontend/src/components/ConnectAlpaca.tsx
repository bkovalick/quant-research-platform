import { useState } from "react"
import type { CSSProperties, FormEvent } from "react"
import { connectAlpaca } from "../utils/runLive"
import { button, friendlyError } from "../utils/ui"

/** Asks for the Alpaca paper keys. The Live page shows it only while no account is connected. */
export default function ConnectAlpaca({ onConnected }: { onConnected: () => void }) {
  const [key, setKey] = useState("")
  const [secret, setSecret] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setSaving(true)
    setError(null)
    try {
      await connectAlpaca(key, secret)
      onConnected()
    } catch (e: any) {
      setError(friendlyError(e?.response?.data?.detail ?? e?.message ?? "Could not connect"))
    } finally {
      setSaving(false)
    }
  }

  return (
    <form style={card} onSubmit={submit}>
      <h2 style={title}>Connect your Alpaca paper account</h2>
      <ol style={steps}>
        <li>Open a paper account at <a style={link} href="https://app.alpaca.markets" target="_blank" rel="noreferrer">app.alpaca.markets</a> and set its balance to $1,000,000, the maximum. Each strategy starts with $100,000 of it, and the balance can't be changed later.</li>
        <li>Generate its API keys and copy both. Alpaca shows the secret only once.</li>
        <li>Paste them here. They are checked with Alpaca and saved only on the computer running this app.</li>
      </ol>
      <label style={field}>Key
        <input style={input} type="password" autoComplete="off" value={key} onChange={e => setKey(e.target.value)} />
      </label>
      <label style={field}>Secret
        <input style={input} type="password" autoComplete="off" value={secret} onChange={e => setSecret(e.target.value)} />
      </label>
      {error && <div style={errorLine} role="alert">{error}</div>}
      <button type="submit" style={button("primary", "lg")} disabled={saving || !key.trim() || !secret.trim()}>
        {saving ? "Checking…" : "Connect"}
      </button>
    </form>
  )
}

const card: CSSProperties = {
  maxWidth: 480, margin: "48px auto", padding: 24, background: "var(--surface)",
  border: "1px solid var(--border-muted)", borderRadius: "var(--radius)",
}
const title: CSSProperties = { fontSize: 16, fontWeight: 600, color: "var(--text)", margin: "0 0 12px" }
const steps: CSSProperties = { fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.6, margin: "0 0 18px", paddingLeft: 18 }
const link: CSSProperties = { color: "var(--accent)" }
const field: CSSProperties = { display: "block", fontSize: 12, fontWeight: 600, color: "var(--text-muted)", marginBottom: 14 }
const input: CSSProperties = {
  display: "block", width: "100%", boxSizing: "border-box", marginTop: 6, padding: "8px 10px", fontSize: 13,
  background: "var(--bg)", color: "var(--text)", border: "1px solid var(--border)", borderRadius: "var(--radius)",
}
const errorLine: CSSProperties = { fontSize: 12, color: "var(--danger)", marginBottom: 14 }
