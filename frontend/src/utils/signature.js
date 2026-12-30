// Convert screen coordinates to the upright drawing stored on the registration sheet.
export function inkPoint(point, rect, canvas, rotated) {
  const u = (point.clientX - rect.left) / rect.width;
  const v = (point.clientY - rect.top) / rect.height;
  const x = rotated ? v : u;
  const y = rotated ? 1 - u : v;
  return [Math.max(0, Math.min(1, x)) * canvas.width, Math.max(0, Math.min(1, y)) * canvas.height];
}

// Scale about the centre, preserving the original proportions and the size
// before a temporary shrink. Use the actual ink bounds, not the blank margins.
export function fitInk(strokes, canvas, width, height, inkScale) {
  const target = Math.min(width, height);
  if (!strokes.length) return target;
  let spanX = 0;
  let spanY = 0;
  for (const line of strokes) {
    for (const [x, y] of line) {
      spanX = Math.max(spanX, Math.abs(2 * x - canvas.width));
      spanY = Math.max(spanY, Math.abs(2 * y - canvas.height));
    }
  }
  let ratio = target / inkScale;
  if (spanX) ratio = Math.min(ratio, width / spanX);
  if (spanY) ratio = Math.min(ratio, height / spanY);
  for (const line of strokes) {
    for (const point of line) {
      point[0] = (point[0] - canvas.width / 2) * ratio + width / 2;
      point[1] = (point[1] - canvas.height / 2) * ratio + height / 2;
    }
  }
  return inkScale * ratio;
}
