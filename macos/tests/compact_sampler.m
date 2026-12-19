// SPDX-License-Identifier: GPL-3.0-or-later
#import <Metal/Metal.h>
#include "mtl_compiler.m"
#include <assert.h>

enum { cases = 11 * 11 * 2 * 3 * 7, sites = 16, bytes = cases * sites * 8 };

static NSData *dispatch_test(id<MTLDevice> dev, id<MTLCommandQueue> queue,
                             id<MTLTexture> tex, mtl_compiler *compiler, NSString *path)
{
    NSData *data = [NSData dataWithContentsOfFile:path];
    assert(data);
    NSString *src = [[[NSString alloc] initWithData:data encoding:NSASCIIStringEncoding] autorelease];
    const char *code = src.UTF8String;
    assert(code);
    mtl_library *lib = mtl_new_library(compiler, code, MTL_LANGUAGE_VERSION_4_1,
        MTL_MATH_MODE_FAST, MTL_MATH_FLOATING_POINT_FUNCTIONS_FAST);
    assert(lib);
    NSString *name = [(id<MTLLibrary>)lib functionNames].firstObject;
    assert(name && [name hasPrefix:@"test_"]);
    mtl_function_descriptor *fn = mtl_new_library_function_descriptor(lib, name.UTF8String);
    id<MTLComputePipelineState> pipe = (id)mtl_new_compute_pipeline_state(compiler, fn, 64);
    assert(pipe);
    id<MTLBuffer> output = [dev newBufferWithLength:bytes options:MTLResourceStorageModeShared];
    assert(output);
    memset(output.contents, 0xff, bytes);
    id<MTLCommandBuffer> cmd = [queue commandBuffer];
    id<MTLComputeCommandEncoder> encoder = [cmd computeCommandEncoder];
    assert(encoder);
    [encoder setComputePipelineState:pipe];
    [encoder setTexture:tex atIndex:0];
    [encoder setBuffer:output offset:0 atIndex:0];
    [encoder dispatchThreads:MTLSizeMake(cases, 1, 1) threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
    [encoder endEncoding];
    [cmd commit];
    [cmd waitUntilCompleted];
    assert(cmd.status == MTLCommandBufferStatusCompleted);
    const uint32_t *words = output.contents;
    bool differs = false;
    for (unsigned i = 0; i < bytes / 4; i += 2) {
        assert(words[i + 1] == 0 && words[i] <= 0x3f800000u);
        differs |= words[i] != words[0];
    }
    assert(differs);
    NSData *result = [NSData dataWithBytes:words length:bytes];
    [output release];
    [pipe release];
    [(id)fn release];
    [(id)lib release];
    return result;
}

int main(void)
{
    @autoreleasepool {
        id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
        assert(dev);
        id<MTLCommandQueue> queue = [dev newCommandQueue];
        mtl_compiler *compiler = mtl_new_compiler((void *)dev, NULL);
        assert(queue && compiler);
        MTLTextureDescriptor *desc = [MTLTextureDescriptor
            texture2DDescriptorWithPixelFormat:MTLPixelFormatR32Float width:8 height:8 mipmapped:YES];
        desc.textureType = MTLTextureType2DArray;
        desc.arrayLength = 2;
        desc.storageMode = MTLStorageModeShared;
        desc.usage = MTLTextureUsageShaderRead;
        id<MTLTexture> tex = [dev newTextureWithDescriptor:desc];
        assert(tex);
        for (int layer = 0; layer < 2; layer++) {
            for (int mip = 0; mip < 4; mip++) {
                int n = 8 >> mip;
                float values[64];
                for (int i = 0; i < n * n; i++)
                    values[i] = ((i * 27 + layer * 23 + mip * 9) % 63) / 64.0f;
                [tex replaceRegion:MTLRegionMake2D(0, 0, n, n) mipmapLevel:mip slice:layer
                         withBytes:values bytesPerRow:4*n bytesPerImage:4*n*n];
            }
        }
        for (int pair = 0; pair < 4; pair++) {
            @autoreleasepool {
                NSData *baseline = nil;
                for (int sparse = 0; sparse < 2; sparse++) {
                    for (int pass = 0; pass < 2; pass++) {
                        int loop = (pass + pair) % 2;
                        NSString *path = [NSString stringWithFormat:@"%d-%d-%d.metal", pair, sparse, loop];
                        fprintf(stderr, "pair=%d sparse=%d loop=%d\n", pair, sparse, loop);
                        NSData *result = dispatch_test(dev, queue, tex, compiler, path);
                        if (!baseline) baseline = result;
                        assert([result isEqualToData:baseline]);
                    }
                }
            }
        }
        [tex release];
        [(id)compiler release];
        [queue release];
        [dev release];
        printf("PASS 16 dispatches, %d values and residency codes each\n", cases * sites);
    }
}
