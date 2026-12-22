// Looking around in a panorama: where the eye points (pure), and the one shader that draws it.
// Angles are in degrees. `fov` is the height of the view; its width follows the shape of the screen.
export const START = Object.freeze({ yaw: 0, pitch: 0, fov: 70 })
const MIN_FOV = 25
const MAX_FOV = 100
const clamp = (value, low, high) => Math.min(high, Math.max(low, value))

export function aim(look, yaw, pitch) {
  return { ...look, yaw: ((yaw + 180) % 360 + 360) % 360 - 180, pitch: clamp(pitch, -90, 90) }
}

/** The place follows the hand: a drag to the left shows what is on the right. */
export function drag(look, dx, dy, height) {
  const perPixel = look.fov / Math.max(1, height)
  return aim(look, look.yaw - dx * perPixel, look.pitch + dy * perPixel)
}

export const zoom = (look, factor) => ({ ...look, fov: clamp(look.fov * factor, MIN_FOV, MAX_FOV) })

/** The view after a key, or null for a key that does nothing here. */
export function press(look, key) {
  const step = look.fov / 6
  switch (key) {
    case 'ArrowLeft': return aim(look, look.yaw - step, look.pitch)
    case 'ArrowRight': return aim(look, look.yaw + step, look.pitch)
    case 'ArrowUp': return aim(look, look.yaw, look.pitch + step)
    case 'ArrowDown': return aim(look, look.yaw, look.pitch - step)
    case '+': case '=': return zoom(look, 0.85)
    case '-': return zoom(look, 1 / 0.85)
    default: return null
  }
}

const VERTEX = `#version 300 es
out vec2 spot;
void main() {
  vec2 corner = vec2(gl_VertexID == 1 ? 3. : -1., gl_VertexID == 2 ? 3. : -1.);
  spot = corner;
  gl_Position = vec4(corner, 0., 1.);
}`

// The centre of the picture is straight ahead. No mipmaps: they would draw a line where the ends meet.
const FRAGMENT = `#version 300 es
precision highp float;
in vec2 spot;
uniform vec2 reach;
uniform vec2 look;
uniform sampler2D panorama;
out vec4 colour;
void main() {
  vec3 ray = normalize(vec3(spot * reach, 1.));
  float up = sin(look.y), level = cos(look.y);
  ray = vec3(ray.x, ray.y * level + ray.z * up, ray.z * level - ray.y * up);
  float across = (atan(ray.x, ray.z) + look.x) / 6.28318530718 + .5;
  float down = .5 - asin(clamp(ray.y, -1., 1.)) / 3.14159265359;
  colour = vec4(textureLod(panorama, vec2(across, down), 0.).rgb, 1.);
}`

/** A drawing surface for one canvas, or null where WebGL 2 is not available. */
export function createSphere(canvas) {
  const gl = canvas.getContext('webgl2', { alpha: false, antialias: false, depth: false })
  if (!gl) return null
  const program = gl.createProgram()
  for (const [kind, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
    const shader = gl.createShader(kind)
    gl.shaderSource(shader, source)
    gl.compileShader(shader)
    gl.attachShader(program, shader)
    gl.deleteShader(shader)
  }
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) { gl.deleteProgram(program); return null }
  const points = gl.createVertexArray()
  const texture = gl.createTexture()
  const reach = gl.getUniformLocation(program, 'reach')
  const look = gl.getUniformLocation(program, 'look')
  let shown = false
  return {
    show(image) {
      gl.bindTexture(gl.TEXTURE_2D, texture)
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT)
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR)
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR)
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, image)
      shown = true
    },
    draw({ yaw, pitch, fov }) {
      if (!shown) return
      const tall = Math.tan(fov * Math.PI / 360)
      gl.viewport(0, 0, canvas.width, canvas.height)
      gl.useProgram(program)
      gl.bindVertexArray(points)
      gl.bindTexture(gl.TEXTURE_2D, texture)
      gl.uniform2f(reach, tall * canvas.width / canvas.height, tall)
      gl.uniform2f(look, yaw * Math.PI / 180, pitch * Math.PI / 180)
      gl.drawArrays(gl.TRIANGLES, 0, 3)
    },
    dispose() {
      gl.deleteTexture(texture)
      gl.deleteVertexArray(points)
      gl.deleteProgram(program)
    },
  }
}
