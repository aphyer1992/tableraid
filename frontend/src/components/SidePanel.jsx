// The hero and boss panels beside the board. Drag the bar on a panel's inner edge to resize it,
// double-click the bar for the default width. Widths are remembered in this browser.

import { useState, useRef, useLayoutEffect } from 'react'

const PANELS = {
  left: { defaultWidth: 300, storageKey: 'tableraid.leftPanelWidth' },
  right: { defaultWidth: 220, storageKey: 'tableraid.rightPanelWidth' },
}
const MIN_WIDTH = 180
const MIN_CENTER = 360 // the board's share of the window; it scrolls if it needs more

const maxWidth = () => Math.max(MIN_WIDTH, (window.innerWidth - MIN_CENTER) / 2)

function loadWidth({ defaultWidth, storageKey }) {
  try {
    return Number(localStorage.getItem(storageKey)) || defaultWidth
  } catch {
    return defaultWidth
  }
}

export default function SidePanel({ side, children }) {
  const panel = PANELS[side]
  const [width, setWidth] = useState(() => loadWidth(panel))
  const [dragging, setDragging] = useState(false)
  const [hover, setHover] = useState(false)
  const drag = useRef(null) // { x, width } where the drag began
  // In CSS, so a wide panel gives way when the window shrinks and comes back when it grows
  const cssWidth = `max(${MIN_WIDTH}px, min(${width}px, calc((100vw - ${MIN_CENTER}px) / 2)))`

  // The combat meter sits next to the boss panel
  useLayoutEffect(() => {
    document.documentElement.style.setProperty(`--${side}-panel-width`, cssWidth)
  }, [side, cssWidth])

  const save = (w) => {
    try { localStorage.setItem(panel.storageKey, String(w)) } catch { /* not remembered */ }
  }
  const onPointerDown = (e) => {
    if (e.button !== 0) return
    e.preventDefault() // don't select text
    e.currentTarget.setPointerCapture(e.pointerId)
    drag.current = { x: e.clientX, width: Math.max(MIN_WIDTH, Math.min(width, maxWidth())) }
    setDragging(true)
  }
  const onPointerMove = (e) => {
    if (!drag.current) return
    const moved = (e.clientX - drag.current.x) * (side === 'left' ? 1 : -1)
    if (moved) setWidth(Math.round(Math.max(MIN_WIDTH, Math.min(drag.current.width + moved, maxWidth()))))
  }
  const endDrag = () => {
    if (!drag.current) return
    drag.current = null
    setDragging(false)
    save(width)
  }

  const content = (
    <div key="content" style={{ width: cssWidth, flexShrink: 0, overflowY: 'auto', background: '#16213e' }}>
      {children}
    </div>
  )
  const handle = (
    <div
      key="handle"
      role="separator"
      aria-orientation="vertical"
      title="Drag to resize · double-click to reset"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onLostPointerCapture={endDrag}
      onDoubleClick={() => { setWidth(panel.defaultWidth); save(panel.defaultWidth) }}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        width: 7, flexShrink: 0, cursor: 'col-resize', touchAction: 'none',
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        background: dragging || hover ? '#c8a96b' : '#2a3350',
      }}
    >
      <div style={{ width: 2, height: 28, borderRadius: 1, background: dragging || hover ? '#1a1a2e' : '#7a8aa6' }} />
    </div>
  )
  return side === 'left' ? [content, handle] : [handle, content]
}
