/*
 * Checks that x86_64 code keeps its callee-saved registers (rbx, rbp, rsi, rdi, r12-r15) across
 * what mingw's maths code does under FEX: the x87 instructions FEX emulates by calling out to C
 * (fyl2x, fsin, fprem, ...) and calls into the C runtime's native ARM64EC code (msvcrt's and
 * ucrtbase's _errno, which mingw's log() calls for 0 and negative numbers).
 *
 *   x87_regs_test.exe [results file]
 *
 * Alone at Sea's demo (Godot 4.7.1, built with mingw) crashed at start, on two worker threads at
 * once, in a loop that calls log(): r12, the loop's index, came back from log() as a pointer.
 * Each check loads a sentinel into every callee-saved register, runs its code 1000 times so FEX
 * translates it, and prints any register that changed, e.g.
 *   x87 regs: msvcrt _errno (thread 3): r12 = 0x00007fef40001140, want 0x1212121212121212
 *   x87 regs: 112 checks, 1 wrong
 * Every check runs on the main thread, then on 6 threads at the same time. Writes to the
 * results file when one is named (a program started by Steam has no console), else to stdout.
 * Exits 0 when none is wrong. No window is shown. x86_64 only (r12-r15).
 *
 * Built with the mingw compiler: x86_64-w64-mingw32-clang -O2 x87_regs_test.c
 */
#include <windows.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>

static const char *names[8] = { "rbx", "rbp", "rsi", "rdi", "r12", "r13", "r14", "r15" };
static const uint64_t want[8] = { 0xb1b1b1b1b1b1b1b1ull, 0xb2b2b2b2b2b2b2b2ull, 0x5151515151515151ull,
                                  0xd1d1d1d1d1d1d1d1ull, 0x1212121212121212ull, 0x1313131313131313ull,
                                  0x1414141414141414ull, 0x1515151515151515ull };

/* What a check reads and writes, passed in rax: the operands, the function to call, and
 * where the eight registers end up. */
struct ctx
{
    long double a;          /* 0: st(0) */
    long double b;          /* 16: st(1) */
    void *fn;               /* 32: for the call checks */
    uint64_t saved_rsp;     /* 40 */
    uint64_t out[8];        /* 48 */
};

/* Saves the registers, loads the sentinels, runs BODY 1000 times (with the struct's address in
 * rax at the start of BODY; rax, rcx, rdx, r8-r11 and the x87 and SSE registers are free),
 * stores the eight registers to out, and restores them. The stack is 16-byte aligned with 32
 * bytes of shadow space, so BODY can call a Windows function. */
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
/* What mingw's log(0) does: x87 state in use, then a call into the C runtime. */
CHECK_FN( run_call, X87( "fyl2x" ) "\n\tfstp %%st(0)\n\tcall *32(%%rax)" )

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
    struct ctx c;
    int i, bad = 0;

    memset( &c, 0, sizeof(c) );
    c.a = 0.75L;
    c.b = 0.693147180559945309417L;
    if (ch->dll && !(c.fn = (void *)GetProcAddress( LoadLibraryA( ch->dll ), ch->func )))
    {
        EnterCriticalSection( &print_cs );
        printf( "x87 regs: %s: not found\n", ch->name );
        LeaveCriticalSection( &print_cs );
        InterlockedIncrement( &checks );
        InterlockedIncrement( &wrong );
        return;
    }
    ch->run( &c );
    EnterCriticalSection( &print_cs );
    for (i = 0; i < 8; i++)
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
