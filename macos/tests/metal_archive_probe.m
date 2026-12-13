// Probe for a per-game Metal archive (MTL4Archive), the way KosmicKrisp would keep one.
//
// Makes render pipelines through an MTL4Compiler from Metal source, as KosmicKrisp does, and
// times the two steps apart: source to library (mtl_new_library) and library to pipeline
// (mtl_new_render_pipeline, where Metal's compiler service makes GPU code).
//
//   metal_archive_probe record <out> <first> <count> [<in>]
//       a compiler whose pipelineDataSetSerializer records what it makes; with <in>, that archive
//       is in the compiler's lookupArchives. Pipelines first..first+count-1, then the recording
//       is written to <out> with serializeAsArchiveAndFlushToURL.
//   metal_archive_probe lookup <in> <first> <count>
//       each pipeline asked of the archive alone ([MTL4Archive newRenderPipelineStateWithDescriptor]),
//       which compiles nothing: says how many it has.
//   metal_archive_probe compile <in|-> <first> <count>
//       each pipeline made by a compiler with <in> in lookupArchives (or none), timed.
//
// Prints one line "<mode> ... hits=<n> library=<s> pipeline=<s>". BODY (default 40) sets how long
// each fragment shader is; SALT, a comment that makes the source new to Metal's own cache. MIDWRITE=1 with record also writes <out>.half after the first half,
// which says whether a write empties the serializer's record.
#import <Metal/Metal.h>
#include <mach/mach_time.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static double now(void)
{
   static mach_timebase_info_data_t tb;
   if (!tb.denom)
      mach_timebase_info(&tb);
   return (double)mach_absolute_time() * tb.numer / tb.denom / 1e9;
}

static NSString *make_src(int i, int body)
{
   NSMutableString *s = [NSMutableString stringWithFormat:
      @"// salt %s\n#include <metal_stdlib>\nusing namespace metal;\n"
       "struct V { float4 p [[position]]; float2 uv; };\n"
       "vertex V vs_main(uint vid [[vertex_id]], constant float4 *b [[buffer(0)]]) {\n"
       "  V o; o.p = b[vid] * %d.0; o.uv = o.p.xy; return o; }\n"
       "fragment float4 fs_main(V in [[stage_in]], texture2d<float> t [[texture(0)]], sampler sm [[sampler(0)]], constant float4 *c [[buffer(0)]]) {\n"
       "  float4 a = float4(%d.0, 1.0, 0, 1);\n", getenv("SALT") ? getenv("SALT") : "", i + 1, i];
   for (int k = 0; k < body; k++)
      [s appendFormat:@"  a = fma(a, t.sample(sm, in.uv + float2(%d.0/97.0, a.x)), c[%d]); a = sin(a) * %d.0 + cos(a.yzwx);\n",
                      k, k % 16, (i * 31 + k) % 13 + 1];
   [s appendString:@"  return a; }\n"];
   return s;
}

static void fail(const char *what, NSError *err)
{
   fprintf(stderr, "%s: %s\n", what, err ? err.localizedDescription.UTF8String : "(no error)");
   exit(1);
}

int main(int argc, char **argv)
{
   @autoreleasepool {
      if (argc < 5) {
         fprintf(stderr, "usage: %s record|lookup|compile <archive> <first> <count> [<in>]\n", argv[0]);
         return 2;
      }
      const char *mode = argv[1];
      NSURL *url = [NSURL fileURLWithPath:@(argv[2])];
      int first = atoi(argv[3]), count = atoi(argv[4]);
      int body = getenv("BODY") ? atoi(getenv("BODY")) : 40;
      bool record = !strcmp(mode, "record"), lookup = !strcmp(mode, "lookup");

      id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
      if (!dev)
         fail("MTLCreateSystemDefaultDevice", nil);
      printf("device: %s\n", dev.name.UTF8String);
      if (![dev supportsFamily:MTLGPUFamilyMetal4]) {
         printf("SKIP: %s does not support Metal 4, which KosmicKrisp needs\n", dev.name.UTF8String);
         return 77;
      }
      NSError *err = nil;

      MTL4CompilerDescriptor *cd = [MTL4CompilerDescriptor new];
      id<MTL4PipelineDataSetSerializer> ser = nil;
      if (record) {
         MTL4PipelineDataSetSerializerDescriptor *sd = [MTL4PipelineDataSetSerializerDescriptor new];
         /* With CaptureDescriptors as well, the write returns NO and no error (M4 Pro, macOS 27.2) */
         sd.configuration = MTL4PipelineDataSetSerializerConfigurationCaptureBinaries;
         ser = [dev newPipelineDataSetSerializerWithDescriptor:sd];
         if (!ser)
            fail("newPipelineDataSetSerializerWithDescriptor", nil);
         cd.pipelineDataSetSerializer = ser;
      }
      id<MTL4Compiler> comp = [dev newCompilerWithDescriptor:cd error:&err];
      if (!comp)
         fail("newCompilerWithDescriptor", err);

      const char *in = record ? (argc > 5 ? argv[5] : NULL) : argv[2];
      id<MTL4Archive> archive = nil;
      if (in && strcmp(in, "-")) {
         archive = [dev newArchiveWithURL:[NSURL fileURLWithPath:@(in)] error:&err];
         if (!archive)
            fail("newArchiveWithURL", err);
      }
      MTL4CompilerTaskOptions *opts = nil;
      if (archive && !lookup) {
         opts = [MTL4CompilerTaskOptions new];
         opts.lookupArchives = @[ archive ];
      }

      MTLCompileOptions *lo = [MTLCompileOptions new];
      lo.mathMode = MTLMathModeFast;
      double tlib = 0, tpipe = 0;
      int hits = 0;
      for (int i = first; i < first + count; i++) {
         if (record && getenv("MIDWRITE") && i == first + count / 2) {
            NSString *half = [url.path stringByAppendingString:@".half"];
            if (![ser serializeAsArchiveAndFlushToURL:[NSURL fileURLWithPath:half] error:&err])
               fail("serializeAsArchiveAndFlushToURL (half)", err);
         }
         @autoreleasepool {
            double t0 = now();
            MTL4LibraryDescriptor *ld = [MTL4LibraryDescriptor new];
            ld.source = make_src(i, body);
            ld.options = lo;
            id<MTLLibrary> lib = [comp newLibraryWithDescriptor:ld error:&err];
            if (!lib)
               fail("newLibraryWithDescriptor", err);
            double t1 = now();
            MTL4LibraryFunctionDescriptor *vf = [MTL4LibraryFunctionDescriptor new];
            vf.name = @"vs_main";
            vf.library = lib;
            MTL4LibraryFunctionDescriptor *ff = [MTL4LibraryFunctionDescriptor new];
            ff.name = @"fs_main";
            ff.library = lib;
            MTL4RenderPipelineDescriptor *pd = [MTL4RenderPipelineDescriptor new];
            pd.vertexFunctionDescriptor = vf;
            pd.fragmentFunctionDescriptor = ff;
            pd.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
            id<MTLRenderPipelineState> ps;
            if (lookup) {
               err = nil;
               ps = [archive newRenderPipelineStateWithDescriptor:pd error:&err];
               if (ps)
                  hits++;
               else if (i == first)
                  fprintf(stderr, "first miss: %s\n", err ? err.localizedDescription.UTF8String : "(no error)");
            } else {
               ps = [comp newRenderPipelineStateWithDescriptor:pd compilerTaskOptions:opts error:&err];
               if (!ps)
                  fail("newRenderPipelineStateWithDescriptor", err);
            }
            tlib += t1 - t0;
            tpipe += now() - t1;
         }
      }
      if (record && ![ser serializeAsArchiveAndFlushToURL:url error:&err])
         fail("serializeAsArchiveAndFlushToURL", err);
      printf("%s %d..%d: hits=%d library=%.3f pipeline=%.3f\n", mode, first, first + count - 1,
             hits, tlib, tpipe);
   }
   return 0;
}
