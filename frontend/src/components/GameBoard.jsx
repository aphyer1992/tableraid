import { useLayoutEffect, useRef } from 'react'
import Cell from './Cell.jsx'
import BoardOverlay from './BoardOverlay.jsx'
import { PlaybackOverlay } from '../playback.jsx'

const CELL_SIZE = 60
const ROWS_AT_FULL_SIZE = 11 // a board with more is drawn smaller, to fit the screen

// Figure-type colours (fallback when figure has no cell_color)
const TYPE_COLORS = {
  hero: '#1a4a7a',
  boss: '#7a1a1a',
  minion: '#4a1a7a',
  obstacle: '#555',
  marker: 'transparent',
}

export default function GameBoard({ mapData, validCoords, pendingType, onCellClick, onCellMouseDown, onCellMouseUp, cursorPos, heroAttackMap, onCellAttack, heroMoveMap, onCellMove, movePaths, playback, figureNotes, seat }) {
  const { width, height, cells, cell_highlights = [], view_window: viewWindow } = mapData

  // Boards taller than the screen (Blazing Ramparts) send a view_window: show
  // that many rows in a scrollable box, and jump to the encounter's suggested
  // bottom row whenever it changes. The player can scroll freely in between.
  const scrollRef = useRef(null)
  useLayoutEffect(() => {
    if (!viewWindow || !scrollRef.current) return
    scrollRef.current.scrollTop = Math.max(0, (height - viewWindow.bottom_row - viewWindow.rows) * CELL_SIZE)
  }, [viewWindow?.bottom_row, viewWindow?.rows, height])

  // Cell highlights are computed encounter-side and cover everything from
  // static terrain coloring to a moving hazard's danger zone and next-move
  // preview. "ground" replaces a cell's base color; "zone" tints it with a
  // translucent overlay; "icon" overlays a fading preview image. BoardOverlay draws the
  // "ring" and "arrow" ones.
  const groundColors = {}
  const zoneColors = {}
  const cellIcons = {}
  const cellTips = {} // what the encounter says about a square, shown when pointing at it
  for (const highlight of cell_highlights) {
    for (const coord of highlight.coords) {
      const key = `${coord.x},${coord.y}`
      if (highlight.tip && !cellTips[key]?.includes(highlight.tip)) (cellTips[key] ??= []).push(highlight.tip)
      if (highlight.kind === 'ground') {
        groundColors[key] = highlight.color
      } else if (highlight.kind === 'zone') {
        zoneColors[key] = highlight.color
      } else if (highlight.kind === 'icon') {
        (cellIcons[key] ??= []).push({ image: highlight.image, opacity: highlight.opacity })
      }
    }
  }

  // "sprite" highlights are large (e.g. 2x2) images that aren't tied to one
  // cell (Vari'el waiting to strafe). w/h are in squares.
  //  * With `edge: 'top'|'bottom'` the sprite sits in a band just outside the
  //    top/bottom of the *visible* board (which may be scrolled); coords[0].x
  //    is its left column.
  //  * Otherwise coords[0] is its bottom-left square on the board and may be
  //    off the board; the board reserves margin for it.
  const sprites = cell_highlights.filter(h => h.kind === 'sprite' && h.coords?.length)
  const boardSprites = sprites.filter(s => !s.edge)
  const edgeSprites = sprites.filter(s => s.edge)
  const bandRows = Math.max(0, ...edgeSprites.map(s => s.h ?? 1))
  const margin = { top: 0, bottom: 0, left: 0, right: 0 }
  for (const s of boardSprites) {
    const { x, y } = s.coords[0]
    const w = s.w ?? 1, h = s.h ?? 1
    margin.top = Math.max(margin.top, y + h - height)
    margin.bottom = Math.max(margin.bottom, -y)
    margin.left = Math.max(margin.left, -x)
    margin.right = Math.max(margin.right, x + w - width)
  }

  const renderSprite = (s, key, left, top) => (
    <div key={key} title={s.label} style={{
      position: 'absolute', left, top,
      width: (s.w ?? 1) * CELL_SIZE, height: (s.h ?? 1) * CELL_SIZE,
      opacity: s.opacity ?? 1,
      border: `2px dashed ${s.color || '#ff7a1a'}`,
      borderRadius: 8,
      background: 'rgba(0,0,0,0.35)',
      boxSizing: 'border-box',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      pointerEvents: 'none', zIndex: 3, overflow: 'hidden',
    }}>
      {s.image && (
        <img src={`/images/${s.image}.png`} alt=""
             onError={e => { e.currentTarget.style.display = 'none' }}
             style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }} />
      )}
      {s.label && (
        <span style={{ position: 'relative', color: '#fff', fontWeight: 700, fontSize: 12,
                       textAlign: 'center', textShadow: '0 0 3px #000' }}>{s.label}</span>
      )}
    </div>
  )

  const edgeBand = (edge) => bandRows > 0 && (
    <div style={{ position: 'relative', height: bandRows * CELL_SIZE, width: width * CELL_SIZE + 4 }}>
      {edgeSprites.filter(s => s.edge === edge).map((s, i) =>
        renderSprite(s, `edge-${edge}-${i}`, 2 + s.coords[0].x * CELL_SIZE,
                     edge === 'top' ? (bandRows - (s.h ?? 1)) * CELL_SIZE : 0))}
    </div>
  )

  // A figure that is mid-slide is drawn by the playback overlay, not its cell.
  const hiddenIds = playback?.hiddenFigureIds

  // Render rows bottom-to-top (y=0 at bottom)
  const rows = []
  for (let y = height - 1; y >= 0; y--) {
    const rowCells = []
    for (let x = 0; x < width; x++) {
      const key = `${x},${y}`
      const cellData = cells[y][x]
      const isValid = validCoords.has(key)
      const specialColor = groundColors[key]
      const zoneColor = zoneColors[key]
      const icons = cellIcons[key]
      const moveCostInfo = movePaths?.[key]

      rowCells.push(
        <Cell
          key={key}
          x={x}
          y={y}
          figures={hiddenIds?.size ? cellData.figures.filter(f => !hiddenIds.has(f.id)) : cellData.figures}
          isValid={isValid}
          pendingType={pendingType}
          specialColor={specialColor}
          cellSize={CELL_SIZE}
          moveCostInfo={moveCostInfo}
          onClick={() => onCellClick(x, y)}
          onMouseDown={() => onCellMouseDown?.(x, y)}
          onMouseUp={() => onCellMouseUp?.(x, y)}
          isCursor={cursorPos != null && cursorPos.x === x && cursorPos.y === y}
          attackHeroName={heroAttackMap?.[`${x},${y}`]}
          onCellAttack={() => onCellAttack?.(x, y)}
          moveHeroName={heroMoveMap?.[`${x},${y}`]}
          onCellMove={() => onCellMove?.(x, y)}
          zoneColor={zoneColor}
          icons={icons}
          figureNotes={figureNotes}
          seat={seat}
          tips={cellTips[key]}
        />
      )
    }
    rows.push(
      <div key={y} style={{ display: 'flex' }}>
        {rowCells}
      </div>
    )
  }

  return (
    <div style={{
      display: 'inline-block',
      zoom: viewWindow ? 1 : Math.min(1, ROWS_AT_FULL_SIZE / height),
      padding: `${margin.top * CELL_SIZE}px ${margin.right * CELL_SIZE}px ${margin.bottom * CELL_SIZE}px ${margin.left * CELL_SIZE}px`,
    }}>
    {edgeBand('top')}
    <div ref={scrollRef} style={viewWindow
      ? { display: 'inline-block', maxHeight: viewWindow.rows * CELL_SIZE + 4, overflowY: 'auto', overflowX: 'hidden' }
      : undefined}>
    <div style={{ border: '2px solid #444', display: 'inline-block', position: 'relative', verticalAlign: 'top' }}>
      {rows}
      <BoardOverlay highlights={cell_highlights} width={width} height={height} cellSize={CELL_SIZE} />
      {boardSprites.map((s, i) => {
        const { x, y } = s.coords[0]
        return renderSprite(s, `sprite-${i}`, x * CELL_SIZE, (height - y - (s.h ?? 1)) * CELL_SIZE)
      })}
      {playback?.step && (
        <PlaybackOverlay
          key={playback.index}
          step={playback.step}
          width={width}
          height={height}
          cellSize={CELL_SIZE}
          onSkip={playback.skip}
          pace={playback.pace}
          seat={seat}
        />
      )}
    </div>
    </div>
    {edgeBand('bottom')}
    </div>
  )
}
