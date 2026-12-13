// Times compiling N distinct render pipelines through MTL4Compiler (as KosmicKrisp does)
// or the legacy MTLDevice path. Run twice to see whether Metal's system cache is reused.
// usage: mtl4cache <n> <seed> <mtl4|legacy> [bodylen]
#import <Metal/Metal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <mach/mach_time.h>

static double now(void) {
   static mach_timebase_info_data_t tb; if (!tb.denom) mach_timebase_info(&tb);
   return (double)mach_absolute_time() * tb.numer / tb.denom / 1e9;
}

static NSString *make_src(int i, int seed, int body) {
   NSMutableString *s = [NSMutableString stringWithFormat:
      @"#include <metal_stdlib>\nusing namespace metal;\n"
      "struct V { float4 p [[position]]; float2 uv; };\n"
      "vertex V vs_main(uint vid [[vertex_id]], constant float4 *b [[buffer(0)]]) {\n"
      "  V o; o.p = b[vid] * %d.0; o.uv = o.p.xy * %d.0; return o; }\n"
      "fragment float4 fs_main(V in [[stage_in]], texture2d<float> t [[texture(0)]], sampler sm [[sampler(0)]], constant float4 *c [[buffer(0)]]) {\n"
      "  float4 a = float4(%d.0, %d.0, 0, 1);\n", seed, i, seed, i];
   for (int k = 0; k < body; k++)
      [s appendFormat:@"  a = fma(a, t.sample(sm, in.uv + float2(%d.0/97.0, a.x)), c[%d]); a = sin(a) * %d.0 + cos(a.yzwx);\n", k, k % 16, (i * 31 + k) % 13 + 1];
   [s appendString:@"  return a; }\n"];
   return s;
}

int main(int argc, char **argv) {
   @autoreleasepool {
      int n = argc > 1 ? atoi(argv[1]) : 50, seed = argc > 2 ? atoi(argv[2]) : 1;
      bool mtl4 = argc <= 3 || strcmp(argv[3], "legacy") != 0;
      int body = argc > 4 ? atoi(argv[4]) : 40;
      id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
      NSError *err = nil;
      id<MTL4Compiler> comp = nil;
      if (mtl4) comp = [dev newCompilerWithDescriptor:[MTL4CompilerDescriptor new] error:&err];
      MTLCompileOptions *opts = [MTLCompileOptions new];
      opts.mathMode = MTLMathModeFast;
      double tlib = 0, tpipe = 0;
      for (int i = 0; i < n; i++) {
         @autoreleasepool {
            NSString *src = make_src(i, seed, body);
            double t0 = now();
            id<MTLLibrary> lib;
            if (mtl4) {
               MTL4LibraryDescriptor *ld = [MTL4LibraryDescriptor new];
               ld.source = src; ld.options = opts;
               lib = [comp newLibraryWithDescriptor:ld error:&err];
            } else {
               lib = [dev newLibraryWithSource:src options:opts error:&err];
            }
            if (!lib) { fprintf(stderr, "lib: %s\n", err.localizedDescription.UTF8String); return 1; }
            double t1 = now();
            id<MTLRenderPipelineState> ps;
            if (mtl4) {
               MTL4LibraryFunctionDescriptor *vf = [MTL4LibraryFunctionDescriptor new]; vf.name = @"vs_main"; vf.library = lib;
               MTL4LibraryFunctionDescriptor *ff = [MTL4LibraryFunctionDescriptor new]; ff.name = @"fs_main"; ff.library = lib;
               MTL4RenderPipelineDescriptor *pd = [MTL4RenderPipelineDescriptor new];
               pd.vertexFunctionDescriptor = vf; pd.fragmentFunctionDescriptor = ff;
               pd.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
               ps = [comp newRenderPipelineStateWithDescriptor:pd compilerTaskOptions:nil error:&err];
            } else {
               MTLRenderPipelineDescriptor *pd = [MTLRenderPipelineDescriptor new];
               pd.vertexFunction = [lib newFunctionWithName:@"vs_main"];
               pd.fragmentFunction = [lib newFunctionWithName:@"fs_main"];
               pd.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
               ps = [dev newRenderPipelineStateWithDescriptor:pd error:&err];
            }
            if (!ps) { fprintf(stderr, "pipe: %s\n", err.localizedDescription.UTF8String); return 1; }
            tlib += t1 - t0; tpipe += now() - t1;
         }
      }
      printf("%s n=%d seed=%d body=%d: library %.3f s, pipeline %.3f s, per pipeline %.2f ms\n",
             mtl4 ? "mtl4" : "legacy", n, seed, body, tlib, tpipe, (tlib + tpipe) * 1000 / n);
   }
   return 0;
}
