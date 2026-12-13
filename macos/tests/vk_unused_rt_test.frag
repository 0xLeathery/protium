#version 450
// vk_unused_rt_test: every pixel red in the first colour output, green in the second.
layout(location = 0) out vec4 out0;
layout(location = 1) out vec4 out1;

void main()
{
    out0 = vec4(1.0, 0.0, 0.0, 1.0);
    out1 = vec4(0.0, 1.0, 0.0, 1.0);
}
