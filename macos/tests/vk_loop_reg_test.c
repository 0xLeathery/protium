/*
 * A value a loop carries from one pass to the next, with nothing set before the loop: is it kept?
 *
 *   vk_loop_reg_test.exe
 *
 * One compute invocation runs a loop that reads, under a condition, a value the previous pass set
 * ("last" in vk_loop_reg_test.comp), as a float, a uint and a vec2. With no value before the loop,
 * NIR's loop-header phi has an undef source from before the loop, nir_convert_from_ssa adds no copy
 * for it, and every load and store of the register is inside the loop. A Metal source that declares
 * that register inside the loop body starts it afresh at every pass (undefined in MSL, though Apple's
 * compiler kept the value on an M4 Pro). check-wave5 item 35 runs this with MESA_KK_DEBUG=msl and
 * checks the printed source with msl_loop_check.py as well as the values.
 *
 * Prints one line a value, then "loop test: 3 cases, N wrong". Exits 0 when none is wrong.
 * Built with the mingw compiler, x86_64: -I<mesa>/include (vulkan/vulkan.h). The shader is compiled
 * into the header with glslangValidator -V --target-env vulkan1.3 --vn vk_loop_reg_comp.
 */
#include <windows.h>
#include <stdio.h>
#include <string.h>
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.h>
#include "vk_loop_reg_test_comp.h"
#define F(X) X(vkCreateInstance) X(vkEnumeratePhysicalDevices) X(vkGetPhysicalDeviceMemoryProperties) X(vkCreateDevice) \
 X(vkGetDeviceQueue) X(vkCreateCommandPool) X(vkAllocateCommandBuffers) X(vkBeginCommandBuffer) X(vkEndCommandBuffer) \
 X(vkQueueSubmit) X(vkQueueWaitIdle) X(vkCreateBuffer) X(vkGetBufferMemoryRequirements) X(vkAllocateMemory) \
 X(vkBindBufferMemory) X(vkMapMemory) X(vkCreateShaderModule) X(vkCreateDescriptorSetLayout) X(vkCreatePipelineLayout) \
 X(vkCreateComputePipelines) X(vkCreateDescriptorPool) X(vkAllocateDescriptorSets) X(vkUpdateDescriptorSets) \
 X(vkCmdBindPipeline) X(vkCmdBindDescriptorSets) X(vkCmdDispatch)
#define D(n) static PFN_##n p##n;
F(D)
#define CK(x) do { VkResult r_ = (x); if (r_) { printf("loop test: %s failed %d\n", #x, r_); return 2; } } while (0)
int main(void)
{
    HMODULE m = LoadLibraryA("vulkan-1.dll");
    if (!m) { printf("loop test: no vulkan-1.dll\n"); return 2; }
    PFN_vkGetInstanceProcAddr gipa = (PFN_vkGetInstanceProcAddr)GetProcAddress(m, "vkGetInstanceProcAddr");
    pvkCreateInstance = (PFN_vkCreateInstance)gipa(NULL, "vkCreateInstance");
    VkApplicationInfo ai = { VK_STRUCTURE_TYPE_APPLICATION_INFO, .apiVersion = VK_API_VERSION_1_3 };
    VkInstanceCreateInfo ici = { VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &ai };
    VkInstance inst; CK(pvkCreateInstance(&ici, NULL, &inst));
#define L(n) p##n = (PFN_##n)gipa(inst, #n);
    F(L)
    uint32_t c = 1; VkPhysicalDevice pd; pvkEnumeratePhysicalDevices(inst, &c, &pd);
    float pr = 1; VkDeviceQueueCreateInfo q = { VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, .queueCount = 1, .pQueuePriorities = &pr };
    VkDeviceCreateInfo dci = { VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, .queueCreateInfoCount = 1, .pQueueCreateInfos = &q };
    VkDevice dev; CK(pvkCreateDevice(pd, &dci, NULL, &dev));
    VkQueue qu; pvkGetDeviceQueue(dev, 0, 0, &qu);
    VkBufferCreateInfo bci = { VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = 4096, .usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT };
    VkBuffer buf; CK(pvkCreateBuffer(dev, &bci, NULL, &buf));
    VkMemoryRequirements mr; pvkGetBufferMemoryRequirements(dev, buf, &mr);
    VkPhysicalDeviceMemoryProperties mp; pvkGetPhysicalDeviceMemoryProperties(pd, &mp);
    uint32_t ti = 0; for (; ti < mp.memoryTypeCount; ti++) if ((mr.memoryTypeBits & (1u << ti)) && (mp.memoryTypes[ti].propertyFlags & 6) == 6) break;
    VkMemoryAllocateInfo mai = { VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO, .allocationSize = mr.size, .memoryTypeIndex = ti };
    VkDeviceMemory mem; CK(pvkAllocateMemory(dev, &mai, NULL, &mem)); CK(pvkBindBufferMemory(dev, buf, mem, 0));
    uint32_t *p; CK(pvkMapMemory(dev, mem, 0, 4096, 0, (void **)&p));
    memset(p, 0, 4096);
    uint32_t n = 8; p[0] = n; float expect = 0;
    for (uint32_t i = 0; i < 64; i++) { p[1 + i] = i > 0; ((float *)p)[65 + i] = (float)(i + 1); }
    for (uint32_t i = 1; i < n; i++) expect += (float)i;
    VkShaderModuleCreateInfo smi = { VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize = sizeof(vk_loop_reg_comp), .pCode = vk_loop_reg_comp };
    VkShaderModule sm; CK(pvkCreateShaderModule(dev, &smi, NULL, &sm));
    VkDescriptorSetLayoutBinding b = { 0, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_COMPUTE_BIT };
    VkDescriptorSetLayoutCreateInfo dli = { VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO, .bindingCount = 1, .pBindings = &b };
    VkDescriptorSetLayout dl; CK(pvkCreateDescriptorSetLayout(dev, &dli, NULL, &dl));
    VkPipelineLayoutCreateInfo pli = { VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO, .setLayoutCount = 1, .pSetLayouts = &dl };
    VkPipelineLayout pl; CK(pvkCreatePipelineLayout(dev, &pli, NULL, &pl));
    VkComputePipelineCreateInfo cpi = { VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,
        .stage = { VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_COMPUTE_BIT, .module = sm, .pName = "main" }, .layout = pl };
    VkPipeline pipe; CK(pvkCreateComputePipelines(dev, VK_NULL_HANDLE, 1, &cpi, NULL, &pipe));
    VkDescriptorPoolSize ps = { VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1 };
    VkDescriptorPoolCreateInfo dpi = { VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO, .maxSets = 1, .poolSizeCount = 1, .pPoolSizes = &ps };
    VkDescriptorPool dp; CK(pvkCreateDescriptorPool(dev, &dpi, NULL, &dp));
    VkDescriptorSetAllocateInfo dsa = { VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO, .descriptorPool = dp, .descriptorSetCount = 1, .pSetLayouts = &dl };
    VkDescriptorSet ds; CK(pvkAllocateDescriptorSets(dev, &dsa, &ds));
    VkDescriptorBufferInfo dbi = { buf, 0, 4096 };
    VkWriteDescriptorSet w = { VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = ds, .descriptorCount = 1, .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .pBufferInfo = &dbi };
    pvkUpdateDescriptorSets(dev, 1, &w, 0, NULL);
    VkCommandPoolCreateInfo cpci = { VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO };
    VkCommandPool cp; CK(pvkCreateCommandPool(dev, &cpci, NULL, &cp));
    VkCommandBufferAllocateInfo cba = { VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, .commandPool = cp, .commandBufferCount = 1 };
    VkCommandBuffer cb; CK(pvkAllocateCommandBuffers(dev, &cba, &cb));
    VkCommandBufferBeginInfo bi = { VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO };
    pvkBeginCommandBuffer(cb, &bi);
    pvkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pipe);
    pvkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pl, 0, 1, &ds, 0, NULL);
    pvkCmdDispatch(cb, 1, 1, 1);
    pvkEndCommandBuffer(cb);
    VkSubmitInfo si = { VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &cb };
    CK(pvkQueueSubmit(qu, 1, &si, VK_NULL_HANDLE)); CK(pvkQueueWaitIdle(qu));
    float e[3] = { expect, (float)(3 * (n - 1)), 2 * expect }; int bad = 0;
    for (int k = 0; k < 3; k++) {
        float got = ((float *)p)[129 + k];
        printf("loop test: value %d carried between passes %s (got %g, expected %g)\n", k, got == e[k] ? "kept" : "LOST", got, e[k]);
        bad += got != e[k];
    }
    printf("loop test: 3 cases, %d wrong\n", bad);
    return bad != 0;
}
