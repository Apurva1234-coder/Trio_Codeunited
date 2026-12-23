// A small, texture-based 2D fluid solver. Velocities and dye live in floating
// point render targets; pressure projection keeps the flow approximately incompressible.
const vertex = `#version 300 es
precision highp float;
out vec2 vUv;
void main() {
  vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
  vUv = p;
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}`;

const fragment = `#version 300 es
precision highp float;
in vec2 vUv;
out vec4 frag;
uniform sampler2D uA;
uniform sampler2D uB;
uniform sampler2D uC;
uniform vec2 uTexel;
uniform vec2 uPoint;
uniform vec2 uPrevious;
uniform vec2 uForce;
uniform vec3 uColor;
uniform float uDt;
uniform float uTime;
uniform float uAspect;
uniform float uRadius;
uniform vec2 uRipple;
uniform float uRippleAge;
uniform int uPass;

float hash(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f*f*(3.0-2.0*f);
  return mix(mix(hash(i), hash(i+vec2(1,0)), f.x),
             mix(hash(i+vec2(0,1)), hash(i+vec2(1,1)), f.x), f.y);
}
float fbm(vec2 p) {
  float n = 0.0, a = 0.5;
  mat2 turn = mat2(0.8,-0.6,0.6,0.8);
  for (int i=0; i<4; i++) { n += a*noise(p); p = turn*p*2.03 + 7.1; a *= 0.5; }
  return n;
}
float splat(vec2 uv) {
  vec2 scale = vec2(uAspect, 1.0);
  vec2 a = (uv-uPrevious)*scale, b = (uPoint-uPrevious)*scale;
  float h = clamp(dot(a,b)/max(dot(b,b),0.000001),0.0,1.0);
  vec2 d = a-b*h;
  return exp(-dot(d,d)/(uRadius*uRadius));
}
void main() {
  vec2 uv = vUv;
  vec4 a = texture(uA, uv);
  if (uPass == 0) { // Advect velocity and add a slow ambient current.
    vec2 vel = texture(uA, clamp(uv-uDt*a.xy, 0.0, 1.0)).xy;
    vec2 p = uv*vec2(uAspect,1.0)*6.0;
    vec2 current = vec2(sin(p.y+uTime*.16)*cos(p.x*.7),
                       -cos(p.y+uTime*.16)*sin(p.x*.7)*.7/uAspect);
    frag = vec4(vel*exp(-uDt*.42) + current*uDt*.012, 0, 1);
  } else if (uPass == 1) { // Inject momentum, including a small local vortex.
    vec2 d = (uv-uPoint)*vec2(uAspect,1.0);
    float w = splat(uv);
    vec2 swirl = vec2(-d.y, d.x/ uAspect) / max(uRadius, .001);
    frag = vec4(clamp(a.xy + w*(uForce + swirl*.12 + d/max(uRadius,.001)*.06), vec2(-.9), vec2(.9)), 0, 1);
  } else if (uPass == 2) { // Divergence
    float l = texture(uA, uv-vec2(uTexel.x,0)).x;
    float r = texture(uA, uv+vec2(uTexel.x,0)).x;
    float b = texture(uA, uv-vec2(0,uTexel.y)).y;
    float t = texture(uA, uv+vec2(0,uTexel.y)).y;
    frag = vec4((r-l+t-b)*.5,0,0,1);
  } else if (uPass == 3) { // Jacobi pressure iteration
    float l = texture(uA, uv-vec2(uTexel.x,0)).x;
    float r = texture(uA, uv+vec2(uTexel.x,0)).x;
    float b = texture(uA, uv-vec2(0,uTexel.y)).x;
    float t = texture(uA, uv+vec2(0,uTexel.y)).x;
    frag = vec4((l+r+b+t-texture(uB,uv).x)*.25,0,0,1);
  } else if (uPass == 4) { // Subtract pressure gradient
    float l = texture(uB, uv-vec2(uTexel.x,0)).x;
    float r = texture(uB, uv+vec2(uTexel.x,0)).x;
    float b = texture(uB, uv-vec2(0,uTexel.y)).x;
    float t = texture(uB, uv+vec2(0,uTexel.y)).x;
    frag = vec4(a.xy-vec2(r-l,t-b)*.5,0,1);
  } else if (uPass == 5) { // Advect and dissipate dye
    vec2 vel = texture(uB,uv).xy;
    frag = vec4(texture(uA,clamp(uv-uDt*vel,0.0,1.0)).rgb*exp(-uDt*.7),1);
  } else if (uPass == 6) {
    frag = vec4(min(a.rgb + uColor*splat(uv)*.55, vec3(2.0)),1);
  } else { // Shade the advected dye with moving, marbled molten veins.
    vec2 delta = (uv-uRipple)*vec2(uAspect,1.0);
    float dist = length(delta);
    float ringDistance = (dist-uRippleAge*.22)/.035;
    float ring = exp(-ringDistance*ringDistance)*exp(-uRippleAge*1.7);
    vec2 rippleUv = uv + normalize(delta+vec2(.00001))*ring*.018;
    vec2 p = rippleUv*vec2(uAspect,1.0)*2.35;
    float time = uTime*.055;
    vec2 vel = texture(uB,uv).xy;
    vec2 q = vec2(fbm(p+vec2(time*.5,0)),
                  fbm(p+vec2(4.8,2.1)-time*.3));
    vec2 r = vec2(fbm(p+q*2.8+vec2(1.7,9.2)+time*.25+vel*.8),
                  fbm(p+q*2.8+vec2(8.3,2.8)-time*.2));
    float f = fbm(p+3.5*r+q+vel*.5);
    float vein = abs(sin((f*3.8+q.x*1.4+uv.y*.36)*6.2831));
    float ridge = pow(1.0-vein, 12.0);
    float ribbon = pow(1.0-vein, 3.0);
    float pool = smoothstep(.39,.72,f);
    float rightLight = .25 + .75*smoothstep(.08,.9,uv.x);
    vec3 dark = vec3(.038,.025,.025);
    vec3 red = vec3(.52,.055,.025);
    vec3 orange = vec3(1.0,.29,.055);
    vec3 cream = vec3(1.0,.68,.31);
    vec3 col = dark + rightLight*(red*pool*.72 + orange*ribbon*(.18+pool*.52));
    col += cream*ridge*pool*rightLight*.14;
    vec3 dye = texture(uA,uv).rgb;
    col += dye*vec3(.8,.36,.13)*.65;
    col += vec3(1.0,.32,.08)*ring*.22;
    frag = vec4(col,1);
  }
}`;

type Target = { texture: WebGLTexture; framebuffer: WebGLFramebuffer };
type Pair = { read: Target; write: Target; swap: () => void };
export type FluidInput = { x: number; y: number; previousX: number; previousY: number; dx: number; dy: number; tap: boolean };

export function createFluidRenderer(gl: WebGL2RenderingContext) {
  if (!gl.getExtension("EXT_color_buffer_float")) throw new Error("Floating point rendering unavailable");
  const shaders: WebGLShader[] = [];
  const targets: Target[] = [];
  function compile(type: number, source: string) {
    const shader = gl.createShader(type);
    if (!shader) throw new Error("Shader allocation failed");
    shaders.push(shader);
    gl.shaderSource(shader, source); gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error("Shader compilation failed");
    return shader;
  }
  const program = gl.createProgram();
  if (!program) throw new Error("Program allocation failed");
  const vao = gl.createVertexArray();
  let velocity: Pair, dye: Pair, pressure: Pair, divergence: Target;
  let width = 0, height = 0;
  function disposeTargets() {
    for (const t of targets) { gl.deleteTexture(t.texture); gl.deleteFramebuffer(t.framebuffer); }
    targets.length = 0;
  }
  function dispose() {
    disposeTargets(); shaders.forEach(shader => gl.deleteShader(shader));
    gl.deleteVertexArray(vao); gl.deleteProgram(program);
  }
  try {
    gl.attachShader(program, compile(gl.VERTEX_SHADER, vertex));
    gl.attachShader(program, compile(gl.FRAGMENT_SHADER, fragment));
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error("Shader linking failed");
  } catch (error) { dispose(); throw error; }
  const uniforms = Object.fromEntries(
    ["uA","uB","uC","uTexel","uPoint","uPrevious","uForce","uColor","uDt","uTime","uAspect","uRadius","uPass","uRipple","uRippleAge"]
      .map(name => [name, gl.getUniformLocation(program, name)])
  );
  function target(): Target {
    const texture = gl.createTexture(), framebuffer = gl.createFramebuffer();
    if (!texture || !framebuffer) throw new Error("Fluid buffer allocation failed");
    const t = { texture, framebuffer }; targets.push(t);
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, width, height, 0, gl.RGBA, gl.HALF_FLOAT, null);
    gl.bindFramebuffer(gl.FRAMEBUFFER, framebuffer);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
    if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE) throw new Error("Fluid buffer unsupported");
    gl.clearColor(0,0,0,0); gl.clear(gl.COLOR_BUFFER_BIT);
    return t;
  }
  function pair(): Pair {
    const p = { read: target(), write: target(), swap: () => { const tmp = p.read; p.read = p.write; p.write = tmp; } };
    return p;
  }
  function resize(aspect: number) {
    const w = Math.max(48, Math.round(aspect >= 1 ? 160 : 160*aspect));
    const h = Math.max(48, Math.round(aspect >= 1 ? 160/aspect : 160));
    if (w === width && h === height) return;
    disposeTargets(); width = w; height = h;
    try { velocity = pair(); dye = pair(); pressure = pair(); divergence = target(); }
    catch (error) { disposeTargets(); throw error; }
  }
  function draw(pass: number, output: Target | null, a: Target, b: Target = a, c: Target = b) {
    gl.bindFramebuffer(gl.FRAMEBUFFER, output?.framebuffer ?? null);
    gl.viewport(0,0,output ? width : gl.canvas.width,output ? height : gl.canvas.height);
    [a,b,c].forEach((t, index) => {
      gl.activeTexture(gl.TEXTURE0+index); gl.bindTexture(gl.TEXTURE_2D,t.texture);
    });
    gl.uniform1i(uniforms.uA,0); gl.uniform1i(uniforms.uB,1); gl.uniform1i(uniforms.uC,2);
    gl.uniform1i(uniforms.uPass,pass);
    gl.drawArrays(gl.TRIANGLES,0,3);
  }
  let rippleX = -10, rippleY = -10, rippleTime = -100;
  function frame(dt: number, time: number, aspect: number, inputs: FluidInput[]) {
    gl.useProgram(program); gl.bindVertexArray(vao);
    gl.uniform2f(uniforms.uTexel,1/width,1/height);
    gl.uniform1f(uniforms.uDt,dt); gl.uniform1f(uniforms.uTime,time);
    gl.uniform1f(uniforms.uAspect,aspect);
    for (const input of inputs) if (input.tap) { rippleX = input.x; rippleY = input.y; rippleTime = time; }
    gl.uniform2f(uniforms.uRipple,rippleX,rippleY);
    gl.uniform1f(uniforms.uRippleAge,Math.min(10,Math.max(0,time-rippleTime)));
    draw(0,velocity.write,velocity.read); velocity.swap();
    for (const input of inputs) {
      gl.uniform2f(uniforms.uPoint,input.x,input.y);
      gl.uniform2f(uniforms.uPrevious,input.previousX,input.previousY);
      gl.uniform2f(uniforms.uForce,input.dx,input.dy);
      gl.uniform1f(uniforms.uRadius,input.tap ? .052 : .032);
      draw(1,velocity.write,velocity.read); velocity.swap();
    }
    draw(2,divergence,velocity.read);
    for (let i=0;i<8;i++) { draw(3,pressure.write,pressure.read,divergence); pressure.swap(); }
    draw(4,velocity.write,velocity.read,pressure.read); velocity.swap();
    draw(5,dye.write,dye.read,velocity.read); dye.swap();
    for (const input of inputs) {
      gl.uniform2f(uniforms.uPoint,input.x,input.y);
      gl.uniform2f(uniforms.uPrevious,input.previousX,input.previousY);
      gl.uniform1f(uniforms.uRadius,input.tap ? .052 : .032);
      const warmth = .5+.5*Math.sin(time*1.7);
      gl.uniform3f(uniforms.uColor,1,.12+warmth*.29,.035+warmth*.07);
      draw(6,dye.write,dye.read); dye.swap();
    }
    draw(7,null,dye.read,velocity.read);
  }
  return { resize, frame, dispose };
}
