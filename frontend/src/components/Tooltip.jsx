// Explanations that appear when the player points at something. Spread tip(content) onto
// any element; <TipLayer /> (mounted once, in main.jsx) draws the open one next to it.
//
// content is JSX, or a function returning it, which is only called when the tip opens.
// Browsers send no mouse events to a disabled button, so put the tip on a wrapper around it.

import { useState, useEffect, useLayoutEffect, useRef } from 'react'
import { createPortal } from 'react-dom'

const OPEN_DELAY = 250 // ms, so sweeping the mouse across the board doesn't flash tips
const GAP = 8

let setOpenTip = () => {}
let timer = null

function close() {
  clearTimeout(timer)
  setOpenTip(null)
}

export function tip(content) {
  if (!content) return {}
  return {
    onMouseEnter: (e) => {
      if (e.buttons) return // dragging a hero
      const anchor = e.currentTarget
      clearTimeout(timer)
      timer = setTimeout(() => setOpenTip({ anchor, content }), OPEN_DELAY)
    },
    onMouseLeave: close,
  }
}

export function TipLayer() {
  const [open, setOpen] = useState(null) // { anchor, content }
  const [pos, setPos] = useState(null)
  const boxRef = useRef(null)

  useEffect(() => {
    setOpenTip = setOpen
    return () => { setOpenTip = () => {} }
  }, [])

  // Anything the player does closes it. An anchor that's redrawn away sends no mouseleave,
  // so also watch where the mouse is.
  useEffect(() => {
    if (!open) return
    const onMove = (e) => { if (!open.anchor.contains(e.target)) close() }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mousedown', close, true)
    window.addEventListener('keydown', close, true)
    window.addEventListener('scroll', close, true)
    return () => {
      window.removeEventListener('mousemove', onMove)
      window.removeEventListener('mousedown', close, true)
      window.removeEventListener('keydown', close, true)
      window.removeEventListener('scroll', close, true)
    }
  }, [open])

  // Beside the anchor, on whichever side has room, kept inside the window
  useLayoutEffect(() => {
    if (!open || !boxRef.current) { setPos(null); return }
    const a = open.anchor.getBoundingClientRect()
    const { width: w, height: h } = boxRef.current.getBoundingClientRect()
    const vw = window.innerWidth, vh = window.innerHeight
    let left = a.right + GAP
    let top = a.top
    if (left + w > vw - GAP) left = a.left - GAP - w
    if (left < GAP) { // no room on either side: below, or above
      left = Math.min(a.left, vw - w - GAP)
      top = a.bottom + GAP + h <= vh ? a.bottom + GAP : a.top - GAP - h
    }
    setPos({ left: Math.max(GAP, left), top: Math.max(GAP, Math.min(top, vh - h - GAP)) })
  }, [open])

  if (!open) return null
  const content = typeof open.content === 'function' ? open.content() : open.content
  if (!content) return null
  return createPortal(
    <div ref={boxRef} role="tooltip" style={{
      position: 'fixed', left: pos?.left ?? 0, top: pos?.top ?? 0, visibility: pos ? 'visible' : 'hidden',
      zIndex: 1000, maxWidth: 300, pointerEvents: 'none',
      background: '#0b1020', color: '#ddd', border: '1px solid #c8a96b', borderRadius: 6,
      boxShadow: '0 4px 16px rgba(0,0,0,0.6)', padding: '8px 10px', fontSize: 12, lineHeight: 1.45,
    }}>
      {content}
    </div>,
    document.body,
  )
}
