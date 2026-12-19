// Exercise the patched bridge through its public functions in fresh processes.
#import <Metal/Metal.h>
#include "mtl_compiler.m"
#include <assert.h>
#include <string.h>

// Metal returned NSError on changed descriptors on the test Mac.
// Exercise the no-error nil path separately without passing a fake to Metal.
@interface EmptyArchive : NSObject
@end

@implementation EmptyArchive
- (id<MTLComputePipelineState>)newComputePipelineStateWithDescriptor:(MTL4ComputePipelineDescriptor *)desc
                                                               error:(NSError **)error
{
   return nil;
}
@end

static void check_clean_miss(void)
{
   MTL4CompilerTaskOptions *options = [MTL4CompilerTaskOptions new];
   options.lookupArchives = @[(id)[EmptyArchive new]];
   struct archive_probe probe = probe_archives(options, [MTL4ComputePipelineDescriptor new], nil);
   assert(probe.enabled && !probe.hits && probe.misses == 1 && !probe.errors);
}

int main(int argc, char **argv)
{
   @autoreleasepool {
      assert(argc == 3);
      bool write = strcmp(argv[1], "write") == 0;
      bool changed = strcmp(argv[1], "changed") == 0;
      if (write)
         check_clean_miss();
      mtl_device *device = (void *)MTLCreateSystemDefaultDevice();
      assert(device);
      mtl_pipeline_serializer *serializer = mtl_new_pipeline_serializer(device);
      assert(serializer);
      mtl_compiler *compiler = mtl_new_compiler(device, serializer);
      assert(compiler);
      if (!write) {
         mtl_archive *archive = mtl_new_archive(device, argv[2]);
         assert(archive);
         mtl_compiler_set_lookup_archives(compiler, &archive, 1);
         [(id)archive release];
      }

      const char *src =
         "#include <metal_stdlib>\nusing namespace metal;\n"
         "kernel void k(device uint *p [[buffer(0)]]) { p[0] = 1; }\n"
         "kernel void other(device uint *p [[buffer(0)]]) { p[0] = 2; }\n"
         "vertex float4 v() { return float4(0, 0, 0, 1); }\n"
         "fragment float4 f() { return float4(1); }\n";
      mtl_library *library = mtl_new_library(compiler, src, MTL_LANGUAGE_VERSION_4_0,
         MTL_MATH_MODE_SAFE, MTL_MATH_FLOATING_POINT_FUNCTIONS_PRECISE);
      assert(library);
      mtl_function_descriptor *fn =
         mtl_new_library_function_descriptor(library, changed ? "other" : "k");
      mtl_compute_pipeline_state *compute = mtl_new_compute_pipeline_state(compiler, fn, 64);
      assert(compute);
      MTL4RenderPipelineDescriptor *desc = [MTL4RenderPipelineDescriptor new];
      desc.vertexFunctionDescriptor = (id)mtl_new_library_function_descriptor(library, "v");
      desc.fragmentFunctionDescriptor = (id)mtl_new_library_function_descriptor(library, "f");
      desc.colorAttachments[0].pixelFormat =
         changed ? MTLPixelFormatRGBA16Float : MTLPixelFormatBGRA8Unorm;
      mtl_render_pipeline_state *render = mtl_new_render_pipeline(compiler, (void *)desc, true);
      assert(render);
      if (write)
         assert(mtl_pipeline_serializer_write(serializer, argv[2]));
   }
   return 0;
}
