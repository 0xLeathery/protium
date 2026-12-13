#version 450
layout(std140, set = 0, binding = 1) uniform U { mat4 mvp[4]; vec4 k[8]; };
layout(location = 0) out vec2 uv;
layout(location = 1) out vec4 color;
void main() {
  vec2 p = vec2((gl_VertexIndex << 1) & 2, gl_VertexIndex & 2);
  vec4 pos = vec4(p * 2.0 - 1.0, 0.0, 1.0);
  for (int i = 0; i < 4; i++) pos = mvp[i] * pos;
  uv = p;
  color = k[gl_InstanceIndex & 7];
  gl_Position = pos;
}
