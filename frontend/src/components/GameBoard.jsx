import Cell from './Cell.jsx'

const CELL_SIZE = 60

// Figure-type colours (fallback when figure has no cell_color)
const TYPE_COLORS = {
  hero: '#1a4a7a',
  boss: '#7a1a1a',
  minion: '#4a1a7a',
  obstacle: '#555',
  marker: 'transparent',
}

// Compute the next position along the blizzard's fixed track (matches Python logic)
function blizzardNextPos(x, y) {
  if (y === 2 && x !== 2) return { x: x - 1, y }  // left along bottom
  if (y !== 8 && x === 2) return { x, y: y + 1 }  // up along left
  if (y === 8 && x !== 8) return { x: x + 1, y }  // right along top
  if (y !== 2 && x === 8) return { x, y: y - 1 }  // down along right
  return null
}

export default function GameBoard({ mapData, validCoords, pendingType, onCellClick, onCellMouseDown, onCellMouseUp, cursorPos, heroAttackMap, onCellAttack, heroMoveMap, onCellMove, movePaths }) {
  const { width, height, cells, special_tiles = {} } = mapData

  // Locate the Blizzard figure and compute its danger zones
  let blizzardPos = null
  for (let y = 0; y < height && !blizzardPos; y++) {
    for (let x = 0; x < width && !blizzardPos; x++) {
      if (cells[y][x].figures.some(f => f.name === 'Blizzard')) {
        blizzardPos = { x, y }
      }
    }
  }

  const blizzardHitArea = new Set()
  const blizzardNextMoves = []
  if (blizzardPos) {
    const { x: bx, y: by } = blizzardPos
    for (let dy = -2; dy <= 2; dy++) {
      for (let dx = -2; dx <= 2; dx++) {
        if (dx === 0 && dy === 0) continue
        if (Math.abs(dx) === 2 && Math.abs(dy) === 2) continue // D&D: diagonal corners cost 3
        const nx = bx + dx, ny = by + dy
        if (nx >= 0 && nx < width && ny >= 0 && ny < height)
          blizzardHitArea.add(`${nx},${ny}`)
      }
    }
    let cx = bx, cy = by
    for (let i = 0; i < 2; i++) {
      const next = blizzardNextPos(cx, cy)
      if (next) { blizzardNextMoves.push(`${next.x},${next.y}`); cx = next.x; cy = next.y }
    }
  }

  // Build special-tile lookup: "x,y" -> color
  const specialTileColors = {}
  for (const tile of Object.values(special_tiles)) {
    for (const coord of tile.coords) {
      specialTileColors[`${coord.x},${coord.y}`] = tile.color
    }
  }

  // Render rows bottom-to-top (y=0 at bottom)
  const rows = []
  for (let y = height - 1; y >= 0; y--) {
    const rowCells = []
    for (let x = 0; x < width; x++) {
      const key = `${x},${y}`
      const cellData = cells[y][x]
      const isValid = validCoords.has(key)
      const specialColor = specialTileColors[key]
      const blizzardHit = blizzardHitArea.has(key)
      const blizzardNextIndex = blizzardNextMoves.indexOf(key) >= 0 ? blizzardNextMoves.indexOf(key) : null
      const moveCostInfo = movePaths?.[key]

      rowCells.push(
        <Cell
          key={key}
          x={x}
          y={y}
          figures={cellData.figures}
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
          blizzardHit={blizzardHit}
          blizzardNextIndex={blizzardNextIndex}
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
    <div style={{ border: '2px solid #444', display: 'inline-block' }}>
      {rows}
    </div>
  )
}
