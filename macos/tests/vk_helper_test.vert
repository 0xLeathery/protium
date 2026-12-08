#version 450
// The vertex shader of vk_helper_test.c: each instance is one element (as Godot draws one
// instance a light), two triangles whose pixel positions come from a buffer.
// Compiled into vk_helper_test_vert.h by:
//   glslangValidator --target-env vulkan1.1 -V --vn helper_vert -o vk_helper_test_vert.h vk_helper_test.vert

layout(location = 0) out flat uint element_index;

layout(set = 0, binding = 1, std430) buffer restrict readonly Verts { vec2 pos[]; } verts;

layout(push_constant) uniform PC
{
    vec2 size;
    uint width;
    uint cluster_shift;
    uint cluster_screen_width;
    uint cluster_words;
} pc;

void main()
{
    vec2 pos = verts.pos[gl_InstanceIndex * 6 + gl_VertexIndex];
    gl_Position = vec4(pos / pc.size * 2.0 - 1.0, 0.5, 1.0);
    element_index = uint(gl_InstanceIndex);
}
