import { openGuide } from './Guide.jsx'

const referenceButton = { background: 'none', color: '#f1c40f', border: '1px solid #c8a96b', padding: '10px 32px', fontSize: 15 }

export default function HomeScreen({
  onTutorial, onSingle, onDuo, onDuoCampaign, onContinueDuoCampaign, onCampaign, onReplay, onLeaderboard, onResume,
  campaignWeek, onContinueCampaign, tabCampaignWeek, onUseTabCampaign, error, loading,
}) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', minHeight: 'calc(100vh - var(--site-bar-height, 0px))', gap: 24, background: '#0f0f1a', color: '#eee' }}>
      <h1 style={{ fontSize: 48, letterSpacing: 4, margin: 0 }}>TABLERAID</h1>
      <p style={{ color: '#666', fontSize: 14, margin: 0 }}>Choose a mode to begin</p>
      {onResume && (
        <button
          onClick={onResume}
          style={{ background: '#1e6b3a', color: '#fff', padding: '14px 40px', fontSize: 16, borderRadius: 4, border: 'none', cursor: 'pointer' }}
        >
          Resume Fight
        </button>
      )}
      {campaignWeek != null && (
        <button
          onClick={onContinueCampaign}
          style={{ background: '#1e6b3a', color: '#fff', padding: '14px 40px', fontSize: 16, borderRadius: 4, border: 'none', cursor: 'pointer' }}
        >
          Continue Campaign (Week {campaignWeek})
        </button>
      )}
      {onContinueDuoCampaign && (
        <button
          onClick={onContinueDuoCampaign}
          disabled={loading}
          style={{ background: '#1e6b3a', color: '#fff', padding: '14px 40px', fontSize: 16, borderRadius: 4, border: 'none', cursor: 'pointer' }}
        >
          Continue Two-Player Campaign
        </button>
      )}
      {tabCampaignWeek != null && (
        <div style={{ color: '#aaa', fontSize: 13, textAlign: 'center' }}>
          You also played a campaign as a guest in this tab (Week {tabCampaignWeek}).{' '}
          <button
            onClick={onUseTabCampaign}
            disabled={loading}
            style={{ background: '#2c3e50', color: '#ccc', fontSize: 12 }}
          >
            Keep that one instead
          </button>
        </div>
      )}
      {error && <div style={{ color: '#f66', fontSize: 13 }}>{error}</div>}
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'center', gap: 16, marginTop: 8 }}>
        <button
          onClick={onTutorial}
          style={{ background: '#117864', color: '#fff', padding: '14px 40px', fontSize: 16, borderRadius: 4, border: 'none', cursor: 'pointer' }}
        >
          Tutorial
        </button>
        <button
          onClick={onSingle}
          style={{ background: '#2471a3', color: '#fff', padding: '14px 40px', fontSize: 16, borderRadius: 4, border: 'none', cursor: 'pointer' }}
        >
          Single Encounter
        </button>
        <button
          onClick={onDuo}
          disabled={loading}
          style={{ background: '#6c3483', color: '#fff', padding: '14px 40px', fontSize: 16, borderRadius: 4, border: 'none', cursor: 'pointer' }}
        >
          Two Players
        </button>
        <button
          onClick={onCampaign}
          style={{ background: '#922b21', color: '#fff', padding: '14px 40px', fontSize: 16, borderRadius: 4, border: 'none', cursor: 'pointer' }}
        >
          {campaignWeek != null ? 'New Campaign' : 'Campaign'}
        </button>
        <button
          onClick={onDuoCampaign}
          disabled={loading}
          style={{ background: '#78281f', color: '#fff', padding: '14px 40px', fontSize: 16, borderRadius: 4, border: 'none', cursor: 'pointer' }}
        >
          Two-Player Campaign
        </button>
        <button
          onClick={onReplay}
          style={{ background: '#444', color: '#fff', padding: '14px 40px', fontSize: 16, borderRadius: 4, border: 'none', cursor: 'pointer' }}
        >
          Watch Replay
        </button>
      </div>
      <div style={{ display: 'flex', gap: 16 }}>
        <button onClick={onLeaderboard} style={referenceButton}>Leaderboard</button>
        <button onClick={() => openGuide()} style={referenceButton}>How to Play</button>
        <button onClick={() => openGuide('encyclopedia')} style={referenceButton}>Encyclopedia</button>
      </div>
    </div>
  )
}
