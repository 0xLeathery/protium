/*
 * Checks that x86 code keeps its callee-saved registers (x86_64: rbx, rbp, rsi, rdi, r12-r15;
 * i686: ebx, ebp, esi, edi) across what mingw's maths code does under FEX: the x87
 * instructions FEX emulates by calling out to C (fyl2x, fsin, fprem, ...) and calls into the C
 * runtime (msvcrt's and ucrtbase's _errno, which mingw's log() calls for 0 and negative
 * numbers).
 *
 *   x87_regs_test.exe [results file]
 *
 * Alone at Sea's demo (Godot 4.7.1, built with mingw) crashed at start, on two worker threads at
 * once, in a loop that calls log(): r12, the loop's index, came back from log() as a pointer.
 * Each check loads a sentinel into every callee-saved register, runs its code 1000 times so FEX
 * translates it, and prints any register that changed, e.g.
 *   x87 regs: fyl2x (thread 3): r12 = 0x00007fef70001140, want 0x1212121212121212
 *   x87 regs: 112 checks, 1 wrong
 * Every check runs on the main thread, then on 6 threads at the same time (16 checks, 112 in
 * all). Writes to the results file when one is named (a program started by Steam has no
 * console), else to stdout. Exits 0 when none is wrong. No window is shown.
 *
 * Built with the mingw compiler for x86_64 or i686: <arch>-w64-mingw32-clang -O2 x87_regs_test.c
 */
#include <windows.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>

/* What a check reads and writes, its address in eax/rax: the operands (80-bit, 16 bytes each),
 * the function to call, the stack pointer to go back to, and what the registers end up as.
 * The offsets are the same for both architectures. */
struct ctx
{
    unsigned char a[16];    /* 0: st(0) */
    unsigned char b[16];    /* 16: st(1) */
    uint64_t fn;            /* 32: for the call checks */
    uint64_t saved_sp;      /* 40 */
    uint64_t out[8];        /* 48 */
};

#ifdef __x86_64__

#define NREGS 8
static const char *names[NREGS] = { "rbx", "rbp", "rsi", "rdi", "r12", "r13", "r14", "r15" };
static const uint64_t want[NREGS] = { 0xb1b1b1b1b1b1b1b1ull, 0xb2b2b2b2b2b2b2b2ull, 0x5151515151515151ull,
                                      0xd1d1d1d1d1d1d1d1ull, 0x1212121212121212ull, 0x1313131313131313ull,
                                      0x1414141414141414ull, 0x1515151515151515ull };

/* Saves the registers, loads the sentinels, runs BODY 1000 times (with the struct's address in
 * rax at the start of BODY; rax, rcx, rdx, r8-r11 and the x87 and SSE registers are free),
 * stores the registers to out, and restores them. The stack is 16-byte aligned with 32 bytes
 * of shadow space, so BODY can call a Windows function. */
#define CHECK_FN(fn, BODY) \
static void fn( struct ctx *c ) \
{ \
    __asm__ volatile( \
        "push %%rbx\n\tpush %%rbp\n\tpush %%rsi\n\tpush %%rdi\n\t" \
        "push %%r12\n\tpush %%r13\n\tpush %%r14\n\tpush %%r15\n\t" \
        "mov %0, %%rax\n\t" \
        "mov %%rsp, 40(%%rax)\n\t" \
        "and $-16, %%rsp\n\t" \
        "push %%rax\n\tpush %%rax\n\t"     /* the struct at 0(%%rsp), still aligned */ \
        "sub $32, %%rsp\n\t" \
        "movabs $0xb1b1b1b1b1b1b1b1, %%rbx\n\t" \
        "movabs $0xb2b2b2b2b2b2b2b2, %%rbp\n\t" \
        "movabs $0x5151515151515151, %%rsi\n\t" \
        "movabs $0xd1d1d1d1d1d1d1d1, %%rdi\n\t" \
        "movabs $0x1212121212121212, %%r12\n\t" \
        "movabs $0x1313131313131313, %%r13\n\t" \
        "movabs $0x1414141414141414, %%r14\n\t" \
        "movabs $0x1515151515151515, %%r15\n\t" \
        "movl $1000, 40(%%rsp)\n" \
        "1:\n\t" \
        "mov 32(%%rsp), %%rax\n\t" \
        BODY "\n\t" \
        "fninit\n\t" \
        "decl 40(%%rsp)\n\tjnz 1b\n\t" \
        "mov 32(%%rsp), %%rax\n\t" \
        "mov %%rbx, 48(%%rax)\n\tmov %%rbp, 56(%%rax)\n\tmov %%rsi, 64(%%rax)\n\tmov %%rdi, 72(%%rax)\n\t" \
        "mov %%r12, 80(%%rax)\n\tmov %%r13, 88(%%rax)\n\tmov %%r14, 96(%%rax)\n\tmov %%r15, 104(%%rax)\n\t" \
        "mov 40(%%rax), %%rsp\n\t" \
        "pop %%r15\n\tpop %%r14\n\tpop %%r13\n\tpop %%r12\n\t" \
        "pop %%rdi\n\tpop %%rsi\n\tpop %%rbp\n\tpop %%rbx\n\t" \
        : : "r"(c) : "rax", "rcx", "rdx", "r8", "r9", "r10", "r11", "memory", "cc" ); \
}

#define X87(insn) "fldt 16(%%rax)\n\tfldt 0(%%rax)\n\t" insn
#define CALL "call *32(%%rax)"

#elif defined(__i386__)

#define NREGS 4
static const char *names[NREGS] = { "ebx", "ebp", "esi", "edi" };
static const uint64_t want[NREGS] = { 0xb1b1b1b1, 0xb2b2b2b2, 0x51515151, 0xd1d1d1d1 };

/* As for x86_64: the struct's address in eax at the start of BODY (eax, ecx, edx and the x87
 * and SSE registers are free), a 16-byte aligned stack with 16 bytes for arguments. The struct
 * is kept at 16(%%esp), the loop's count at 20(%%esp). */
#define CHECK_FN(fn, BODY) \
static void fn( struct ctx *c ) \
{ \
    __asm__ volatile( \
        "push %%ebx\n\tpush %%ebp\n\tpush %%esi\n\tpush %%edi\n\t" \
        "mov %0, %%eax\n\t" \
        "mov %%esp, 40(%%eax)\n\t" \
        "and $-16, %%esp\n\t" \
        "sub $32, %%esp\n\t" \
        "mov %%eax, 16(%%esp)\n\t" \
        "movl $1000, 20(%%esp)\n\t" \
        "mov $0xb1b1b1b1, %%ebx\n\t" \
        "mov $0xb2b2b2b2, %%ebp\n\t" \
        "mov $0x51515151, %%esi\n\t" \
        "mov $0xd1d1d1d1, %%edi\n" \
        "1:\n\t" \
        "mov 16(%%esp), %%eax\n\t" \
        BODY "\n\t" \
        "fninit\n\t" \
        "decl 20(%%esp)\n\tjnz 1b\n\t" \
        "mov 16(%%esp), %%eax\n\t" \
        "mov %%ebx, 48(%%eax)\n\tmov %%ebp, 56(%%eax)\n\tmov %%esi, 64(%%eax)\n\tmov %%edi, 72(%%eax)\n\t" \
        "mov 40(%%eax), %%esp\n\t" \
        "pop %%edi\n\tpop %%esi\n\tpop %%ebp\n\tpop %%ebx\n\t" \
        : : "r"(c) : "eax", "ecx", "edx", "memory", "cc" ); \
}

#define X87(insn) "fldt 16(%%eax)\n\tfldt 0(%%eax)\n\t" insn
#define CALL "call *32(%%eax)"

#else
#error "x86_64 or i686 only"
#endif

CHECK_FN( run_fyl2x, X87( "fyl2x" ) )
CHECK_FN( run_fyl2xp1, X87( "fyl2xp1" ) )
CHECK_FN( run_fsin, X87( "fsin" ) )
CHECK_FN( run_fcos, X87( "fcos" ) )
CHECK_FN( run_fptan, X87( "fptan" ) )
CHECK_FN( run_fpatan, X87( "fpatan" ) )
CHECK_FN( run_f2xm1, X87( "f2xm1" ) )
CHECK_FN( run_fscale, X87( "fscale" ) )
CHECK_FN( run_fprem, X87( "fprem" ) )
CHECK_FN( run_fprem1, X87( "fprem1" ) )
CHECK_FN( run_frndint, X87( "frndint" ) )
CHECK_FN( run_fsqrt, X87( "fsqrt" ) )
/* What mingw's log(0) does: x87 maths, then a call into the C runtime. */
CHECK_FN( run_call, X87( "fyl2x" ) "\n\tfstp %%st(0)\n\t" CALL )

struct check
{
    const char *name;
    void (*run)( struct ctx * );
    const char *dll, *func;
};

static const struct check checks_list[] =
{
    { "fyl2x", run_fyl2x }, { "fyl2xp1", run_fyl2xp1 }, { "fsin", run_fsin }, { "fcos", run_fcos },
    { "fptan", run_fptan }, { "fpatan", run_fpatan }, { "f2xm1", run_f2xm1 }, { "fscale", run_fscale },
    { "fprem", run_fprem }, { "fprem1", run_fprem1 }, { "frndint", run_frndint }, { "fsqrt", run_fsqrt },
    { "msvcrt _errno", run_call, "msvcrt.dll", "_errno" },
    { "ucrtbase _errno", run_call, "ucrtbase.dll", "_errno" },
    { "kernel32 GetLastError", run_call, "kernel32.dll", "GetLastError" },
    { "msvcrt log", run_call, "msvcrt.dll", "log" },
};
#define NCHECKS (sizeof(checks_list) / sizeof(checks_list[0]))

static LONG checks, wrong;
static CRITICAL_SECTION print_cs;

static void run_one( const struct check *ch, int thread )
{
    static const long double a = 0.75L, b = 0.693147180559945309417L;
    struct ctx c;
    void *fn = NULL;
    int i, bad = 0;

    memset( &c, 0, sizeof(c) );
    memcpy( c.a, &a, 10 );
    memcpy( c.b, &b, 10 );
    if (ch->dll && !(fn = (void *)GetProcAddress( LoadLibraryA( ch->dll ), ch->func )))
    {
        EnterCriticalSection( &print_cs );
        printf( "x87 regs: %s: not found\n", ch->name );
        LeaveCriticalSection( &print_cs );
        InterlockedIncrement( &checks );
        InterlockedIncrement( &wrong );
        return;
    }
    c.fn = (uintptr_t)fn;
    ch->run( &c );
    EnterCriticalSection( &print_cs );
    for (i = 0; i < NREGS; i++)
    {
        if (c.out[i] == want[i]) continue;
        printf( "x87 regs: %s (thread %d): %s = 0x%016llx, want 0x%016llx\n", ch->name, thread,
                names[i], (unsigned long long)c.out[i], (unsigned long long)want[i] );
        bad = 1;
    }
    LeaveCriticalSection( &print_cs );
    InterlockedIncrement( &checks );
    if (bad) InterlockedIncrement( &wrong );
}

static DWORD WINAPI thread_proc( void *arg )
{
    int thread = (int)(INT_PTR)arg;
    unsigned int i;
    for (i = 0; i < NCHECKS; i++) run_one( &checks_list[i], thread );
    return 0;
}

int main( int argc, char **argv )
{
    HANDLE threads[6];
    unsigned int i;

    if (argc > 1 && !freopen( argv[1], "w", stdout )) return 2;
    InitializeCriticalSection( &print_cs );
    thread_proc( 0 );
    for (i = 0; i < 6; i++) threads[i] = CreateThread( NULL, 0, thread_proc, (void *)(INT_PTR)(i + 1), 0, NULL );
    WaitForMultipleObjects( 6, threads, TRUE, INFINITE );
    printf( "x87 regs: %ld checks, %ld wrong\n", checks, wrong );
    fflush( stdout );
    return wrong ? 1 : 0;
}
