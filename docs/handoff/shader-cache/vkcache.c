// Native test: makes N compute pipelines on KosmicKrisp, then tears the device down.
#include <vulkan/vulkan.h>
#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv) {
   int n = argc > 1 ? atoi(argv[1]) : 40;
   VkInstanceCreateInfo ici = {VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
   ici.flags = VK_INSTANCE_CREATE_ENUMERATE_PORTABILITY_BIT_KHR;
   const char *ext[] = {VK_KHR_PORTABILITY_ENUMERATION_EXTENSION_NAME};
   ici.enabledExtensionCount = 1; ici.ppEnabledExtensionNames = ext;
   VkApplicationInfo ai = {VK_STRUCTURE_TYPE_APPLICATION_INFO}; ai.apiVersion = VK_API_VERSION_1_3; ici.pApplicationInfo = &ai;
   VkInstance inst; if (vkCreateInstance(&ici, NULL, &inst)) return 1;
   uint32_t c = 1; VkPhysicalDevice pd; vkEnumeratePhysicalDevices(inst, &c, &pd);
   float prio = 1; VkDeviceQueueCreateInfo q = {VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, .queueCount = 1, .pQueuePriorities = &prio};
   VkDeviceCreateInfo dci = {VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, .queueCreateInfoCount = 1, .pQueueCreateInfos = &q};
   VkDevice dev; if (vkCreateDevice(pd, &dci, NULL, &dev)) return 2;
   VkDescriptorSetLayoutBinding b = {0, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_COMPUTE_BIT};
   VkDescriptorSetLayoutCreateInfo dl = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO, .bindingCount = 1, .pBindings = &b};
   VkDescriptorSetLayout dsl; vkCreateDescriptorSetLayout(dev, &dl, NULL, &dsl);
   VkPushConstantRange pr = {VK_SHADER_STAGE_COMPUTE_BIT, 0, 4};
   VkPipelineLayoutCreateInfo pl = {VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO, .setLayoutCount = 1, .pSetLayouts = &dsl, .pushConstantRangeCount = 1, .pPushConstantRanges = &pr};
   VkPipelineLayout layout; vkCreatePipelineLayout(dev, &pl, NULL, &layout);
   for (int i = 0; i < n; i++) {
      char name[64]; snprintf(name, sizeof(name), "cs%d.spv", i % 40);
      FILE *f = fopen(name, "rb"); fseek(f, 0, SEEK_END); long sz = ftell(f); rewind(f);
      uint32_t *code = malloc(sz); fread(code, 1, sz, f); fclose(f);
      VkShaderModuleCreateInfo sm = {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize = sz, .pCode = code};
      VkComputePipelineCreateInfo cp = {VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO};
      cp.stage = (VkPipelineShaderStageCreateInfo){VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .pNext = &sm, .stage = VK_SHADER_STAGE_COMPUTE_BIT, .pName = "main"};
      cp.layout = layout;
      VkPipeline p; if (vkCreateComputePipelines(dev, VK_NULL_HANDLE, 1, &cp, NULL, &p)) { printf("pipeline %d failed\n", i); return 3; }
      vkDestroyPipeline(dev, p, NULL); free(code);
   }
   vkDestroyPipelineLayout(dev, layout, NULL); vkDestroyDescriptorSetLayout(dev, dsl, NULL);
   vkDestroyDevice(dev, NULL); vkDestroyInstance(inst, NULL);
   printf("made %d pipelines\n", n);
   return 0;
}
