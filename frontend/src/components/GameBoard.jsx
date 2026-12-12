import Cell from './Cell.jsx'
import { PlaybackOverlay } from '../playback.jsx'

const CELL_SIZE = 60

// Figure-type colours (fallback when figure has no cell_color)
const TYPE_COLORS = {
  hero: '#1a4a7a',
  boss: '#7a1a1a',
  minion: '#4a1a7a',
  obstacle: '#555',
  marker: 'transparent',
}

export default function GameBoard({ mapData, validCoords, pendingType, onCellClick, onCellMouseDown, onCellMouseUp, cursorPos, heroAttackMap, onCellAttack, heroMoveMap, onCellMove, movePaths, playback }) {
  const { width, height, cells, cell_highlights = [] } = mapData

  // Cell highlights are computed encounter-side and cover everything from
  // static terrain coloring to a moving hazard's danger zone and next-move
  // preview. "ground" replaces a cell's base color; "zone" tints it with a
  // translucent overlay; "icon" overlays a fading preview image.
  const groundColors = {}
  const zoneColors = {}
  const cellIcons = {}
  for (const highlight of cell_highlights) {
    for (const coord of highlight.coords) {
      const key = `${coord.x},${coord.y}`
      if (highlight.kind === 'ground') {
        groundColors[key] = highlight.color
      } else if (highlight.kind === 'zone') {
        zoneColors[key] = highlight.color
      } else if (highlight.kind === 'icon') {
        (cellIcons[key] ??= []).push({ image: highlight.image, opacity: highlight.opacity })
      }
    }
  }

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
    <div style={{ border: '2px solid #444', display: 'inline-block', position: 'relative' }}>
      {rows}
      {playback?.step && (
        <PlaybackOverlay
          key={playback.index}
          step={playback.step}
          width={width}
          height={height}
          cellSize={CELL_SIZE}
          onSkip={playback.skip}
          pace={playback.pace}
        />
      )}
    </div>
  )
}
