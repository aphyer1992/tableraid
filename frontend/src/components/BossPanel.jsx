import { HelpButton, EncyclopediaButton } from './Guide.jsx'

export default function BossPanel({ encounter, bossDisplay, phase, pending, dispatch, loading, mapRound }) {
  return (
    <div style={{ padding: 8 }}>
      <div style={{ textAlign: 'center', fontWeight: 700, fontSize: 14, padding: '6px 0', borderBottom: '1px solid #333', marginBottom: 8 }}>
        Round {mapRound ?? '—'}
        <div style={{ marginTop: 4, display: 'flex', justifyContent: 'center', gap: 6 }}>
          <HelpButton />
          <EncyclopediaButton boss={encounter?.id} mode={encounter?.mode} label="All cards" />
        </div>
      </div>

      {(bossDisplay || []).map((item, i) => (
        <div key={i} style={{
          background: '#f8f4e3',
          color: '#222',
          borderRadius: 6,
          padding: 10,
          marginBottom: 10,
          border: '2px solid #c8a96b',
        }}>
          {item.when && <div style={{ fontSize: 10, fontWeight: 700, color: '#922b21', textTransform: 'uppercase', letterSpacing: 0.5 }}>{item.when}</div>}
          <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 6 }}>{item.name}</div>
          <div style={{ fontSize: 12, lineHeight: 1.5, whiteSpace: 'pre-wrap' }}>{item.text}</div>
        </div>
      ))}
    </div>
  )
}
