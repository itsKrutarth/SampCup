import { ClipboardList } from 'lucide-react'
import type { ReactNode } from 'react'
import { Navigate } from 'react-router'

import Status from '../components/Status'
import { useAuth } from '../lib/auth'
import { useApi } from '../lib/live'

/** "**Foot Faults:** Server cannot..." -> the bold part in <strong>. */
function inline(text: string): ReactNode[] {
  return text.split(/\*\*(.+?)\*\*/).map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : part))
}

/**
 * The guidelines as an admin pasted them (Admin > Overview): "# Title", "## Heading",
 * "- point" and **bold**; any other line is a paragraph. Shown as written, never reworded.
 */
export function Markup({ text }: { text: string }) {
  const blocks: ReactNode[] = []
  let points: string[] = []
  const endList = () => {
    if (points.length) {
      blocks.push(
        <ul key={`list-${blocks.length}`}>
          {points.map((p, i) => (
            <li key={i}>{inline(p)}</li>
          ))}
        </ul>,
      )
      points = []
    }
  }
  for (const raw of text.split('\n')) {
    const line = raw.trim()
    if (line.startsWith('- ')) {
      points.push(line.slice(2))
      continue
    }
    endList()
    if (!line) continue
    if (line.startsWith('## ')) blocks.push(<h3 key={blocks.length}>{inline(line.slice(3))}</h3>)
    else if (line.startsWith('# ')) blocks.push(<h2 key={blocks.length}>{inline(line.slice(2))}</h2>)
    else blocks.push(<p key={blocks.length}>{inline(line)}</p>)
  }
  endList()
  return <>{blocks}</>
}

/** Volunteer guidelines: only for admins, judges and volunteers (a staff login). */
export default function Guidelines() {
  const { auth } = useAuth()
  const token = auth?.kind === 'staff' ? auth.token : null
  const { data, loading, error } = useApi<{ text: string }>(token ? '/crew/guidelines' : null, token)
  if (!token) return <Navigate to="/staff" replace />
  if (auth?.mustChange) return <Navigate to="/staff/password" replace />
  return (
    <article className="doc" aria-labelledby="guidelines-title">
      <header className="doc-head">
        <ClipboardList size={28} />
        <h1 id="guidelines-title">Volunteer guidelines</h1>
      </header>
      <Status loading={loading} error={error} />
      {data &&
        (data.text.trim() ? (
          <section className="card doc-section">
            <Markup text={data.text} />
          </section>
        ) : (
          <p className="hint">No guidelines yet. An admin adds them in Admin, Overview.</p>
        ))}
    </article>
  )
}
