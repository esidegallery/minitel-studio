// Straight lines for the brushes, at whatever resolution the brush paints: mosaic pixels
// (80 x 72) for the Mosaic brush, cells (40 x 24) for the Character brush.

// Every point of the Bresenham line from (x0, y0) to (x1, y1), both ends included, in order.
// Consecutive points touch (8-connected), so a stroke drawn through them has no gaps.
export function linePoints(x0, y0, x1, y1) {
  const points = [];
  const dx = Math.abs(x1 - x0);
  const dy = -Math.abs(y1 - y0);
  const sx = x0 < x1 ? 1 : -1;
  const sy = y0 < y1 ? 1 : -1;
  let err = dx + dy;
  let x = x0;
  let y = y0;
  for (;;) {
    points.push([x, y]);
    if (x === x1 && y === y1) return points;
    const e2 = 2 * err;
    if (e2 >= dy) { err += dy; x += sx; }
    if (e2 <= dx) { err += dx; y += sy; }
  }
}

// Shift-drag: the first movement away from the anchor decides the axis ("h" or "v"; a tie is
// horizontal). Returns null while the pointer has not left the anchor.
export function chooseAxis(anchor, point) {
  const dx = Math.abs(point[0] - anchor[0]);
  const dy = Math.abs(point[1] - anchor[1]);
  if (dx === 0 && dy === 0) return null;
  return dx >= dy ? "h" : "v";
}

// The point on the anchor's row (axis "h") or column (axis "v") nearest to `point`.
export function lockToAxis(anchor, point, axis) {
  if (axis === "h") return [point[0], anchor[1]];
  if (axis === "v") return [anchor[0], point[1]];
  return point;
}
