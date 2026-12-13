// Makes pipelines on KosmicKrisp from SPIR-V files, loading the driver directly (no Vulkan
// loader), so that KK_DEBUG=msl prints the Metal source KosmicKrisp makes for them.
// check-msl-determinism.sh runs it twice and compares the source.
//
//   kk_msl_test <libvulkan_kosmickrisp.dylib> <shader.spv>...
//
// A .comp.spv makes a compute pipeline; a .vert.spv with the .frag.spv after it make a render
// pipeline (one RGBA8 attachment, dynamic rendering). Each shader's entry point is "main"; a
// compute shader may have one storage buffer at set 0 binding 0 and a uniform buffer at binding 1,
// a fragment shader a combined image sampler at set 0 binding 2 and a uniform buffer at binding 1.
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan.h>

static PFN_vkGetInstanceProcAddr gipa;
#define LOAD(inst, name) PFN_##name name = (PFN_##name)gipa(inst, #name)

static uint32_t *load(const char *path, size_t *size)
{
   FILE *f = fopen(path, "rb");
   if (!f) { perror(path); exit(2); }
   fseek(f, 0, SEEK_END);
   *size = ftell(f);
   rewind(f);
   uint32_t *code = malloc(*size);
   if (fread(code, 1, *size, f) != *size) { perror(path); exit(2); }
   fclose(f);
   return code;
}

static int ends_with(const char *s, const char *suffix)
{
   size_t n = strlen(s), m = strlen(suffix);
   return n >= m && !strcmp(s + n - m, suffix);
}

int main(int argc, char **argv)
{
   if (argc < 3) { fprintf(stderr, "usage: %s <driver.dylib> <shader.spv>...\n", argv[0]); return 2; }
   void *lib = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
   if (!lib) { fprintf(stderr, "%s\n", dlerror()); return 2; }
   gipa = (PFN_vkGetInstanceProcAddr)dlsym(lib, "vk_icdGetInstanceProcAddr");
   if (!gipa) { fprintf(stderr, "no vk_icdGetInstanceProcAddr\n"); return 2; }
   typedef VkResult (*negotiate_fn)(uint32_t *);
   negotiate_fn negotiate = (negotiate_fn)dlsym(lib, "vk_icdNegotiateLoaderICDInterfaceVersion");
   if (negotiate) { uint32_t v = 5; negotiate(&v); }

   LOAD(NULL, vkCreateInstance);
   VkApplicationInfo ai = {VK_STRUCTURE_TYPE_APPLICATION_INFO, .apiVersion = VK_API_VERSION_1_3};
   VkInstanceCreateInfo ici = {VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &ai};
   VkInstance inst;
   if (vkCreateInstance(&ici, NULL, &inst)) { fprintf(stderr, "vkCreateInstance failed\n"); return 1; }
   LOAD(inst, vkEnumeratePhysicalDevices);
   LOAD(inst, vkCreateDevice);
   LOAD(inst, vkGetDeviceProcAddr);
   uint32_t count = 1;
   VkPhysicalDevice pd;
   if (vkEnumeratePhysicalDevices(inst, &count, &pd) < 0 || count == 0) { fprintf(stderr, "no GPU\n"); return 1; }
   float prio = 1;
   VkDeviceQueueCreateInfo q = {VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO, .queueCount = 1, .pQueuePriorities = &prio};
   VkPhysicalDeviceVulkan13Features f13 = {VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES, .dynamicRendering = VK_TRUE};
   VkDeviceCreateInfo dci = {VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, .pNext = &f13, .queueCreateInfoCount = 1, .pQueueCreateInfos = &q};
   VkDevice dev;
   if (vkCreateDevice(pd, &dci, NULL, &dev)) { fprintf(stderr, "vkCreateDevice failed\n"); return 1; }
#define DLOAD(name) PFN_##name name = (PFN_##name)vkGetDeviceProcAddr(dev, #name)
   DLOAD(vkCreateDescriptorSetLayout);
   DLOAD(vkCreatePipelineLayout);
   DLOAD(vkCreateShaderModule);
   DLOAD(vkCreateComputePipelines);
   DLOAD(vkCreateGraphicsPipelines);
   DLOAD(vkDestroyPipeline);
   DLOAD(vkDestroyDevice);

   VkDescriptorSetLayoutBinding b[3] = {
      {0, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_ALL},
      {1, VK_DESCRIPTOR_TYPE_UNIFORM_BUFFER, 1, VK_SHADER_STAGE_ALL},
      {2, VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER, 1, VK_SHADER_STAGE_ALL},
   };
   VkDescriptorSetLayoutCreateInfo dl = {VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO, .bindingCount = 3, .pBindings = b};
   VkDescriptorSetLayout dsl;
   vkCreateDescriptorSetLayout(dev, &dl, NULL, &dsl);
   VkPushConstantRange pr = {VK_SHADER_STAGE_ALL, 0, 16};
   VkPipelineLayoutCreateInfo pl = {VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO, .setLayoutCount = 1, .pSetLayouts = &dsl,
                                    .pushConstantRangeCount = 1, .pPushConstantRanges = &pr};
   VkPipelineLayout layout;
   vkCreatePipelineLayout(dev, &pl, NULL, &layout);

   int made = 0;
   for (int i = 2; i < argc; i++) {
      size_t size;
      uint32_t *code = load(argv[i], &size);
      VkShaderModuleCreateInfo smi = {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize = size, .pCode = code};
      VkShaderModule sm;
      vkCreateShaderModule(dev, &smi, NULL, &sm);
      VkPipeline p;
      if (ends_with(argv[i], ".comp.spv")) {
         VkComputePipelineCreateInfo cp = {VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO, .layout = layout};
         cp.stage = (VkPipelineShaderStageCreateInfo){VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
                                                      .stage = VK_SHADER_STAGE_COMPUTE_BIT, .module = sm, .pName = "main"};
         if (vkCreateComputePipelines(dev, VK_NULL_HANDLE, 1, &cp, NULL, &p)) { fprintf(stderr, "%s failed\n", argv[i]); return 1; }
      } else if (ends_with(argv[i], ".vert.spv") && i + 1 < argc) {
         size_t fsize;
         uint32_t *fcode = load(argv[++i], &fsize);
         VkShaderModuleCreateInfo fmi = {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO, .codeSize = fsize, .pCode = fcode};
         VkShaderModule fm;
         vkCreateShaderModule(dev, &fmi, NULL, &fm);
         VkPipelineShaderStageCreateInfo st[2] = {
            {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_VERTEX_BIT, .module = sm, .pName = "main"},
            {VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO, .stage = VK_SHADER_STAGE_FRAGMENT_BIT, .module = fm, .pName = "main"},
         };
         VkFormat fmt = VK_FORMAT_R8G8B8A8_UNORM;
         VkPipelineRenderingCreateInfo ri = {VK_STRUCTURE_TYPE_PIPELINE_RENDERING_CREATE_INFO, .colorAttachmentCount = 1,
                                             .pColorAttachmentFormats = &fmt};
         VkPipelineVertexInputStateCreateInfo vi = {VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO};
         VkPipelineInputAssemblyStateCreateInfo ia = {VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,
                                                      .topology = VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST};
         VkPipelineViewportStateCreateInfo vp = {VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO, .viewportCount = 1, .scissorCount = 1};
         VkPipelineRasterizationStateCreateInfo rs = {VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO, .lineWidth = 1};
         VkPipelineMultisampleStateCreateInfo ms = {VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,
                                                    .rasterizationSamples = VK_SAMPLE_COUNT_1_BIT};
         VkPipelineColorBlendAttachmentState ba = {.colorWriteMask = 0xf};
         VkPipelineColorBlendStateCreateInfo cb = {VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO, .attachmentCount = 1,
                                                   .pAttachments = &ba};
         VkDynamicState ds[2] = {VK_DYNAMIC_STATE_VIEWPORT, VK_DYNAMIC_STATE_SCISSOR};
         VkPipelineDynamicStateCreateInfo dy = {VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO, .dynamicStateCount = 2,
                                                .pDynamicStates = ds};
         VkGraphicsPipelineCreateInfo gp = {VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO, .pNext = &ri, .stageCount = 2,
                                            .pStages = st, .pVertexInputState = &vi, .pInputAssemblyState = &ia,
                                            .pViewportState = &vp, .pRasterizationState = &rs, .pMultisampleState = &ms,
                                            .pColorBlendState = &cb, .pDynamicState = &dy, .layout = layout};
         if (vkCreateGraphicsPipelines(dev, VK_NULL_HANDLE, 1, &gp, NULL, &p)) { fprintf(stderr, "%s failed\n", argv[i]); return 1; }
      } else {
         fprintf(stderr, "skipped %s (not .comp.spv, or a .vert.spv without a .frag.spv after it)\n", argv[i]);
         continue;
      }
      vkDestroyPipeline(dev, p, NULL);
      made++;
   }
   vkDestroyDevice(dev, NULL);
   printf("made %d pipelines\n", made);
   return 0;
}
