// The tracing image: a picture shown over the page to draw over, never part of the page. Pure
// functions (no DOM), so tests/test_designer_js.py can run them under node. editor.js shows the
// image (an object URL, so it never leaves the browser) and clears it on New, Load and reload.

export const TRACE_TYPES = ["image/png", "image/jpeg", "image/gif", "image/webp"];
const TRACE_EXTENSIONS = /\.(png|jpe?g|gif|webp)$/i;
export const BLEND_MODES = ["normal", "multiply", "screen", "overlay", "darken", "lighten", "difference"];

// True if a dropped or picked file is an image we show (by its type, or its name when the
// browser gives no type).
export function isTraceImage(type, name) {
  return TRACE_TYPES.includes(type) || (!type && TRACE_EXTENSIONS.test(name || ""));
}

// Where the image goes in an area of areaW x areaH pixels, centred:
//   "fit": the whole image is visible (letterboxed);
//   "fill": it covers the area, and what overflows is cropped (by the area's box).
// Returns {left, top, width, height} relative to the area's top-left corner.
export function traceGeometry(imageW, imageH, areaW, areaH, mode = "fit") {
  if (!(imageW > 0 && imageH > 0)) return { left: 0, top: 0, width: areaW, height: areaH };
  const sx = areaW / imageW;
  const sy = areaH / imageH;
  const scale = mode === "fill" ? Math.max(sx, sy) : Math.min(sx, sy);
  const width = imageW * scale;
  const height = imageH * scale;
  return { left: (areaW - width) / 2, top: (areaH - height) / 2, width, height };
}
