// SPDX-License-Identifier: GPL-3.0-or-later
// Fixture with a complete, known compute pipeline. Never reads game data.
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

int main(int argc, const char **argv) {
    @autoreleasepool {
        id<MTLDevice> dev = MTLCreateSystemDefaultDevice();
        if (!dev || argc < 2) return 2;
        if (!strcmp(argv[1], "device")) {
            printf("%llu\n", (unsigned long long)dev.registryID);
            return 0;
        }
        if (argc != 3) return 2;
        BOOL build = !strcmp(argv[1], "build");
        if (!build && strcmp(argv[1], "verify")) return 2;
        NSURL *url = [NSURL fileURLWithPath:[NSString stringWithUTF8String:argv[2]]];
        MTLBinaryArchiveDescriptor *descriptor = [MTLBinaryArchiveDescriptor new];
        if (!build) descriptor.url = url;
        NSError *error = nil;
        id<MTLBinaryArchive> archive = [dev newBinaryArchiveWithDescriptor:descriptor error:&error];
        if (!archive) return 3;
        NSString *source = @"#include <metal_stdlib>\nusing namespace metal;\n"
                            "kernel void prepare(device uint *out [[buffer(0)]], "
                            "uint i [[thread_position_in_grid]]) { out[i] = i * 7u + 19u; }";
        id<MTLLibrary> library = [dev newLibraryWithSource:source options:nil error:&error];
        if (!library) return 4;
        MTLComputePipelineDescriptor *pipeline = [MTLComputePipelineDescriptor new];
        pipeline.computeFunction = [library newFunctionWithName:@"prepare"];
        if (!pipeline.computeFunction) return 5;
        if (build) {
            if (![archive addComputePipelineFunctionsWithDescriptor:pipeline error:&error]) return 6;
            return [archive serializeToURL:url error:&error] ? 0 : 7;
        }
        pipeline.binaryArchives = @[archive];
        id<MTLComputePipelineState> state = [dev newComputePipelineStateWithDescriptor:pipeline
                     options:MTLPipelineOptionFailOnBinaryArchiveMiss reflection:NULL error:&error];
        if (!state) return 8;
        id<MTLBuffer> buffer = [dev newBufferWithLength:1024 * sizeof(uint32_t)
                                              options:MTLResourceStorageModeShared];
        if (!buffer) return 9;
        id<MTLCommandQueue> queue = [dev newCommandQueue];
        id<MTLCommandBuffer> cmd = [queue commandBuffer];
        id<MTLComputeCommandEncoder> encoder = [cmd computeCommandEncoder];
        [encoder setComputePipelineState:state];
        [encoder setBuffer:buffer offset:0 atIndex:0];
        [encoder dispatchThreads:MTLSizeMake(1024, 1, 1) threadsPerThreadgroup:MTLSizeMake(32, 1, 1)];
        [encoder endEncoding];
        [cmd commit];
        [cmd waitUntilCompleted];
        if (cmd.status != MTLCommandBufferStatusCompleted) return 10;
        const uint32_t *values = buffer.contents;
        for (unsigned i = 0; i < 1024; ++i)
            if (values[i] != i * 7u + 19u) return 11;
        return 0;
    }
}
