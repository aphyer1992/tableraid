// Rings and arrows drawn over the squares but under the tokens, from an encounter's 'ring' and
// 'arrow' cell highlights (encounters/encounter_base.py). Made for areas that overlap, such as
// Darkstar's Event Horizons: each keeps its own colour and outline, tints add up, and a square
// inside two or more solid rings says how many.

const key = (c) => `${c.x},${c.y}`

// Outline of a set of squares as closed loops of grid corners, squares on the right-hand side.
// Corners are in cells from the board's top-left.
function outline(coords, height) {
  const inside = new Set(coords.map(key))
  const next = new Map() // corner -> corners it leads to
  const edge = (x1, y1, x2, y2) => {
    const from = `${x1},${y1}`
    if (!next.has(from)) next.set(from, [])
    next.get(from).push([x2, y2])
  }
  for (const { x, y } of coords) {
    const top = height - 1 - y
    if (!inside.has(`${x},${y + 1}`)) edge(x, top, x + 1, top)
    if (!inside.has(`${x + 1},${y}`)) edge(x + 1, top, x + 1, top + 1)
    if (!inside.has(`${x},${y - 1}`)) edge(x + 1, top + 1, x, top + 1)
    if (!inside.has(`${x - 1},${y}`)) edge(x, top + 1, x, top)
  }
  const loops = []
  for (const [start, ends] of next) {
    while (ends.length) {
      const loop = [start.split(',').map(Number)]
      let at = ends.pop()
      while (at.join() !== start) {
        loop.push(at)
        at = next.get(at.join()).pop()
      }
      loops.push(loop)
    }
  }
  return loops
}

// The loops as an SVG path, pulled `inset` pixels inwards so that rings sharing an edge sit side by side
function ringPath(loops, cellSize, inset) {
  return loops.map(loop => {
    const direction = (a, b) => [Math.sign(b[0] - a[0]), Math.sign(b[1] - a[1])]
    const corners = loop.map((p, i) => {
      const [ax, ay] = direction(loop.at(i - 1), p)
      const [bx, by] = direction(p, loop[(i + 1) % loop.length])
      // Inwards is to the right of each edge. On a straight run both edges say the same thing.
      const straight = ax === bx && ay === by
      const nx = straight ? -ay : -ay - by
      const ny = straight ? ax : ax + bx
      return `${p[0] * cellSize + nx * inset} ${p[1] * cellSize + ny * inset}`
    })
    return `M ${corners.join(' L ')} Z`
  }).join(' ')
}

export default function BoardOverlay({ highlights, width, height, cellSize }) {
  const rings = highlights.filter(h => h.kind === 'ring' && h.coords.length)
  const arrows = highlights.filter(h => h.kind === 'arrow' && h.coords.length > 1)
  if (!rings.length && !arrows.length) return null

  const center = ({ x, y }) => [(x + 0.5) * cellSize, (height - y - 0.5) * cellSize]
  const covered = {} // square -> number of solid rings over it
  for (const ring of rings) {
    if (!ring.dashed) for (const c of ring.coords) covered[key(c)] = (covered[key(c)] ?? 0) + 1
  }
  const layer = (zIndex) => ({ position: 'absolute', left: 0, top: 0, pointerEvents: 'none', zIndex })
  const size = { width: width * cellSize, height: height * cellSize }

  return (
    <>
      <svg {...size} style={layer(1)}>
        {rings.map((ring, i) => (
          <path key={i} d={ringPath(outline(ring.coords, height), cellSize, 2.5 + (i % 5) * 4)}
            fill={ring.color} fillOpacity={ring.dashed ? 0.07 : 0.17} fillRule="evenodd"
            stroke={ring.color} strokeWidth={3} strokeLinejoin="round" strokeDasharray={ring.dashed ? '7 6' : undefined} />
        ))}
      </svg>
      <svg {...size} style={layer(4)}>
        {arrows.map((arrow, i) => <Arrow key={i} arrow={arrow} points={arrow.coords.map(center)} cellSize={cellSize} />)}
        {rings.map((ring, i) => ring.label && <RingLabel key={i} ring={ring} rings={rings.slice(0, i)} height={height} cellSize={cellSize} />)}
        {Object.entries(covered).filter(([, n]) => n > 1).map(([square, n]) => {
          const [x, y] = square.split(',').map(Number)
          return (
            <text key={square} x={(x + 1) * cellSize - 5} y={(height - y) * cellSize - 24} textAnchor="end" fontSize={12} fontWeight={800}
              fill="#fff" stroke="#000" strokeWidth={3} paintOrder="stroke">×{n}</text>
          )
        })}
      </svg>
    </>
  )
}

// On the ring's top edge, further along if another ring's label is already there
function RingLabel({ ring, rings, height, cellSize }) {
  const place = (r) => {
    const y = Math.max(...r.coords.map(c => c.y))
    return { x: Math.min(...r.coords.filter(c => c.y === y).map(c => c.x)), y }
  }
  const { x, y } = place(ring)
  const taken = rings.filter(r => r.label && key(place(r)) === key({ x, y })).length
  const left = x * cellSize + 4 + taken * 26
  const top = (height - 1 - y) * cellSize - 6
  return (
    <g>
      <rect x={left} y={Math.max(0, top)} width={23} height={14} rx={7} fill={ring.color} />
      <text x={left + 11.5} y={Math.max(0, top) + 11} textAnchor="middle" fontSize={11} fontWeight={800} fill="#111">{ring.label}</text>
    </g>
  )
}

function Arrow({ arrow, points, cellSize }) {
  // Start at the edge of the token, not under it
  const [[x0, y0], [x1, y1]] = points
  const first = Math.hypot(x1 - x0, y1 - y0)
  const skip = cellSize * 0.42 / first
  const line = [[x0 + (x1 - x0) * skip, y0 + (y1 - y0) * skip], ...points.slice(1)]
  const [ex, ey] = points.at(-1)
  const [px, py] = points.at(-2)
  const angle = Math.atan2(ey - py, ex - px)
  const wing = (turn) => `${ex - 13 * Math.cos(angle + turn)} ${ey - 13 * Math.sin(angle + turn)}`
  const d = `M ${line.map(p => p.join(' ')).join(' L ')} M ${wing(0.55)} L ${ex} ${ey} L ${wing(-0.55)}`
  return (
    <g fill="none" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} stroke="#000" strokeOpacity={0.6} strokeWidth={7} />
      <path d={d} stroke={arrow.color} strokeWidth={3} />
      {arrow.uncertain && (
        <text x={ex + 16} y={ey + 6} fontSize={18} fontWeight={800} fill={arrow.color} stroke="#000" strokeWidth={3} paintOrder="stroke">?</text>
      )}
    </g>
  )
}
