// G9. Standalone Metal experiment. See METAL-PREPARE.md.
#import <Metal/Metal.h>
#include <array>
#include <chrono>
#include <cstdio>
#include <cstdlib>

using Clock = std::chrono::steady_clock;
using Pipeline = id<MTLComputePipelineState>;
constexpr size_t count = 65536;
using Output = std::array<uint32_t, count>;

static void check(bool ok, const char *message)
{
    if (!ok) {
        fprintf(stderr, "FAIL: %s\n", message);
        exit(1);
    }
}

// One device per slot, one fixed source template, entry point and descriptor.
// The only variable input to compilation is the complete 32-bit seed.
static Pipeline build(id<MTLDevice> device, uint32_t seed)
{
    NSString *source = [NSString stringWithFormat:
        @"#include <metal_stdlib>\n"
         "kernel void test(device uint *out [[buffer(0)]], "
         "uint i [[thread_position_in_grid]]) {"
         "  uint x = i ^ %uu;"
         "  for (uint j = 0; j < 64; ++j) x = (x ^ (x >> 13)) * 16777619u + j;"
         "  out[i] = x;"
         "}", seed];
    NSError *error = nil;
    id<MTLLibrary> lib = [device newLibraryWithSource:source options:nil error:&error];
    id<MTLFunction> fn = [lib newFunctionWithName:@"test"];
    return fn ? [device newComputePipelineStateWithFunction:fn error:&error] : nil;
}

// Only the foreground owner submits, consumes or drains. The worker publishes
// a single strong reference. The owner reads it only after the group completes.
class Slot {
    id<MTLDevice> device;
    dispatch_queue_t queue = dispatch_queue_create("protium.prepare",
        dispatch_queue_attr_make_with_qos_class(DISPATCH_QUEUE_SERIAL, QOS_CLASS_UTILITY, 0));
    dispatch_group_t group = dispatch_group_create();
    Pipeline ready = nil;
    uint32_t key = 0;
    bool occupied = false;
    bool closed = false;

public:
    explicit Slot(id<MTLDevice> device) : device(device) {}
    Slot(const Slot &) = delete;
    Slot &operator=(const Slot &) = delete;
    ~Slot() { close(); }

    bool prepare(uint32_t seed)
    {
        if (closed || occupied)
            return false;
        occupied = true;
        key = seed;
        dispatch_group_async(group, queue, ^{
            @autoreleasepool {
                this->ready = build(this->device, seed);
            }
        });
        return true;
    }

    Pipeline demand(uint32_t seed, bool &used)
    {
        used = false;
        if (closed)
            return nil;
        if (occupied && key == seed) {
            dispatch_group_wait(group, DISPATCH_TIME_FOREVER);
            Pipeline result = ready;
            ready = nil;
            occupied = false;
            if (result) {
                used = true;
                return result;
            }
        }
        return build(device, seed);
    }

    void close()
    {
        closed = true;
        dispatch_group_wait(group, DISPATCH_TIME_FOREVER);
        ready = nil;
        occupied = false;
    }
};

static void reference(Output &expected, uint32_t seed)
{
    for (uint32_t i = 0; i < count; ++i) {
        uint32_t x = i ^ seed;
        for (uint32_t j = 0; j < 64; ++j)
            x = (x ^ (x >> 13)) * 16777619u + j;
        expected[i] = x;
    }
}

static void verify(id<MTLCommandQueue> queue, Pipeline pipeline, const Output &expected)
{
    check(pipeline != nil, "pipeline creation");
    id<MTLBuffer> buffer = [queue.device newBufferWithLength:sizeof(Output)
                                                    options:MTLResourceStorageModeShared];
    check(buffer != nil, "output allocation");
    id<MTLCommandBuffer> command = [queue commandBuffer];
    id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
    check(encoder != nil, "compute encoder");
    [encoder setComputePipelineState:pipeline];
    [encoder setBuffer:buffer offset:0 atIndex:0];
    [encoder dispatchThreadgroups:MTLSizeMake(count / 64, 1, 1)
            threadsPerThreadgroup:MTLSizeMake(64, 1, 1)];
    [encoder endEncoding];
    [command commit];
    [command waitUntilCompleted];
    check(command.status == MTLCommandBufferStatusCompleted, "GPU execution");
    check(memcmp(buffer.contents, expected.data(), sizeof(Output)) == 0, "CPU/GPU mismatch");
}

static double ms(Clock::duration elapsed)
{
    return std::chrono::duration<double, std::milli>(elapsed).count();
}

int main()
{
    @autoreleasepool {
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        id<MTLCommandQueue> queue = [device newCommandQueue];
        check(queue != nil, "Metal device and queue required");
        Slot slot(device);
        Output expected;
        bool used = false;
        puts("seed mode demand_ms total_to_ready_ms");
        for (uint32_t seed = 1; seed <= 4; ++seed) {
            for (unsigned pass = 0; pass < 2; ++pass) {
                @autoreleasepool {
                    bool background = (seed + pass) % 2 == 0;
                    auto start = Clock::now();
                    if (background)
                        check(slot.prepare(seed), "submit");
                    reference(expected, seed);
                    auto demand = Clock::now();
                    Pipeline pipeline = slot.demand(seed, used);
                    auto end = Clock::now();
                    check(used == background, "unexpected preparation path");
                    verify(queue, pipeline, expected);
                    printf("%u %s %.3f %.3f\n", seed, background ? "worker" : "foreground",
                           ms(end - demand), ms(end - start));
                }
            }
        }
        check(slot.prepare(5), "reserve slot");
        check(!slot.prepare(5) && !slot.prepare(6), "one-slot bound");
        for (uint32_t seed : {6u, 5u}) {
            @autoreleasepool {
                reference(expected, seed);
                Pipeline pipeline = slot.demand(seed, used);
                check(used == (seed == 5), "exact match and synchronous miss");
                verify(queue, pipeline, expected);
            }
        }
        check(slot.prepare(7), "submit before shutdown");
        slot.close();
        check(!slot.prepare(8) && !slot.demand(7, used), "closed slot");
        puts("PASS: 10 GPU dispatches matched CPU, exact keys, capacity, miss and shutdown");
    }
}
