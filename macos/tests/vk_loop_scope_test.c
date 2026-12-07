/*
 * Loop-carried variable scoping test for KosmicKrisp (Mesa patch 0010):
 * verifies that registers declared in narrowed lexical scopes still preserve
 * their values across loop iterations, including variables with no write
 * outside the loop and variables inside nested loops/branches.
 *
 *   vk_loop_scope_test [path/to/libvulkan_kosmickrisp.dylib]
 *
 * Runs a single headless compute dispatch with three cases (vk_loop_scope_test.comp):
 *   1. basic: loop-carried accumulator initialized before the loop.
 *   2. uninit_loop: loop-carried variable initialized only on i == 0 inside the
 *      loop and read on subsequent iterations (all uses inside the loop body).
 *   3. nested_if_loop: loop-carried variable used only inside an if-block inside
 *      nested loops, with no initialization before either loop.
 *
 * Exits 0 when all 3 cases match the CPU reference, 1 on mismatch, 2 on Vulkan error.
 *
 * Built with:
 *   macOS: clang -O2 -Wall -I<mesa>/include -o vk_loop_scope_test vk_loop_scope_test.c
 *   mingw: x86_64-w64-mingw32-clang -O2 -Wall -I<mesa>/include -o vk_loop_scope_test.exe vk_loop_scope_test.c
 */
#ifdef _WIN32
#include <windows.h>
#else
#include <dlfcn.h>
#endif
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>

#include "vk_loop_scope_test_comp.h"

#define FUNCS(X) \
    X(vkDestroyInstance) X(vkEnumeratePhysicalDevices) \
    X(vkGetPhysicalDeviceQueueFamilyProperties) X(vkGetPhysicalDeviceMemoryProperties) \
    X(vkCreateDevice) X(vkDestroyDevice) X(vkGetDeviceQueue) \
    X(vkCreateCommandPool) X(vkAllocateCommandBuffers) \
    X(vkBeginCommandBuffer) X(vkEndCommandBuffer) X(vkQueueSubmit) X(vkQueueWaitIdle) \
    X(vkCreateBuffer) X(vkGetBufferMemoryRequirements) X(vkAllocateMemory) \
    X(vkBindBufferMemory) X(vkMapMemory) X(vkCreateShaderModule) \
    X(vkCreateDescriptorSetLayout) X(vkCreatePipelineLayout) \
    X(vkCreateDescriptorPool) X(vkAllocateDescriptorSets) X(vkUpdateDescriptorSets) \
    X(vkCreateComputePipelines) X(vkCmdBindPipeline) X(vkCmdBindDescriptorSets) \
    X(vkCmdDispatch)

#define DECLARE(f) static PFN_##f f;
FUNCS(DECLARE)
static PFN_vkCreateInstance vkCreateInstance;

struct data_buf {
    uint32_t count;
    uint32_t outer_count;
    uint32_t inner_count;
    uint32_t seed;
    uint32_t flag;
    uint32_t out_basic;
    uint32_t out_uninit_loop;
    uint32_t out_nested_if_loop;
};

static void __attribute__((noreturn)) fail(const char *what, int res)
{
    printf("vk loop scope: %s failed: %d\n", what, res);
    fflush(stdout);
    exit(2);
}

static PFN_vkGetInstanceProcAddr load_vulkan_gipa(const char *lib_path)
{
#ifdef _WIN32
    HMODULE mod = LoadLibraryA(lib_path ? lib_path : "vulkan-1.dll");
    if (!mod) fail("LoadLibraryA", (int)GetLastError());
    PFN_vkGetInstanceProcAddr gipa =
        (PFN_vkGetInstanceProcAddr)(void *)GetProcAddress(mod, "vkGetInstanceProcAddr");
    if (!gipa) fail("GetProcAddress(vkGetInstanceProcAddr)", 0);
    return gipa;
#else
    const char *path = lib_path ? lib_path : getenv("VK_DRIVER_LIB");
    if (!path) path = "libvulkan.1.dylib";
    void *mod = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (!mod) {
        fprintf(stderr, "dlopen(%s): %s\n", path, dlerror());
        fail("dlopen", 0);
    }
    PFN_vkGetInstanceProcAddr gipa =
        (PFN_vkGetInstanceProcAddr)dlsym(mod, "vkGetInstanceProcAddr");
    if (!gipa)
        gipa = (PFN_vkGetInstanceProcAddr)dlsym(mod, "vk_icdGetInstanceProcAddr");
    if (!gipa) fail("dlsym(vkGetInstanceProcAddr)", 0);
    return gipa;
#endif
}

static void compute_expected(const struct data_buf *in,
                             uint32_t *exp_basic,
                             uint32_t *exp_uninit_loop,
                             uint32_t *exp_nested_if_loop)
{
    uint32_t acc = in->seed;
    for (uint32_t i = 0; i < in->count; ++i)
        acc = acc * 3u + (i + 1u);
    *exp_basic = acc;

    uint32_t carried = 0u, sum = 0u;
    for (uint32_t i = 0; i < in->count; ++i) {
        if (i == 0u) {
            carried = in->seed + 5u;
        } else {
            sum += carried;
            carried = carried * 3u + i;
        }
    }
    *exp_uninit_loop = sum;

    uint32_t nested_carried = 0u, nested_sum = 0u;
    for (uint32_t outer = 0; outer < in->outer_count; ++outer) {
        for (uint32_t inner = 0; inner < in->inner_count; ++inner) {
            if (in->flag != 0u) {
                if (outer == 0u && inner == 0u) {
                    nested_carried = in->seed + 7u;
                } else {
                    nested_sum += nested_carried;
                    nested_carried = nested_carried + outer * 17u + inner + 1u;
                }
            }
        }
    }
    *exp_nested_if_loop = nested_sum;
}

int main(int argc, char **argv)
{
    const char *lib_path = argc > 1 ? argv[1] : NULL;
    PFN_vkGetInstanceProcAddr gipa = load_vulkan_gipa(lib_path);

    vkCreateInstance = (PFN_vkCreateInstance)gipa(NULL, "vkCreateInstance");
    if (!vkCreateInstance) fail("load vkCreateInstance", 0);

    VkApplicationInfo app = { VK_STRUCTURE_TYPE_APPLICATION_INFO };
    app.pApplicationName = "vk_loop_scope_test";
    app.apiVersion = VK_API_VERSION_1_1;

    VkInstanceCreateInfo ici = { VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO };
    ici.pApplicationInfo = &app;

    VkInstance inst = VK_NULL_HANDLE;
    VkResult res = vkCreateInstance(&ici, NULL, &inst);
    if (res != VK_SUCCESS) fail("vkCreateInstance", res);

#define LOAD(f) if (!(f = (PFN_##f)gipa(inst, #f))) fail("load " #f, 0);
    FUNCS(LOAD)
#undef LOAD

    uint32_t pd_count = 0;
    if ((res = vkEnumeratePhysicalDevices(inst, &pd_count, NULL)) || pd_count == 0)
        fail("vkEnumeratePhysicalDevices", res);
    VkPhysicalDevice *pds = calloc(pd_count, sizeof(*pds));
    if ((res = vkEnumeratePhysicalDevices(inst, &pd_count, pds)))
        fail("vkEnumeratePhysicalDevices(list)", res);
    VkPhysicalDevice pd = pds[0];
    free(pds);

    uint32_t qf_count = 0;
    vkGetPhysicalDeviceQueueFamilyProperties(pd, &qf_count, NULL);
    VkQueueFamilyProperties *qfs = calloc(qf_count, sizeof(*qfs));
    vkGetPhysicalDeviceQueueFamilyProperties(pd, &qf_count, qfs);
    uint32_t qf = UINT32_MAX;
    for (uint32_t i = 0; i < qf_count; ++i) {
        if (qfs[i].queueFlags & VK_QUEUE_COMPUTE_BIT) {
            qf = i;
            break;
        }
    }
    free(qfs);
    if (qf == UINT32_MAX) fail("find compute queue", 0);

    float prio = 1.0f;
    VkDeviceQueueCreateInfo qci = { VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO };
    qci.queueFamilyIndex = qf;
    qci.queueCount = 1;
    qci.pQueuePriorities = &prio;

    VkDeviceCreateInfo dci = { VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO };
    dci.queueCreateInfoCount = 1;
    dci.pQueueCreateInfos = &qci;

    VkDevice dev = VK_NULL_HANDLE;
    if ((res = vkCreateDevice(pd, &dci, NULL, &dev))) fail("vkCreateDevice", res);

    VkQueue queue = VK_NULL_HANDLE;
    vkGetDeviceQueue(dev, qf, 0, &queue);

    VkPhysicalDeviceMemoryProperties mem_props;
    vkGetPhysicalDeviceMemoryProperties(pd, &mem_props);

    VkBufferCreateInfo bci = { VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO };
    bci.size = sizeof(struct data_buf);
    bci.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT;

    VkBuffer buf = VK_NULL_HANDLE;
    if ((res = vkCreateBuffer(dev, &bci, NULL, &buf))) fail("vkCreateBuffer", res);

    VkMemoryRequirements req;
    vkGetBufferMemoryRequirements(dev, buf, &req);
    VkMemoryPropertyFlags want =
        VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
    uint32_t mem_idx = UINT32_MAX;
    for (uint32_t i = 0; i < mem_props.memoryTypeCount; ++i) {
        if ((req.memoryTypeBits & (1u << i)) &&
            (mem_props.memoryTypes[i].propertyFlags & want) == want) {
            mem_idx = i;
            break;
        }
    }
    if (mem_idx == UINT32_MAX) fail("find host-visible memory", 0);

    VkMemoryAllocateInfo mai = { VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO };
    mai.allocationSize = req.size;
    mai.memoryTypeIndex = mem_idx;

    VkDeviceMemory mem = VK_NULL_HANDLE;
    if ((res = vkAllocateMemory(dev, &mai, NULL, &mem))) fail("vkAllocateMemory", res);
    if ((res = vkBindBufferMemory(dev, buf, mem, 0))) fail("vkBindBufferMemory", res);

    struct data_buf *data = NULL;
    if ((res = vkMapMemory(dev, mem, 0, sizeof(*data), 0, (void **)&data)))
        fail("vkMapMemory", res);

    memset(data, 0, sizeof(*data));
    data->count = 8u;
    data->outer_count = 4u;
    data->inner_count = 5u;
    data->seed = 13u;
    data->flag = 1u;

    VkShaderModuleCreateInfo smci = { VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO };
    smci.codeSize = sizeof(loop_scope_comp);
    smci.pCode = loop_scope_comp;

    VkShaderModule sm = VK_NULL_HANDLE;
    if ((res = vkCreateShaderModule(dev, &smci, NULL, &sm))) fail("vkCreateShaderModule", res);

    VkDescriptorSetLayoutBinding binding = { 0 };
    binding.binding = 0;
    binding.descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
    binding.descriptorCount = 1;
    binding.stageFlags = VK_SHADER_STAGE_COMPUTE_BIT;

    VkDescriptorSetLayoutCreateInfo dslci = { VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO };
    dslci.bindingCount = 1;
    dslci.pBindings = &binding;

    VkDescriptorSetLayout dsl = VK_NULL_HANDLE;
    if ((res = vkCreateDescriptorSetLayout(dev, &dslci, NULL, &dsl)))
        fail("vkCreateDescriptorSetLayout", res);

    VkPipelineLayoutCreateInfo plci = { VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO };
    plci.setLayoutCount = 1;
    plci.pSetLayouts = &dsl;

    VkPipelineLayout pl = VK_NULL_HANDLE;
    if ((res = vkCreatePipelineLayout(dev, &plci, NULL, &pl)))
        fail("vkCreatePipelineLayout", res);

    VkComputePipelineCreateInfo cpci = { VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO };
    cpci.stage.sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO;
    cpci.stage.stage = VK_SHADER_STAGE_COMPUTE_BIT;
    cpci.stage.module = sm;
    cpci.stage.pName = "main";
    cpci.layout = pl;

    VkPipeline pipe = VK_NULL_HANDLE;
    if ((res = vkCreateComputePipelines(dev, VK_NULL_HANDLE, 1, &cpci, NULL, &pipe)))
        fail("vkCreateComputePipelines", res);

    VkDescriptorPoolSize pool_size = { VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1 };
    VkDescriptorPoolCreateInfo dpci = { VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO };
    dpci.maxSets = 1;
    dpci.poolSizeCount = 1;
    dpci.pPoolSizes = &pool_size;

    VkDescriptorPool dp = VK_NULL_HANDLE;
    if ((res = vkCreateDescriptorPool(dev, &dpci, NULL, &dp)))
        fail("vkCreateDescriptorPool", res);

    VkDescriptorSetAllocateInfo dsai = { VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO };
    dsai.descriptorPool = dp;
    dsai.descriptorSetCount = 1;
    dsai.pSetLayouts = &dsl;

    VkDescriptorSet ds = VK_NULL_HANDLE;
    if ((res = vkAllocateDescriptorSets(dev, &dsai, &ds)))
        fail("vkAllocateDescriptorSets", res);

    VkDescriptorBufferInfo dbi = { buf, 0, sizeof(*data) };
    VkWriteDescriptorSet wds = { VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET };
    wds.dstSet = ds;
    wds.dstBinding = 0;
    wds.descriptorCount = 1;
    wds.descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER;
    wds.pBufferInfo = &dbi;
    vkUpdateDescriptorSets(dev, 1, &wds, 0, NULL);

    VkCommandPoolCreateInfo cmdpci = { VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO };
    cmdpci.queueFamilyIndex = qf;
    VkCommandPool cp = VK_NULL_HANDLE;
    if ((res = vkCreateCommandPool(dev, &cmdpci, NULL, &cp))) fail("vkCreateCommandPool", res);

    VkCommandBufferAllocateInfo cbai = { VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO };
    cbai.commandPool = cp;
    cbai.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
    cbai.commandBufferCount = 1;
    VkCommandBuffer cb = VK_NULL_HANDLE;
    if ((res = vkAllocateCommandBuffers(dev, &cbai, &cb)))
        fail("vkAllocateCommandBuffers", res);

    VkCommandBufferBeginInfo cbbi = { VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO };
    cbbi.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
    if ((res = vkBeginCommandBuffer(cb, &cbbi))) fail("vkBeginCommandBuffer", res);
    vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pipe);
    vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pl, 0, 1, &ds, 0, NULL);
    vkCmdDispatch(cb, 1, 1, 1);
    if ((res = vkEndCommandBuffer(cb))) fail("vkEndCommandBuffer", res);

    VkSubmitInfo si = { VK_STRUCTURE_TYPE_SUBMIT_INFO };
    si.commandBufferCount = 1;
    si.pCommandBuffers = &cb;
    if ((res = vkQueueSubmit(queue, 1, &si, VK_NULL_HANDLE))) fail("vkQueueSubmit", res);
    if ((res = vkQueueWaitIdle(queue))) fail("vkQueueWaitIdle", res);

    uint32_t exp_basic = 0, exp_uninit = 0, exp_nested = 0;
    compute_expected(data, &exp_basic, &exp_uninit, &exp_nested);

    int wrong = 0;
    if (data->out_basic != exp_basic) {
        printf("vk loop scope: basic: got %u, expected %u\n", data->out_basic, exp_basic);
        wrong++;
    } else {
        printf("vk loop scope: basic: OK (%u)\n", data->out_basic);
    }
    if (data->out_uninit_loop != exp_uninit) {
        printf("vk loop scope: uninit_loop: got %u, expected %u\n",
               data->out_uninit_loop, exp_uninit);
        wrong++;
    } else {
        printf("vk loop scope: uninit_loop: OK (%u)\n", data->out_uninit_loop);
    }
    if (data->out_nested_if_loop != exp_nested) {
        printf("vk loop scope: nested_if_loop: got %u, expected %u\n",
               data->out_nested_if_loop, exp_nested);
        wrong++;
    } else {
        printf("vk loop scope: nested_if_loop: OK (%u)\n", data->out_nested_if_loop);
    }

    printf("vk loop scope: 3 cases, %d wrong\n", wrong);
    vkDestroyDevice(dev, NULL);
    vkDestroyInstance(inst, NULL);
    return wrong ? 1 : 0;
}
