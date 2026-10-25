# Axora intro: reference for the start-up screen

© 2026 Thant Thu Aung (Teddy). Axora brand. All rights reserved.

`axora-intro.html` is the exact animation the start-up screen must match. Open it in any browser.

- It has the same shapes, timing and motion as the original Axora Emergence concept, in **Navy**: a blackish-navy background and a silver-blue crystal, using the app's blues. There is no purple.
- At the end, the logo blurs away and **the Counter fades up**. There is no "ready" card. `counter.png` is only a stand-in for the real window.
- The bar at the bottom (replay, timeline) is only for viewing.
- Clicking the animation skips to the end, which is what the app should do too.

`frames/` holds key moments rendered at 1366 × 690 (the app's smallest window). Use them as visual targets. `overview.png` shows all of them on one sheet.

## Timeline (8.8 s, one value `t` in seconds drives everything)

| Phase | Time | What happens |
|---|---|---|
| 01 Gather | 0–2.0 s | 220 particles fade in, swirling on a flattened spiral with short trails. Three tilted orbit rings fade in from 0.5 s. |
| 02 Form | 2.0–3.8 s | Particles collapse to the centre (1.5–3.5 s). The crystal A turns in from rotateY −60°: the left and right strokes slide together and the bridge rises. A beam sweeps across (2.6–3.9 s) with a soft flash at 3.5 s. Rings fade out by 4.1 s. |
| 03 Emerge | 3.8–6.8 s | "AXORA" un-blurs (15 px → 0) while its letter-spacing tightens 25 → 13 px (3.5–5.0 s). The tagline "Beyond the ordinary." rises in (4.7–5.7 s). Faint dust twinkles. |
| 04 Arrive | 6.8–8.8 s | The logo group and corner labels blur out and fade, the logo scaling to 1.15 (6.86–7.74 s). The Counter fades in, rising 15 px (7.48–8.8 s). |

Keyframe percentages in the HTML are percentages of 8.8 s, interpolated linearly between keyframes.
`smooth(x)` is smoothstep, clamped to 0–1.

## Porting notes for Qt (QPainter)

- **All colours are in one place.**
  - Canvas and crystal colours are in `THEME` in the script.
  - Page colours are the CSS variables in `:root`.
- **Canvas → QPainter.** `draw()` ports line for line. The `'lighter'` blend is `QPainter.CompositionMode_Plus`.
- **Particle centre** is `(w/2, h/2 − 55)`. Scale is `min(w/800, h/570, 1.25)`.
- **Crystal A.** It is 3 groups (left wing, right wing, bridge) of 3 paths each, in a 200 × 200 viewBox drawn at 178 × 178 px.
  - The gradients use object-bounding-box units, so use `QGradient.ObjectMode` with the stops from `THEME.crystal`.
  - Each group transforms about the centre of its own bounding box (`transform-box: fill-box`).
- **3D turn.** The whole sculpture uses `rotateY`/`rotateX` with an 800 px perspective. Use `QTransform.rotate(angle, Qt.YAxis, 800)` and `QTransform.rotate(angle, Qt.XAxis, 800)`.
- **Blur** (word 15 px; logo group 14 px at the end). Render the layer to an image, then blur it with a scaled-down/scaled-up pass or `QGraphicsBlurEffect`.
- **Glows:**
  - The A's drop shadow is 0 18 24 in `--shadow`.
  - The floor is a blurred ellipse.
  - The flash and nebula are radial gradients.
  - The beam is a 1 px vertical gradient line with a soft glow, rotated 20°.
- **Fonts:** Arial for the word, and a monospace font for the 9 px corner labels.
- **End.** Fade the real main window in over the intro with the `counter` keyframes. Don't use the stand-in image.
