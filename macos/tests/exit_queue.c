/* Exercise process detach with a waiter stopped inside Wine's address queue.
 * Build for i686 with llvm-mingw and -lntdll. Run as a standalone test. */
#include <windows.h>
#include <winternl.h>
#include <stdio.h>
#include <stdint.h>

NTSYSAPI NTSTATUS WINAPI RtlWaitOnAddress(const void *, const void *, SIZE_T, const LARGE_INTEGER *);

static CRITICAL_SECTION section;
static HANDLE entered, done;
static DWORD *watched;

static LONG CALLBACK guard(EXCEPTION_POINTERS *ep)
{
    EXCEPTION_RECORD *rec = ep->ExceptionRecord;
    if (rec->ExceptionCode != STATUS_GUARD_PAGE_VIOLATION ||
        rec->NumberParameters < 2 || rec->ExceptionInformation[1] != (ULONG_PTR)watched)
        return EXCEPTION_CONTINUE_SEARCH;
    /* The comparison in RtlWaitOnAddress is now holding the queue lock. */
    SetEvent(entered);
    Sleep(INFINITE);
    return EXCEPTION_CONTINUE_SEARCH;
}

static DWORD WINAPI hold_queue(void *unused)
{
    DWORD expected = 0;
    RtlWaitOnAddress(watched, &expected, sizeof(expected), NULL);
    return 1;
}

static DWORD WINAPI contender(void *unused)
{
    EnterCriticalSection(&section);
    LeaveCriticalSection(&section);
    return 0;
}

static void CALLBACK detach(void *arg)
{
    LeaveCriticalSection(&section);
    SetEvent(done);
}

static int child(HANDLE event)
{
    SYSTEM_INFO info;
    DWORD key, old, start;
    BYTE *page;

    done = event;
    InitializeCriticalSection(&section);
    EnterCriticalSection(&section);
    key = FlsAlloc(detach);
    if (key == FLS_OUT_OF_INDEXES || !FlsSetValue(key, &section)) return 2;
    entered = CreateEventW(NULL, TRUE, FALSE, NULL);
    GetSystemInfo(&info);
    page = VirtualAlloc(NULL, info.dwPageSize, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    if (!entered || !page || !AddVectoredExceptionHandler(1, guard)) return 3;
    /* Wine hashes address bits 4..11. Use a separate page so only the
     * comparison faults, leaving the real critical section accessible. */
    watched = (DWORD *)(page + ((uintptr_t)&section.LockSemaphore & 0xfff));
    if (!VirtualProtect(page, info.dwPageSize, PAGE_READWRITE | PAGE_GUARD, &old)) return 4;
    if (!CreateThread(NULL, 0, hold_queue, NULL, 0, NULL)) return 5;
    if (WaitForSingleObject(entered, 3000) != WAIT_OBJECT_0) return 6;
    if (!CreateThread(NULL, 0, contender, NULL, 0, NULL)) return 7;
    start = GetTickCount();
    while (InterlockedCompareExchange(&section.LockCount, 0, 0) < 1)
    {
        if (GetTickCount() - start > 3000) return 8;
        Sleep(1);
    }
    ExitProcess(9);
}

int main(int argc, char **argv)
{
    SECURITY_ATTRIBUTES sa = {sizeof(sa), NULL, TRUE};
    STARTUPINFOA si = {sizeof(si)};
    PROCESS_INFORMATION pi;
    char cmd[MAX_PATH + 64];
    HANDLE event;
    DWORD wait, code, finished;
    if (argc == 2) return child((HANDLE)(uintptr_t)strtoull(argv[1], NULL, 10));
    event = CreateEventW(&sa, TRUE, FALSE, NULL);
    if (!event) return 10;
    snprintf(cmd, sizeof(cmd), "\"%s\" %llu", argv[0], (unsigned long long)(uintptr_t)event);
    if (!CreateProcessA(NULL, cmd, NULL, NULL, TRUE, 0, NULL, NULL, &si, &pi)) return 11;
    wait = WaitForSingleObject(pi.hProcess, 15000);
    if (!GetExitCodeProcess(pi.hProcess, &code)) return 12;
    finished = WaitForSingleObject(event, 0);
    printf("exit queue: wait %lu, exit %lu, callback %lu\n", wait, code, finished);
    if (wait == WAIT_TIMEOUT && code == STILL_ACTIVE)
    {
        TerminateProcess(pi.hProcess, 1);
        WaitForSingleObject(pi.hProcess, 5000);
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    CloseHandle(event);
    return wait == WAIT_OBJECT_0 && code == 9 && finished == WAIT_OBJECT_0 ? 0 : 1;
}
