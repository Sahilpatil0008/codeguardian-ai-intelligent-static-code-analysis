import React, { useEffect, useRef, useState } from 'react'
import { useMediaQuery } from '../../state/useMediaQuery.js'
import './BlackHoleBackground.css'

/**
 * Original WebGL/GLSL black-hole / accretion-disk backdrop, built from
 * scratch for this component - not a port of any existing shadertoy/site
 * shader. Deliberately dim: this is atmosphere behind a login form, not a
 * hero visual, so the fragment shader's own output is multiplied down
 * (see DIM_FACTOR) on top of whatever CSS opacity the caller applies.
 *
 * Perf/accessibility safeguards are NOT optional extras bolted on after -
 * they gate whether a GL context is ever created at all:
 *   - prefers-reduced-motion (checked BEFORE touching WebGL, live-updated
 *     via a MediaQueryList listener) -> static CSS gradient, no canvas.
 *   - devicePixelRatio capped (MAX_DPR) and the internal render buffer is
 *     ALSO scaled down from that (RENDER_SCALE) - a visually dim, blurry-
 *     at-the-pixel-level background never needs native-resolution AA, so
 *     the canvas renders small and is upscaled by the browser via its own
 *     CSS box (width/height: 100%), which is essentially free compared to
 *     shading every physical pixel at full DPR.
 *   - paused via the Page Visibility API: no rAF loop runs at all while
 *     the tab is hidden, not just a no-op frame being skipped.
 *   - mounts AFTER paint: the surrounding page (logo, form, Continue
 *     button) is already interactive from React's normal render; GL
 *     context creation and the first compiled draw are pushed one more
 *     rAF tick further out specifically so they can never be on the
 *     critical path for the form becoming interactive.
 */

const MAX_DPR = 1.5
const RENDER_SCALE = 0.55   // internal buffer vs. the (already DPR-capped) CSS size
const DIM_FACTOR = 0.34     // overall brightness multiplier - keep it atmosphere, not a hero visual

const VERT_SRC = `
attribute vec2 a_pos;
void main() {
  gl_Position = vec4(a_pos, 0.0, 1.0);
}
`

// Hand-written value noise (no textures, no external permutation tables) -
// cheap enough for a handful of octaves per pixel on integrated GPUs.
const FRAG_SRC = `
precision mediump float;
uniform vec2 u_resolution;
uniform float u_time;
uniform float u_dim;

float hash(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float noise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  float a = hash(i);
  float b = hash(i + vec2(1.0, 0.0));
  float c = hash(i + vec2(0.0, 1.0));
  float d = hash(i + vec2(1.0, 1.0));
  vec2 u = f * f * (3.0 - 2.0 * f);
  return mix(a, b, u.x) + (c - a) * u.y * (1.0 - u.x) + (d - b) * u.x * u.y;
}

float fbm(vec2 p) {
  float v = 0.0;
  float amp = 0.55;
  for (int i = 0; i < 4; i++) {
    v += amp * noise(p);
    p *= 2.02;
    amp *= 0.52;
  }
  return v;
}

void main() {
  vec2 uv = (gl_FragCoord.xy - 0.5 * u_resolution) / min(u_resolution.x, u_resolution.y);

  float r = length(uv);
  float ang = atan(uv.y, uv.x);

  // --- gravitational lensing, approximated: bend the sampled radius near
  // the shadow so disk material and background starlight both appear
  // pulled/stretched around a dark core, brightening into a thin ring at
  // the shadow's edge - not a physically-integrated geodesic, a cheap
  // stand-in for the LOOK of one.
  float shadowR = 0.17;
  float lens = shadowR * shadowR / max(r, shadowR * 0.6);
  float bentR = r + 0.085 * exp(-r * 7.0) + lens * 0.12;

  // --- swirling accretion disk: turbulent flow via fbm, sheared by angle
  // and advected over time so the whole disk appears to rotate.
  float spin = ang + u_time * 0.085 - bentR * 2.6;
  vec2 flowCoord = vec2(cos(spin), sin(spin)) * (bentR * 9.0) + vec2(u_time * 0.04, -u_time * 0.03);
  float turbulence = fbm(flowCoord);

  float diskBand = smoothstep(shadowR, shadowR + 0.05, bentR) *
                   (1.0 - smoothstep(0.46, 0.78, bentR));
  float disk = diskBand * (0.35 + 0.65 * turbulence);

  // --- event horizon: hard dark core, soft falloff into the disk.
  float core = 1.0 - smoothstep(shadowR * 0.72, shadowR, r);

  // --- thin bright lensing ring right at the shadow's edge.
  float ring = exp(-pow((r - shadowR) * 26.0, 2.0)) * 0.9;

  // --- sparse, dim background starfield (static speckle, no twinkle
  // loop - a per-pixel hash is already "free" relative to the fbm above).
  float starField = step(0.9975, hash(floor(uv * u_resolution * 0.4)));
  float stars = starField * (0.25 + 0.25 * hash(uv * 7.0));

  vec3 hot = vec3(1.0, 0.62, 0.28);     // inner disk: warm amber
  vec3 cool = vec3(0.14, 0.78, 0.82);   // outer disk: brand teal/cyan
  vec3 diskColor = mix(hot, cool, smoothstep(shadowR, 0.6, bentR));

  vec3 color = diskColor * disk;
  color += vec3(0.95, 0.85, 0.65) * ring;
  color += vec3(0.5, 0.75, 0.85) * stars;
  color *= (1.0 - core);

  color *= u_dim;

  gl_FragColor = vec4(color, 1.0);
}
`

function compileShader(gl, type, source) {
  const shader = gl.createShader(type)
  gl.shaderSource(shader, source)
  gl.compileShader(shader)
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    gl.deleteShader(shader)
    return null
  }
  return shader
}

function createProgram(gl) {
  const vs = compileShader(gl, gl.VERTEX_SHADER, VERT_SRC)
  const fs = compileShader(gl, gl.FRAGMENT_SHADER, FRAG_SRC)
  if (!vs || !fs) return null
  const program = gl.createProgram()
  gl.attachShader(program, vs)
  gl.attachShader(program, fs)
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null
  return program
}

/** True the moment any of this fails - caller renders the static fallback
 * instead, same code path as prefers-reduced-motion. */
function startRenderer(canvas) {
  const gl = canvas.getContext('webgl') || canvas.getContext('experimental-webgl')
  if (!gl) return null

  const program = createProgram(gl)
  if (!program) return null

  const posLoc = gl.getAttribLocation(program, 'a_pos')
  const buf = gl.createBuffer()
  gl.bindBuffer(gl.ARRAY_BUFFER, buf)
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW)

  const uRes = gl.getUniformLocation(program, 'u_resolution')
  const uTime = gl.getUniformLocation(program, 'u_time')
  const uDim = gl.getUniformLocation(program, 'u_dim')

  let rafId = null
  let visible = !document.hidden
  const start = performance.now()
  const frameTimes = []

  function resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, MAX_DPR)
    const cssW = canvas.clientWidth || window.innerWidth
    const cssH = canvas.clientHeight || window.innerHeight
    const w = Math.max(1, Math.floor(cssW * dpr * RENDER_SCALE))
    const h = Math.max(1, Math.floor(cssH * dpr * RENDER_SCALE))
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w
      canvas.height = h
      gl.viewport(0, 0, w, h)
    }
  }

  let lastFrameAt = null

  function frame(now) {
    if (!visible) return
    resize()
    gl.useProgram(program)
    gl.enableVertexAttribArray(posLoc)
    gl.bindBuffer(gl.ARRAY_BUFFER, buf)
    gl.vertexAttribPointer(posLoc, 2, gl.FLOAT, false, 0, 0)
    gl.uniform2f(uRes, canvas.width, canvas.height)
    gl.uniform1f(uTime, (now - start) / 1000)
    gl.uniform1f(uDim, DIM_FACTOR)
    gl.drawArrays(gl.TRIANGLES, 0, 3)
    // Inter-frame delta (time between successive rAF callbacks), NOT
    // performance.now() around drawArrays() - a WebGL draw call returns to
    // JS as soon as the command is QUEUED, not once the GPU has actually
    // rendered it, so timing just the call itself reads as ~0ms regardless
    // of real GPU cost (confirmed empirically: the first version of this
    // measured ~0.02ms/frame, which is submission time, not render time).
    // rAF is scheduled relative to the display's actual refresh, so if the
    // GPU can't keep up with this shader, the browser naturally delivers
    // callbacks slower than vsync - THIS delta is what would show it.
    if (lastFrameAt !== null) {
      frameTimes.push(now - lastFrameAt)
      if (frameTimes.length > 180) frameTimes.shift()
    }
    lastFrameAt = now
    rafId = requestAnimationFrame(frame)
  }

  function onVisibility() {
    visible = !document.hidden
    if (visible && rafId === null) {
      rafId = requestAnimationFrame(frame)
    } else if (!visible && rafId !== null) {
      cancelAnimationFrame(rafId)
      rafId = null
    }
  }

  document.addEventListener('visibilitychange', onVisibility)
  rafId = requestAnimationFrame(frame)

  return {
    getFrameStats() {
      if (!frameTimes.length) return null
      const avg = frameTimes.reduce((a, b) => a + b, 0) / frameTimes.length
      const max = Math.max(...frameTimes)
      return {
        avgFrameMs: avg, maxFrameMs: max, samples: frameTimes.length,
        canvasW: canvas.width, canvasH: canvas.height,
      }
    },
    stop() {
      if (rafId !== null) cancelAnimationFrame(rafId)
      document.removeEventListener('visibilitychange', onVisibility)
      gl.deleteProgram(program)
      gl.deleteBuffer(buf)
    },
  }
}

export default function BlackHoleBackground({ className }) {
  const canvasRef = useRef(null)
  const rendererRef = useRef(null)
  // Same hook useTheme/other responsive bits in this app already use -
  // live-updates if the OS setting changes while the page is open, no
  // separate matchMedia plumbing duplicated here.
  const reducedMotion = useMediaQuery('(prefers-reduced-motion: reduce)')
  const [glFailed, setGlFailed] = useState(false)

  useEffect(() => {
    if (reducedMotion || !canvasRef.current) return
    // One more tick past mount/paint: the form above this background is
    // already interactive from React's own render; GL setup starts here,
    // deliberately after, never gating the page's first interactive frame.
    const id = requestAnimationFrame(() => {
      const renderer = startRenderer(canvasRef.current)
      if (!renderer) {
        setGlFailed(true)
        return
      }
      rendererRef.current = renderer
      window.__cgBlackHoleStats = () => renderer.getFrameStats()
    })
    return () => {
      cancelAnimationFrame(id)
      rendererRef.current?.stop()
      rendererRef.current = null
      delete window.__cgBlackHoleStats
    }
  }, [reducedMotion])

  const showStatic = reducedMotion || glFailed
  return (
    <div className={`cg-bh-root ${className || ''}`} aria-hidden="true">
      {showStatic
        ? <div className="cg-bh-static" />
        : <canvas ref={canvasRef} className="cg-bh-canvas" data-testid="bh-canvas" />}
    </div>
  )
}
