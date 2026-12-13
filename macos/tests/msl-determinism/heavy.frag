#version 450
layout(set = 0, binding = 2) uniform sampler2D t;
layout(std140, set = 0, binding = 1) uniform U { mat4 mvp[4]; vec4 k[8]; };
layout(location = 0) in vec2 uv;
layout(location = 1) in vec4 color;
layout(location = 0) out vec4 o;
void main() {
  vec4 a = color;
  for (int i = 0; i < 8; i++) {
    vec4 s = texture(t, uv + k[i].xy * a.x);
    a = (s.w > 0.5) ? fma(a, s, k[i]) : sin(a.yzwx) * s;
    if (a.z < -10.0) discard;
  }
  o = a + dFdx(a) * 0.01;
}
