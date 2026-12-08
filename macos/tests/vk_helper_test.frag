#version 450
// The fragment shader of vk_helper_test.c.
// Mode 0: an invocation that is not a helper sets its element's bit for its pixel, with no
// subgroup operations.
// Mode 1: Godot 4's cluster render loop (servers/rendering/renderer_rd/shaders/cluster_render.glsl,
// 4.7.1), which finds the invocations of the subgroup in the same screen tile and lets the first
// of them write, inside the same "not a helper" branch; then each invocation checks what the loop
// gave it: data[0] counts invocations, data[1] those missing from their own ballot, data[2] those
// whose ballot's first invocation is in another tile.
// Compiled into vk_helper_test_frag.h by:
//   glslangValidator --target-env vulkan1.1 -V --vn helper_frag -o vk_helper_test_frag.h vk_helper_test.frag

#extension GL_KHR_shader_subgroup_ballot : enable
#extension GL_KHR_shader_subgroup_arithmetic : enable
#extension GL_KHR_shader_subgroup_vote : enable
#extension GL_KHR_shader_subgroup_shuffle : enable

layout(constant_id = 0) const bool sc_use_helper_check = true;
layout(constant_id = 1) const uint sc_mode = 0;

layout(location = 0) in flat uint element_index;

layout(push_constant) uniform PC
{
    vec2 size;
    uint width;
    uint cluster_shift;
    uint cluster_screen_width;
    uint cluster_words;
} pc;

layout(set = 0, binding = 0, std430) buffer restrict Data { uint data[]; } buf;

void main()
{
    if (sc_mode == 0)
    {
        uvec2 p = uvec2(gl_FragCoord.xy);
        uint offset = (p.y * pc.width + p.x) * pc.cluster_words + (element_index >> 5);
        if (!sc_use_helper_check || !gl_HelperInvocation) atomicOr(buf.data[offset], 1u << (element_index & 0x1F));
        return;
    }

    uvec2 cluster = uvec2(gl_FragCoord.xy) >> pc.cluster_shift;
    uint cluster_offset = cluster.x + pc.cluster_screen_width * cluster.y;

    if (!sc_use_helper_check || !gl_HelperInvocation)
    {
        uvec4 mask;
        while (true)
        {
            uint first = subgroupBroadcastFirst(cluster_offset);
            mask = subgroupBallot(first == cluster_offset);
            if (first == cluster_offset) break;
        }
        uint leader = subgroupShuffle(cluster_offset, findLSB(mask.x));
        atomicAdd(buf.data[0], 1u);
        if ((mask.x & (1u << gl_SubgroupInvocationID)) == 0u) atomicAdd(buf.data[1], 1u);
        if (leader != cluster_offset) atomicAdd(buf.data[2], 1u);
    }
}
