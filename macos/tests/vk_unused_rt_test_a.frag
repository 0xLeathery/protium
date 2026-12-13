#version 450
// vk_unused_rt_test: red in the first colour output; the second is not written.
layout(location = 0) out vec4 out0;

void main()
{
    out0 = vec4(1.0, 0.0, 0.0, 1.0);
}
