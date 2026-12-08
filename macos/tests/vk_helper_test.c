/*
 * Godot 4's light tiles, done by themselves without a window: is a subgroup loop inside a "not a
 * helper" branch right when a draw has 4 samples?
 *
 *   vk_helper_test.exe [results file]
 *
 * Godot's Forward+ renderer draws each light's volume as an instance into a framebuffer with no
 * attachments at 4 samples. Its fragment shader (cluster_render.glsl) skips helper invocations,
 * then loops: subgroupBroadcastFirst gives a screen tile, subgroupBallot finds the invocations in
 * it, and those leave the loop; the first of them marks the light in the tile. With 4 samples
 * Metal runs such a shader once a sample, and a loop like this inside a branch that not every
 * invocation takes went wrong there: ballots left out invocations that were in the loop, and some
 * shapes of the loop never ended. Godot's own macOS builds turn the branch off
 * ("gl_HelperInvocation (simd_is_helper_thread()) is unreliable with MSAA"); its Windows builds
 * keep it, and the Alone at Sea demo (Godot 4.7.1) showed large black and bright squares. Mesa
 * patch 0007 answers gl_HelperInvocation "no" in multisampled draws that cannot discard.
 *
 * Elements of two triangles each, about 400 jittered ones, cover a 256x256 framebuffer with no
 * attachments, one instance an element. Two kinds of case (vk_helper_test.frag):
 *   pixels: an invocation that is not a helper sets its element's bit for its pixel. The program
 *     works the answer out from the triangles alone: the elements that cover at least one of the
 *     pixel's samples (the standard positions; the centre for 1 sample), leaving out an element
 *     with a sample within 1/32 pixel of its edges. 1 and 4 samples, with and without the
 *     helper check: a helper's write must not land either way.
 *   ballot: Godot's loop, helper check on, 8 and 2 pixel tiles, 1 and 4 samples. Every
 *     invocation must be in its own ballot, its ballot's first invocation in its tile, and at
 *     least one invocation must have run for each pixel. A loop that never ends loses the device.
 * One line a case, e.g.
 *   vk helper: pixels 4x check: 65536 pixels, 0 wrong (0 bits missing, 0 extra)
 *   vk helper: ballot 4x tiles 8: 262144 invocations, 0 not in their own ballot, 0 led from another tile
 * then "vk helper: 8 cases, N wrong". Exits 0 when none is wrong. No window is shown.
 *
 * Built with the mingw compiler, x86_64: -I<mesa>/include (vulkan/vulkan.h).
 */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>

#include "vk_helper_test_frag.h"
#include "vk_helper_test_vert.h"

#define W 256
#define H 256
#define CELL 13
#define EPS (1.0 / 32)

#define FUNCS(X) \
    X(vkDestroyInstance) X(vkEnumeratePhysicalDevices) X(vkGetPhysicalDeviceProperties) \
    X(vkGetPhysicalDeviceProperties2) X(vkGetPhysicalDeviceFeatures) \
    X(vkGetPhysicalDeviceQueueFamilyProperties) X(vkGetPhysicalDeviceMemoryProperties) X(vkCreateDevice) \
    X(vkDestroyDevice) X(vkGetDeviceQueue) X(vkCreateCommandPool) X(vkAllocateCommandBuffers) \
    X(vkBeginCommandBuffer) X(vkEndCommandBuffer) X(vkQueueSubmit) X(vkQueueWaitIdle) \
    X(vkCreateBuffer) X(vkGetBufferMemoryRequirements) X(vkAllocateMemory) X(vkBindBufferMemory) \
    X(vkMapMemory) X(vkCreateShaderModule) X(vkCreateDescriptorSetLayout) X(vkCreatePipelineLayout) \
    X(vkCreateDescriptorPool) X(vkAllocateDescriptorSets) X(vkUpdateDescriptorSets) X(vkCreateRenderPass) \
    X(vkCreateFramebuffer) X(vkCreateGraphicsPipelines) X(vkCmdBeginRenderPass) X(vkCmdEndRenderPass) \
    X(vkCmdBindPipeline) X(vkCmdBindDescriptorSets) X(vkCmdPushConstants) \
    X(vkCmdDraw) X(vkCmdFillBuffer) X(vkCmdPipelineBarrier) X(vkResetCommandBuffer)
#define DECLARE(f) static PFN_##f f;
FUNCS(DECLARE)
static PFN_vkCreateInstance vkCreateInstance;

static VkDevice device;
static VkPhysicalDeviceMemoryProperties memory_props;

struct push { float size[2]; uint32_t width, cluster_shift, cluster_screen_width, cluster_words; };

static void __attribute__((noreturn)) fail( const char *what, int res )
{
    printf( "vk helper: %s failed: %d\n", what, res );
    fflush( stdout );
    exit( 2 );
}

static VkBuffer make_buffer( VkDeviceSize size, VkBufferUsageFlags usage, void **map )
{
    VkBufferCreateInfo info = { VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO };
    VkMemoryAllocateInfo alloc = { VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO };
    VkMemoryPropertyFlags want = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    VkMemoryRequirements req;
    VkDeviceMemory memory;
    VkBuffer buffer;
    uint32_t i;
    int res;

    info.size = size;
    info.usage = usage;
    if ((res = vkCreateBuffer( device, &info, NULL, &buffer ))) fail( "vkCreateBuffer", res );
    vkGetBufferMemoryRequirements( device, buffer, &req );
    for (i = 0; i < memory_props.memoryTypeCount; i++)
        if ((req.memoryTypeBits & (1u << i)) && (memory_props.memoryTypes[i].propertyFlags & want) == want) break;
    if (i == memory_props.memoryTypeCount) fail( "finding host-visible memory", 0 );
    alloc.allocationSize = req.size;
    alloc.memoryTypeIndex = i;
    if ((res = vkAllocateMemory( device, &alloc, NULL, &memory ))) fail( "vkAllocateMemory", res );
    if ((res = vkBindBufferMemory( device, buffer, memory, 0 ))) fail( "vkBindBufferMemory", res );
    if ((res = vkMapMemory( device, memory, 0, size, 0, map ))) fail( "vkMapMemory", res );
    return buffer;
}

/* The triangles: a grid of CELL-pixel cells, each split in two, corners moved by up to 4 pixels. */
static float verts[2 * 3 * 2 * 64 * 64];
static unsigned int tri_count;

static void make_triangles( void )
{
    static float gx[64][64], gy[64][64];
    unsigned int n = W / CELL + 2, i, j, seed = 12345;
    float *v = verts;

    for (j = 0; j <= n; j++)
        for (i = 0; i <= n; i++)
        {
            float jx, jy;
            seed = seed * 1103515245 + 12345; jx = ((seed >> 16) % 801) / 100.0f - 4.0f;
            seed = seed * 1103515245 + 12345; jy = ((seed >> 16) % 801) / 100.0f - 4.0f;
            /* the outer corners stay outside the framebuffer */
            gx[j][i] = (i == 0) ? -8.0f : (i == n) ? W + 8.0f : i * CELL - CELL / 2 + jx;
            gy[j][i] = (j == 0) ? -8.0f : (j == n) ? H + 8.0f : j * CELL - CELL / 2 + jy;
        }
    for (j = 0; j < n; j++)
        for (i = 0; i < n; i++)
        {
            float q[4][2] = { { gx[j][i], gy[j][i] }, { gx[j][i + 1], gy[j][i + 1] },
                              { gx[j + 1][i + 1], gy[j + 1][i + 1] }, { gx[j + 1][i], gy[j + 1][i] } };
            static const int idx[6] = { 0, 1, 2, 0, 2, 3 };
            unsigned int k;
            for (k = 0; k < 6; k++) { *v++ = q[idx[k]][0]; *v++ = q[idx[k]][1]; }
            tri_count += 2;
        }
}

/* 1 when the point is inside triangle t, 0 outside, -1 within EPS of an edge */
static int inside( unsigned int t, double px, double py )
{
    const float *p = verts + t * 6;
    int k, neg = 0;
    double area = (p[2] - p[0]) * (double)(p[5] - p[1]) - (p[3] - p[1]) * (double)(p[4] - p[0]);

    for (k = 0; k < 3; k++)
    {
        double ax = p[k * 2], ay = p[k * 2 + 1], bx = p[(k + 1) % 3 * 2], by = p[(k + 1) % 3 * 2 + 1];
        double e = (bx - ax) * (py - ay) - (by - ay) * (px - ax);
        double d = e / sqrt( (bx - ax) * (bx - ax) + (by - ay) * (by - ay) );
        if (area < 0) d = -d;
        if (fabs( d ) < EPS) return -1;
        if (d < 0) neg++;
    }
    return neg ? 0 : 1;
}

/* Vulkan's standard sample positions */
static const double samples4[4][2] = { { 0.375, 0.125 }, { 0.875, 0.375 }, { 0.125, 0.625 }, { 0.625, 0.875 } };
static const double samples1[1][2] = { { 0.5, 0.5 } };

/* covers[e] for pixel (x, y): 1 when element e (triangles 2e and 2e+1) covers one of its
 * samples, 0 when it covers none, 2 when a sample is too close to an edge to say */
static void pixel_cover( int x, int y, int nsamples, unsigned char *covers )
{
    const double (*s)[2] = nsamples == 4 ? samples4 : samples1;
    unsigned int t;
    int k;

    memset( covers, 0, tri_count / 2 );
    for (t = 0; t < tri_count; t++)
    {
        const float *p = verts + t * 6;
        unsigned char *c = covers + t / 2;
        float minx = fminf( p[0], fminf( p[2], p[4] ) ), maxx = fmaxf( p[0], fmaxf( p[2], p[4] ) );
        float miny = fminf( p[1], fminf( p[3], p[5] ) ), maxy = fmaxf( p[1], fmaxf( p[3], p[5] ) );
        if (*c == 1 || maxx < x - 1 || minx > x + 2 || maxy < y - 1 || miny > y + 2) continue;
        for (k = 0; k < nsamples && *c != 1; k++)
        {
            int r = inside( t, x + s[k][0], y + s[k][1] );
            if (r < 0) *c = 2;
            else if (r) *c = 1;
        }
    }
}

/* the bits the GPU set against the triangles' own answer, leaving out the unsure ones */
static unsigned int compare( const uint32_t *got, const unsigned char *want, unsigned int *missing, unsigned int *extra )
{
    unsigned int t, bad = 0;
    for (t = 0; t < tri_count / 2; t++)
    {
        int bit = (got[t / 32] >> (t % 32)) & 1;
        if (want[t] == 2 || bit == want[t]) continue;
        if (bit) (*extra)++; else (*missing)++;
        bad = 1;
    }
    return bad;
}

int main( int argc, char **argv )
{
    static const char *instance_extensions[1];
    HMODULE vulkan = LoadLibraryA( "vulkan-1.dll" );
    PFN_vkGetInstanceProcAddr get_proc;
    VkApplicationInfo app = { VK_STRUCTURE_TYPE_APPLICATION_INFO };
    VkInstanceCreateInfo instance_info = { VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO };
    VkInstance instance;
    VkPhysicalDevice gpu;
    VkPhysicalDeviceProperties props;
    VkPhysicalDeviceSubgroupProperties subgroup = { VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SUBGROUP_PROPERTIES };
    VkPhysicalDeviceProperties2 props2 = { VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2 };
    VkPhysicalDeviceFeatures features, enable = { 0 };
    VkQueueFamilyProperties families[16];
    float priority = 1.0f;
    VkDeviceQueueCreateInfo queue_info = { VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO };
    VkDeviceCreateInfo device_info = { VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO };
    VkQueue queue;
    VkCommandPoolCreateInfo pool_info = { VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO };
    VkCommandPool pool;
    VkCommandBufferAllocateInfo cb_info = { VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO };
    VkCommandBuffer cb;
    VkDescriptorSetLayoutBinding bindings[2] = { { 0, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_FRAGMENT_BIT },
                                                 { 1, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_VERTEX_BIT } };
    VkDescriptorSetLayoutCreateInfo dsl_info = { VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO };
    VkDescriptorSetLayout dsl;
    VkPushConstantRange range = { VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0, sizeof(struct push) };
    VkPipelineLayoutCreateInfo pl_info = { VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO };
    VkPipelineLayout layout;
    VkDescriptorPoolSize pool_size = { VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 2 };
    VkDescriptorPoolCreateInfo dp_info = { VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO };
    VkDescriptorPool dpool;
    VkDescriptorSetAllocateInfo ds_info = { VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO };
    VkDescriptorSet set;
    VkDescriptorBufferInfo dbi[2];
    VkWriteDescriptorSet writes[2] = { { VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET }, { VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET } };
    VkSubpassDescription subpass = { 0 };
    VkRenderPassCreateInfo rp_info = { VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO };
    VkRenderPass render_pass;
    VkFramebufferCreateInfo fb_info = { VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO };
    VkFramebuffer framebuffer;
    VkShaderModuleCreateInfo sm_info = { VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO };
    VkShaderModule vs, fs;
    VkBuffer data_buffer, vertex_buffer;
    uint32_t *data;
    void *vmap;
    VkDeviceSize data_size;
    unsigned int words = 0, count, i, x, y, cases = 0, wrong_cases = 0;
    unsigned char *covers;
    struct push push;
    int res, s, check, mode;

    if (argc > 1 && !freopen( argv[1], "w", stdout )) return 2;
    if (!vulkan || !(get_proc = (void *)GetProcAddress( vulkan, "vkGetInstanceProcAddr" ))) fail( "loading vulkan-1.dll", GetLastError() );
    vkCreateInstance = (void *)get_proc( NULL, "vkCreateInstance" );
    app.pApplicationName = "vk_helper_test";
    app.apiVersion = VK_API_VERSION_1_1;
    instance_info.pApplicationInfo = &app;
    (void)instance_extensions;
    if ((res = vkCreateInstance( &instance_info, NULL, &instance ))) fail( "vkCreateInstance", res );
#define LOAD(f) if (!(f = (void *)get_proc( instance, #f ))) fail( #f, 0 );
    FUNCS(LOAD)
    count = 1;
    if ((res = vkEnumeratePhysicalDevices( instance, &count, &gpu )) < 0 || !count) fail( "vkEnumeratePhysicalDevices", res );
    vkGetPhysicalDeviceProperties( gpu, &props );
    props2.pNext = &subgroup;
    vkGetPhysicalDeviceProperties2( gpu, &props2 );
    vkGetPhysicalDeviceFeatures( gpu, &features );
    vkGetPhysicalDeviceMemoryProperties( gpu, &memory_props );
    printf( "vk helper: %s, driver %#x, subgroup size %u, fragment subgroups %s, standard sample locations %u\n",
            props.deviceName, props.driverVersion, subgroup.subgroupSize,
            (subgroup.supportedStages & VK_SHADER_STAGE_FRAGMENT_BIT) ? "yes" : "no", props.limits.standardSampleLocations );
    if (!features.fragmentStoresAndAtomics) fail( "fragmentStoresAndAtomics", 0 );
    if (!(props.limits.framebufferNoAttachmentsSampleCounts & VK_SAMPLE_COUNT_4_BIT)) fail( "4 samples with no attachments", 0 );

    count = 16;
    vkGetPhysicalDeviceQueueFamilyProperties( gpu, &count, families );
    for (i = 0; i < count; i++) if (families[i].queueFlags & VK_QUEUE_GRAPHICS_BIT) break;
    if (i == count) fail( "finding a graphics queue", 0 );
    queue_info.queueFamilyIndex = i;
    queue_info.queueCount = 1;
    queue_info.pQueuePriorities = &priority;
    enable.fragmentStoresAndAtomics = VK_TRUE;
    device_info.queueCreateInfoCount = 1;
    device_info.pQueueCreateInfos = &queue_info;
    device_info.pEnabledFeatures = &enable;
    if ((res = vkCreateDevice( gpu, &device_info, NULL, &device ))) fail( "vkCreateDevice", res );
    vkGetDeviceQueue( device, i, 0, &queue );
    pool_info.queueFamilyIndex = i;
    pool_info.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
    if ((res = vkCreateCommandPool( device, &pool_info, NULL, &pool ))) fail( "vkCreateCommandPool", res );
    cb_info.commandPool = pool;
    cb_info.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    cb_info.commandBufferCount = 1;
    if ((res = vkAllocateCommandBuffers( device, &cb_info, &cb ))) fail( "vkAllocateCommandBuffers", res );

    make_triangles();
    words = (tri_count / 2 + 31) / 32;
    data_size = (VkDeviceSize)4 * W * H * words;
    data_buffer = make_buffer( data_size, VK_BUFFER_USAGE_STORAGE_BUFFER_BIT | VK_BUFFER_USAGE_TRANSFER_DST_BIT, (void **)&data );
    vertex_buffer = make_buffer( tri_count * 6 * sizeof(float), VK_BUFFER_USAGE_STORAGE_BUFFER_BIT, &vmap );
    memcpy( vmap, verts, tri_count * 6 * sizeof(float) );

    dsl_info.bindingCount = 2;
    dsl_info.pBindings = bindings;
    if ((res = vkCreateDescriptorSetLayout( device, &dsl_info, NULL, &dsl ))) fail( "vkCreateDescriptorSetLayout", res );
    pl_info.setLayoutCount = 1;
    pl_info.pSetLayouts = &dsl;
    pl_info.pushConstantRangeCount = 1;
    pl_info.pPushConstantRanges = &range;
    if ((res = vkCreatePipelineLayout( device, &pl_info, NULL, &layout ))) fail( "vkCreatePipelineLayout", res );
    dp_info.maxSets = 1;
    dp_info.poolSizeCount = 1;
    dp_info.pPoolSizes = &pool_size;
    if ((res = vkCreateDescriptorPool( device, &dp_info, NULL, &dpool ))) fail( "vkCreateDescriptorPool", res );
    ds_info.descriptorPool = dpool;
    ds_info.descriptorSetCount = 1;
    ds_info.pSetLayouts = &dsl;
    if ((res = vkAllocateDescriptorSets( device, &ds_info, &set ))) fail( "vkAllocateDescriptorSets", res );
    for (i = 0; i < 2; i++)
    {
        dbi[i].buffer = i ? vertex_buffer : data_buffer;
        dbi[i].offset = 0;
        dbi[i].range = VK_WHOLE_SIZE;
        writes[i].dstSet = set;
        writes[i].dstBinding = i;
        writes[i].descriptorCount = 1;
        writes[i].descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
        writes[i].pBufferInfo = &dbi[i];
    }
    vkUpdateDescriptorSets( device, 2, writes, 0, NULL );

    /* a render pass and framebuffer with no attachments, as Godot's framebuffer_create_empty */
    subpass.pipelineBindPoint = VK_PIPELINE_BIND_POINT_GRAPHICS;
    rp_info.subpassCount = 1;
    rp_info.pSubpasses = &subpass;
    if ((res = vkCreateRenderPass( device, &rp_info, NULL, &render_pass ))) fail( "vkCreateRenderPass", res );
    fb_info.renderPass = render_pass;
    fb_info.width = W;
    fb_info.height = H;
    fb_info.layers = 1;
    if ((res = vkCreateFramebuffer( device, &fb_info, NULL, &framebuffer ))) fail( "vkCreateFramebuffer", res );

    sm_info.codeSize = sizeof(helper_vert);
    sm_info.pCode = helper_vert;
    if ((res = vkCreateShaderModule( device, &sm_info, NULL, &vs ))) fail( "vkCreateShaderModule", res );
    sm_info.codeSize = sizeof(helper_frag);
    sm_info.pCode = helper_frag;
    if ((res = vkCreateShaderModule( device, &sm_info, NULL, &fs ))) fail( "vkCreateShaderModule", res );

    covers = malloc( tri_count / 2 );
    push.size[0] = W;
    push.size[1] = H;
    push.width = W;
    push.cluster_words = words;

    /* pixels: check, then no check; ballot: tiles of 8, then of 2 pixels, check on */
    for (mode = 0; mode < 2; mode++)
    for (s = 1; s <= 4; s += 3)
    for (check = 1; check >= 0; check--)
    {
        unsigned int shift = mode && !check ? 1 : 3;
        VkSpecializationMapEntry entries[2] = { { 0, 0, 4 }, { 1, 4, 4 } };
        uint32_t spec_data[2] = { mode ? 1u : (uint32_t)check, (uint32_t)mode };
        VkSpecializationInfo spec = { 2, entries, sizeof(spec_data), spec_data };
        VkPipelineShaderStageCreateInfo stages[2] = { { VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO },
                                                      { VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO } };
        VkPipelineVertexInputStateCreateInfo vi = { VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO };
        VkPipelineInputAssemblyStateCreateInfo ia = { VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO };
        VkViewport viewport = { 0, 0, W, H, 0, 1 };
        VkRect2D scissor = { { 0, 0 }, { W, H } };
        VkPipelineViewportStateCreateInfo vp = { VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO };
        VkPipelineRasterizationStateCreateInfo rs = { VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO };
        VkPipelineMultisampleStateCreateInfo ms = { VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO };
        VkPipelineColorBlendStateCreateInfo cbs = { VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO };
        VkGraphicsPipelineCreateInfo gp = { VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO };
        VkCommandBufferBeginInfo begin = { VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO };
        VkRenderPassBeginInfo rpb = { VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO };
        VkMemoryBarrier barrier = { VK_STRUCTURE_TYPE_MEMORY_BARRIER };
        VkSubmitInfo submit = { VK_STRUCTURE_TYPE_SUBMIT_INFO };
        VkPipeline pipeline;
        unsigned int checked = 0, bad = 0, missing = 0, extra = 0, ex = 0, ey = 0;
        int first_bad = 1;

        stages[0].stage = VK_SHADER_STAGE_VERTEX_BIT;
        stages[0].module = vs;
        stages[0].pName = "main";
        stages[1].stage = VK_SHADER_STAGE_FRAGMENT_BIT;
        stages[1].module = fs;
        stages[1].pName = "main";
        stages[1].pSpecializationInfo = &spec;
        ia.topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST;
        vp.viewportCount = 1;
        vp.pViewports = &viewport;
        vp.scissorCount = 1;
        vp.pScissors = &scissor;
        rs.polygonMode = VK_POLYGON_MODE_FILL;
        rs.cullMode = VK_CULL_MODE_NONE;
        rs.lineWidth = 1.0f;
        ms.rasterizationSamples = s == 4 ? VK_SAMPLE_COUNT_4_BIT : VK_SAMPLE_COUNT_1_BIT;
        gp.stageCount = 2;
        gp.pStages = stages;
        gp.pVertexInputState = &vi;
        gp.pInputAssemblyState = &ia;
        gp.pViewportState = &vp;
        gp.pRasterizationState = &rs;
        gp.pMultisampleState = &ms;
        gp.pColorBlendState = &cbs;
        gp.layout = layout;
        gp.renderPass = render_pass;
        if ((res = vkCreateGraphicsPipelines( device, VK_NULL_HANDLE, 1, &gp, NULL, &pipeline ))) fail( "vkCreateGraphicsPipelines", res );

        vkResetCommandBuffer( cb, 0 );
        vkBeginCommandBuffer( cb, &begin );
        vkCmdFillBuffer( cb, data_buffer, 0, VK_WHOLE_SIZE, 0 );
        barrier.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
        barrier.dstAccessMask = VK_ACCESS_SHADER_READ_BIT | VK_ACCESS_SHADER_WRITE_BIT;
        vkCmdPipelineBarrier( cb, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT, 0, 1, &barrier, 0, NULL, 0, NULL );
        rpb.renderPass = render_pass;
        rpb.framebuffer = framebuffer;
        rpb.renderArea.extent.width = W;
        rpb.renderArea.extent.height = H;
        vkCmdBeginRenderPass( cb, &rpb, VK_SUBPASS_CONTENTS_INLINE );
        vkCmdBindPipeline( cb, VK_PIPELINE_BIND_POINT_GRAPHICS, pipeline );
        vkCmdBindDescriptorSets( cb, VK_PIPELINE_BIND_POINT_GRAPHICS, layout, 0, 1, &set, 0, NULL );
        push.cluster_shift = shift;
        push.cluster_screen_width = W >> shift;
        vkCmdPushConstants( cb, layout, VK_SHADER_STAGE_VERTEX_BIT | VK_SHADER_STAGE_FRAGMENT_BIT, 0, sizeof(push), &push );
        vkCmdDraw( cb, 6, tri_count / 2, 0, 0 );
        vkCmdEndRenderPass( cb );
        barrier.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT;
        barrier.dstAccessMask = VK_ACCESS_HOST_READ_BIT;
        vkCmdPipelineBarrier( cb, VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT, VK_PIPELINE_STAGE_HOST_BIT, 0, 1, &barrier, 0, NULL, 0, NULL );
        vkEndCommandBuffer( cb );
        submit.commandBufferCount = 1;
        submit.pCommandBuffers = &cb;
        if ((res = vkQueueSubmit( queue, 1, &submit, VK_NULL_HANDLE ))) fail( "vkQueueSubmit", res );
        if ((res = vkQueueWaitIdle( queue ))) fail( "vkQueueWaitIdle", res );

        if (mode == 0)
        {
            for (y = 0; y < H; y++)
                for (x = 0; x < W; x++)
                {
                    pixel_cover( x, y, s, covers );
                    checked++;
                    if (!compare( data + (y * W + x) * words, covers, &missing, &extra )) continue;
                    if (first_bad) { ex = x; ey = y; first_bad = 0; }
                    bad++;
                }
            printf( "vk helper: pixels %ux %s: %u pixels, %u wrong (%u bits missing, %u extra)",
                    s, check ? "check" : "no check", checked, bad, missing, extra );
        }
        else
        {
            /* the oracle is what a ballot is: an invocation is in its own, and a ballot of
             * "same tile" holds only that tile */
            bad = data[0] < W * H || data[1] || data[2];
            printf( "vk helper: ballot %ux tiles %u: %u invocations, %u not in their own ballot, %u led from another tile",
                    s, 1u << shift, data[0], data[1], data[2] );
            if (data[0] < W * H) printf( ", fewer than the %u pixels", W * H );
        }
        if (bad && !mode) printf( ", e.g. pixel %u,%u", ex, ey );
        printf( "\n" );
        fflush( stdout );
        cases++;
        if (bad) wrong_cases++;
    }
    printf( "vk helper: %u cases, %u wrong\n", cases, wrong_cases );
    fflush( stdout );
    return wrong_cases ? 1 : 0;
}
