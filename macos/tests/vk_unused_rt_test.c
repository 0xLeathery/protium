/*
 * Render targets a pipeline names that the pass does not have, and the other way round, without a
 * window: do the targets that are there still get drawn?
 *
 *   vk_unused_rt_test.exe [results file]
 *
 * Direct3D 12 lets a game bind a pipeline whose render target formats differ from the render
 * targets bound (a null RTV in a slot the pipeline writes, or an RTV in a slot the pipeline has
 * no format for). vkd3d-proton passes that through to Vulkan as it is, as
 * VK_EXT_dynamic_rendering_unused_attachments allows, and warns "required for correct
 * operation" on a driver without the extension (KosmicKrisp). In Metal a pipeline's colour
 * formats have to match the pass, so a driver that hands such a draw on as it is may lose it.
 * (007 First Light's demo, black under vkd3d-proton, was the reason to look; it stayed black
 * with the fix.)
 *
 * One full-screen triangle, whose fragment shader writes red to output 0 and green to output 1,
 * into 64x64 RGBA8 images cleared to blue, with dynamic rendering. Cases:
 *   match            pipeline A B,          pass A B:      A red, B green (control)
 *   both-unused      pipeline - B,          pass - B:      B green (control: core Vulkan)
 *   pass-lacks       pipeline A B,          pass A -:      A red
 *   pipeline-lacks   pipeline A -,          pass A B:      A red, B still blue
 *   pipeline-lacks-unwritten  the same with a fragment shader that writes output 0 only
 *   alternate        pipeline A B, then A -, in one pass A B (the second draw over the left
 *                    half only): A red, B green on the right and left (from the first draw)
 * One line a case, e.g.
 *   vk unused rt: pass-lacks: A 4096 of 4096 pixels right
 * then "vk unused rt: 6 cases, N wrong". Exits 0 when none is wrong. No window is shown.
 *
 * On an M4 Pro before Mesa patch 0013, B came out all zeros in pipeline-lacks and
 * pipeline-lacks-unwritten, and on the left half in alternate: Metal loses an attachment the
 * bound render pipeline has no format for, written or not.
 *
 * Built with the mingw compiler, x86_64: -I<mesa>/include (vulkan/vulkan.h). The shaders are
 * compiled into the headers with glslangValidator -V --target-env vulkan1.3 --vn <name>.
 */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>

#include "vk_unused_rt_test_frag.h"
#include "vk_unused_rt_test_frag_a.h"
#include "vk_unused_rt_test_vert.h"

#define W 64
#define H 64
#define RED   0xff0000ffu /* RGBA8 in memory, read as a little-endian word */
#define GREEN 0xff00ff00u
#define BLUE  0xffff0000u

#define FUNCS(X) \
    X(vkEnumeratePhysicalDevices) X(vkGetPhysicalDeviceProperties) X(vkGetPhysicalDeviceFeatures2) \
    X(vkGetPhysicalDeviceQueueFamilyProperties) X(vkGetPhysicalDeviceMemoryProperties) X(vkCreateDevice) \
    X(vkGetDeviceQueue) X(vkCreateCommandPool) X(vkAllocateCommandBuffers) X(vkBeginCommandBuffer) \
    X(vkEndCommandBuffer) X(vkQueueSubmit) X(vkQueueWaitIdle) X(vkResetCommandBuffer) X(vkCreateBuffer) \
    X(vkGetBufferMemoryRequirements) X(vkAllocateMemory) X(vkBindBufferMemory) X(vkMapMemory) \
    X(vkCreateImage) X(vkGetImageMemoryRequirements) X(vkBindImageMemory) X(vkCreateImageView) \
    X(vkCreateShaderModule) X(vkCreatePipelineLayout) X(vkCreateGraphicsPipelines) X(vkCmdBindPipeline) \
    X(vkCmdDraw) X(vkCmdPipelineBarrier) X(vkCmdBeginRendering) X(vkCmdEndRendering) \
    X(vkCmdCopyImageToBuffer) X(vkCmdSetViewport) X(vkCmdSetScissor)
#define DECLARE(f) static PFN_##f f;
FUNCS(DECLARE)
static PFN_vkCreateInstance vkCreateInstance;
static VkDevice device;
static VkPhysicalDeviceMemoryProperties memory_props;
static VkQueue queue;
static VkCommandBuffer cb;
static VkPipelineLayout layout;
static VkShaderModule vs, fs, fs_a;
static VkImage images[2];
static VkImageView views[2];
static VkBuffer readback[2];
static uint32_t *readback_map[2];

static void __attribute__((noreturn)) fail( const char *what, int res )
{
    printf( "vk unused rt: %s failed (%d)\n", what, res );
    fflush( stdout );
    exit( 2 );
}

static VkDeviceMemory alloc( VkMemoryRequirements req, VkMemoryPropertyFlags flags )
{
    VkMemoryAllocateInfo info = { VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO };
    VkDeviceMemory memory;
    unsigned int i;
    int res;

    for (i = 0; i < memory_props.memoryTypeCount; i++)
        if ((req.memoryTypeBits & (1u << i)) && (memory_props.memoryTypes[i].propertyFlags & flags) == flags) break;
    if (i == memory_props.memoryTypeCount) fail( "finding a memory type", 0 );
    info.allocationSize = req.size;
    info.memoryTypeIndex = i;
    if ((res = vkAllocateMemory( device, &info, NULL, &memory ))) fail( "vkAllocateMemory", res );
    return memory;
}

/* A pipeline writing outputs 0 and 1 into the formats given (VK_FORMAT_UNDEFINED: none). */
static VkPipeline make_pipeline( VkShaderModule frag, VkFormat f0, VkFormat f1 )
{
    VkFormat formats[2] = { f0, f1 };
    VkPipelineRenderingCreateInfo rendering = { VK_STRUCTURE_TYPE_PIPELINE_RENDERING_CREATE_INFO };
    VkPipelineShaderStageCreateInfo stages[2] = { { VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO },
                                                  { VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO } };
    VkPipelineVertexInputStateCreateInfo vertex = { VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO };
    VkPipelineInputAssemblyStateCreateInfo assembly = { VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO };
    VkPipelineViewportStateCreateInfo viewport = { VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO };
    VkPipelineRasterizationStateCreateInfo raster = { VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO };
    VkPipelineMultisampleStateCreateInfo ms = { VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO };
    VkPipelineColorBlendAttachmentState blend[2] = { { 0 }, { 0 } };
    VkPipelineColorBlendStateCreateInfo blend_state = { VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO };
    VkDynamicState dynamic[2] = { VK_DYNAMIC_STATE_VIEWPORT, VK_DYNAMIC_STATE_SCISSOR };
    VkPipelineDynamicStateCreateInfo dynamic_state = { VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO };
    VkGraphicsPipelineCreateInfo info = { VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO };
    VkPipeline pipeline;
    int res;

    rendering.colorAttachmentCount = 2;
    rendering.pColorAttachmentFormats = formats;
    stages[0].stage = VK_SHADER_STAGE_VERTEX_BIT;
    stages[0].module = vs;
    stages[0].pName = "main";
    stages[1].stage = VK_SHADER_STAGE_FRAGMENT_BIT;
    stages[1].module = frag;
    stages[1].pName = "main";
    assembly.topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST;
    viewport.viewportCount = 1;
    viewport.scissorCount = 1;
    raster.polygonMode = VK_POLYGON_MODE_FILL;
    raster.cullMode = VK_CULL_MODE_NONE;
    raster.lineWidth = 1.0f;
    ms.rasterizationSamples = VK_SAMPLE_COUNT_1_BIT;
    blend[0].colorWriteMask = blend[1].colorWriteMask = 0xf;
    blend_state.attachmentCount = 2;
    blend_state.pAttachments = blend;
    dynamic_state.dynamicStateCount = 2;
    dynamic_state.pDynamicStates = dynamic;
    info.pNext = &rendering;
    info.stageCount = 2;
    info.pStages = stages;
    info.pVertexInputState = &vertex;
    info.pInputAssemblyState = &assembly;
    info.pViewportState = &viewport;
    info.pRasterizationState = &raster;
    info.pMultisampleState = &ms;
    info.pColorBlendState = &blend_state;
    info.pDynamicState = &dynamic_state;
    info.layout = layout;
    if ((res = vkCreateGraphicsPipelines( device, VK_NULL_HANDLE, 1, &info, NULL, &pipeline ))) fail( "vkCreateGraphicsPipelines", res );
    return pipeline;
}

static void barrier( VkImage image, VkImageLayout from, VkImageLayout to, VkAccessFlags src, VkAccessFlags dst,
                     VkPipelineStageFlags src_stage, VkPipelineStageFlags dst_stage )
{
    VkImageMemoryBarrier b = { VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER };
    b.srcAccessMask = src;
    b.dstAccessMask = dst;
    b.oldLayout = from;
    b.newLayout = to;
    b.srcQueueFamilyIndex = b.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
    b.image = image;
    b.subresourceRange.aspectMask = VK_IMAGE_ASPECT_COLOR_BIT;
    b.subresourceRange.levelCount = b.subresourceRange.layerCount = 1;
    vkCmdPipelineBarrier( cb, src_stage, dst_stage, 0, 0, NULL, 0, NULL, 1, &b );
}

/* Clears both images to blue, draws with the pipelines in a pass that has the images in
 * `bound` (bit i: image i), the second pipeline over the left half only, and reads both back. */
static void run( VkPipeline first, VkPipeline second, unsigned int bound )
{
    VkCommandBufferBeginInfo begin = { VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO };
    VkRenderingAttachmentInfo att[2] = { { VK_STRUCTURE_TYPE_RENDERING_ATTACHMENT_INFO },
                                         { VK_STRUCTURE_TYPE_RENDERING_ATTACHMENT_INFO } };
    VkRenderingInfo rendering = { VK_STRUCTURE_TYPE_RENDERING_INFO };
    VkViewport vp = { 0, 0, W, H, 0, 1 };
    VkRect2D scissor = { { 0, 0 }, { W, H } }, left = { { 0, 0 }, { W / 2, H } };
    VkBufferImageCopy copy = { 0 };
    VkSubmitInfo submit = { VK_STRUCTURE_TYPE_SUBMIT_INFO };
    unsigned int i;
    int res;

    vkResetCommandBuffer( cb, 0 );
    begin.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
    vkBeginCommandBuffer( cb, &begin );
    for (i = 0; i < 2; i++)
    {
        barrier( images[i], VK_IMAGE_LAYOUT_UNDEFINED, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL, 0,
                 VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT,
                 VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT );
        /* each image is cleared in a pass of its own, so a pass without it still finds it blue */
        att[0].imageView = views[i];
        att[0].imageLayout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;
        att[0].loadOp = VK_ATTACHMENT_LOAD_OP_CLEAR;
        att[0].storeOp = VK_ATTACHMENT_STORE_OP_STORE;
        att[0].clearValue.color.float32[2] = 1.0f;
        att[0].clearValue.color.float32[3] = 1.0f;
        rendering.renderArea = scissor;
        rendering.layerCount = 1;
        rendering.colorAttachmentCount = 1;
        rendering.pColorAttachments = att;
        vkCmdBeginRendering( cb, &rendering );
        vkCmdEndRendering( cb );
    }
    barrier( images[0], VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
             VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT, VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT | VK_ACCESS_COLOR_ATTACHMENT_READ_BIT,
             VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT, VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT );
    barrier( images[1], VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL, VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,
             VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT, VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT | VK_ACCESS_COLOR_ATTACHMENT_READ_BIT,
             VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT, VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT );

    for (i = 0; i < 2; i++)
    {
        memset( &att[i], 0, sizeof(att[i]) );
        att[i].sType = VK_STRUCTURE_TYPE_RENDERING_ATTACHMENT_INFO;
        att[i].imageView = (bound & (1u << i)) ? views[i] : VK_NULL_HANDLE;
        att[i].imageLayout = VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;
        att[i].loadOp = VK_ATTACHMENT_LOAD_OP_LOAD;
        att[i].storeOp = VK_ATTACHMENT_STORE_OP_STORE;
    }
    rendering.colorAttachmentCount = 2;
    vkCmdBeginRendering( cb, &rendering );
    vkCmdSetViewport( cb, 0, 1, &vp );
    vkCmdSetScissor( cb, 0, 1, &scissor );
    vkCmdBindPipeline( cb, VK_PIPELINE_BIND_POINT_GRAPHICS, first );
    vkCmdDraw( cb, 3, 1, 0, 0 );
    if (second)
    {
        vkCmdSetScissor( cb, 0, 1, &left );
        vkCmdBindPipeline( cb, VK_PIPELINE_BIND_POINT_GRAPHICS, second );
        vkCmdDraw( cb, 3, 1, 0, 0 );
    }
    vkCmdEndRendering( cb );

    copy.imageSubresource.aspectMask = VK_IMAGE_ASPECT_COLOR_BIT;
    copy.imageSubresource.layerCount = 1;
    copy.imageExtent.width = W;
    copy.imageExtent.height = H;
    copy.imageExtent.depth = 1;
    for (i = 0; i < 2; i++)
    {
        barrier( images[i], VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL,
                 VK_ACCESS_COLOR_ATTACHMENT_WRITE_BIT, VK_ACCESS_TRANSFER_READ_BIT,
                 VK_PIPELINE_STAGE_COLOR_ATTACHMENT_OUTPUT_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT );
        vkCmdCopyImageToBuffer( cb, images[i], VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, readback[i], 1, &copy );
    }
    vkEndCommandBuffer( cb );
    submit.commandBufferCount = 1;
    submit.pCommandBuffers = &cb;
    if ((res = vkQueueSubmit( queue, 1, &submit, VK_NULL_HANDLE ))) fail( "vkQueueSubmit", res );
    if ((res = vkQueueWaitIdle( queue ))) fail( "vkQueueWaitIdle (the device may be lost)", res );
}

/* Counts the pixels of image `i` that are as wanted: `left` on the left half, `right` on the
 * right; prints them; returns whether all are. */
static int expect( const char *name, unsigned int i, uint32_t left, uint32_t right, uint32_t *first_wrong )
{
    unsigned int x, y, good = 0;

    *first_wrong = 0;
    for (y = 0; y < H; y++)
        for (x = 0; x < W; x++)
        {
            uint32_t want = x < W / 2 ? left : right, got = readback_map[i][y * W + x];
            if (got == want) good++;
            else if (!*first_wrong) *first_wrong = got | 1; /* nonzero even for a 0 pixel */
        }
    printf( "vk unused rt: %s: %c %u of %u pixels right", name, 'A' + i, good, W * H );
    if (good != W * H) printf( " (first wrong %#010x)", *first_wrong & ~1u ? *first_wrong : 0 );
    printf( "\n" );
    return good == W * H;
}

int main( int argc, char **argv )
{
    HMODULE vulkan = LoadLibraryA( "vulkan-1.dll" );
    PFN_vkGetInstanceProcAddr get_proc;
    VkApplicationInfo app = { VK_STRUCTURE_TYPE_APPLICATION_INFO };
    VkInstanceCreateInfo instance_info = { VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO };
    VkInstance instance;
    VkPhysicalDevice gpu;
    VkPhysicalDeviceProperties props;
    VkPhysicalDeviceVulkan13Features features13 = { VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES };
    VkPhysicalDeviceFeatures2 features2 = { VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2 };
    VkPhysicalDeviceVulkan13Features enable13 = { VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES };
    VkQueueFamilyProperties families[16];
    float priority = 1.0f;
    VkDeviceQueueCreateInfo queue_info = { VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO };
    VkDeviceCreateInfo device_info = { VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO };
    VkCommandPoolCreateInfo pool_info = { VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO };
    VkCommandPool pool;
    VkCommandBufferAllocateInfo cb_info = { VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO };
    VkPipelineLayoutCreateInfo pl_info = { VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO };
    VkShaderModuleCreateInfo sm_info = { VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO };
    VkImageCreateInfo image_info = { VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO };
    VkImageViewCreateInfo view_info = { VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO };
    VkBufferCreateInfo buffer_info = { VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO };
    VkMemoryRequirements req;
    VkDeviceMemory memory;
    VkPipeline both, only_b, only_a, only_a_quiet;
    const VkFormat f = VK_FORMAT_R8G8B8A8_UNORM, none = VK_FORMAT_UNDEFINED;
    unsigned int count, i, cases = 0, wrong = 0;
    uint32_t first;
    int res, ok;

    if (argc > 1 && !freopen( argv[1], "w", stdout )) return 2;
    if (!vulkan || !(get_proc = (void *)GetProcAddress( vulkan, "vkGetInstanceProcAddr" ))) fail( "loading vulkan-1.dll", GetLastError() );
    vkCreateInstance = (void *)get_proc( NULL, "vkCreateInstance" );
    app.pApplicationName = "vk_unused_rt_test";
    app.apiVersion = VK_API_VERSION_1_3;
    instance_info.pApplicationInfo = &app;
    if ((res = vkCreateInstance( &instance_info, NULL, &instance ))) fail( "vkCreateInstance", res );
#define LOAD(f) if (!(f = (void *)get_proc( instance, #f ))) fail( #f, 0 );
    FUNCS(LOAD)
    count = 1;
    if ((res = vkEnumeratePhysicalDevices( instance, &count, &gpu )) < 0 || !count) fail( "vkEnumeratePhysicalDevices", res );
    vkGetPhysicalDeviceProperties( gpu, &props );
    features2.pNext = &features13;
    vkGetPhysicalDeviceFeatures2( gpu, &features2 );
    vkGetPhysicalDeviceMemoryProperties( gpu, &memory_props );
    printf( "vk unused rt: %s, driver %#x, dynamic rendering %u\n", props.deviceName, props.driverVersion,
            features13.dynamicRendering );
    if (!features13.dynamicRendering) fail( "dynamic rendering", 0 );

    count = 16;
    vkGetPhysicalDeviceQueueFamilyProperties( gpu, &count, families );
    for (i = 0; i < count; i++) if (families[i].queueFlags & VK_QUEUE_GRAPHICS_BIT) break;
    if (i == count) fail( "finding a graphics queue", 0 );
    queue_info.queueFamilyIndex = i;
    queue_info.queueCount = 1;
    queue_info.pQueuePriorities = &priority;
    enable13.dynamicRendering = VK_TRUE;
    device_info.pNext = &enable13;
    device_info.queueCreateInfoCount = 1;
    device_info.pQueueCreateInfos = &queue_info;
    if ((res = vkCreateDevice( gpu, &device_info, NULL, &device ))) fail( "vkCreateDevice", res );
    vkGetDeviceQueue( device, i, 0, &queue );
    pool_info.queueFamilyIndex = i;
    pool_info.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
    if ((res = vkCreateCommandPool( device, &pool_info, NULL, &pool ))) fail( "vkCreateCommandPool", res );
    cb_info.commandPool = pool;
    cb_info.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    cb_info.commandBufferCount = 1;
    if ((res = vkAllocateCommandBuffers( device, &cb_info, &cb ))) fail( "vkAllocateCommandBuffers", res );

    image_info.imageType = VK_IMAGE_TYPE_2D;
    image_info.format = f;
    image_info.extent.width = W;
    image_info.extent.height = H;
    image_info.extent.depth = 1;
    image_info.mipLevels = image_info.arrayLayers = 1;
    image_info.samples = VK_SAMPLE_COUNT_1_BIT;
    image_info.tiling = VK_IMAGE_TILING_OPTIMAL;
    image_info.usage = VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT;
    view_info.viewType = VK_IMAGE_VIEW_TYPE_2D;
    view_info.format = f;
    view_info.subresourceRange.aspectMask = VK_IMAGE_ASPECT_COLOR_BIT;
    view_info.subresourceRange.levelCount = view_info.subresourceRange.layerCount = 1;
    buffer_info.size = W * H * 4;
    buffer_info.usage = VK_BUFFER_USAGE_TRANSFER_DST_BIT;
    for (i = 0; i < 2; i++)
    {
        if ((res = vkCreateImage( device, &image_info, NULL, &images[i] ))) fail( "vkCreateImage", res );
        vkGetImageMemoryRequirements( device, images[i], &req );
        memory = alloc( req, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT );
        if ((res = vkBindImageMemory( device, images[i], memory, 0 ))) fail( "vkBindImageMemory", res );
        view_info.image = images[i];
        if ((res = vkCreateImageView( device, &view_info, NULL, &views[i] ))) fail( "vkCreateImageView", res );
        if ((res = vkCreateBuffer( device, &buffer_info, NULL, &readback[i] ))) fail( "vkCreateBuffer", res );
        vkGetBufferMemoryRequirements( device, readback[i], &req );
        memory = alloc( req, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT );
        if ((res = vkBindBufferMemory( device, readback[i], memory, 0 ))) fail( "vkBindBufferMemory", res );
        if ((res = vkMapMemory( device, memory, 0, VK_WHOLE_SIZE, 0, (void **)&readback_map[i] ))) fail( "vkMapMemory", res );
    }

    if ((res = vkCreatePipelineLayout( device, &pl_info, NULL, &layout ))) fail( "vkCreatePipelineLayout", res );
    sm_info.codeSize = sizeof(unused_rt_vert);
    sm_info.pCode = unused_rt_vert;
    if ((res = vkCreateShaderModule( device, &sm_info, NULL, &vs ))) fail( "vkCreateShaderModule", res );
    sm_info.codeSize = sizeof(unused_rt_frag);
    sm_info.pCode = unused_rt_frag;
    if ((res = vkCreateShaderModule( device, &sm_info, NULL, &fs ))) fail( "vkCreateShaderModule", res );
    sm_info.codeSize = sizeof(unused_rt_frag_a);
    sm_info.pCode = unused_rt_frag_a;
    if ((res = vkCreateShaderModule( device, &sm_info, NULL, &fs_a ))) fail( "vkCreateShaderModule", res );
    both = make_pipeline( fs, f, f );
    only_b = make_pipeline( fs, none, f );
    only_a = make_pipeline( fs, f, none );
    only_a_quiet = make_pipeline( fs_a, f, none );

    run( both, VK_NULL_HANDLE, 3 );
    ok = expect( "match", 0, RED, RED, &first );
    ok &= expect( "match", 1, GREEN, GREEN, &first );
    cases++; wrong += !ok;

    run( only_b, VK_NULL_HANDLE, 2 );
    ok = expect( "both-unused", 0, BLUE, BLUE, &first );
    ok &= expect( "both-unused", 1, GREEN, GREEN, &first );
    cases++; wrong += !ok;

    run( both, VK_NULL_HANDLE, 1 );
    ok = expect( "pass-lacks", 0, RED, RED, &first );
    ok &= expect( "pass-lacks", 1, BLUE, BLUE, &first );
    cases++; wrong += !ok;

    run( only_a, VK_NULL_HANDLE, 3 );
    ok = expect( "pipeline-lacks", 0, RED, RED, &first );
    ok &= expect( "pipeline-lacks", 1, BLUE, BLUE, &first );
    cases++; wrong += !ok;

    run( only_a_quiet, VK_NULL_HANDLE, 3 );
    ok = expect( "pipeline-lacks-unwritten", 0, RED, RED, &first );
    ok &= expect( "pipeline-lacks-unwritten", 1, BLUE, BLUE, &first );
    cases++; wrong += !ok;

    run( both, only_a, 3 );
    ok = expect( "alternate", 0, RED, RED, &first );
    ok &= expect( "alternate", 1, GREEN, GREEN, &first );
    cases++; wrong += !ok;

    printf( "vk unused rt: %u cases, %u wrong\n", cases, wrong );
    fflush( stdout );
    return wrong ? 1 : 0;
}
