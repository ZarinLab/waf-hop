// Test fixture for the Linux amd64 musl images. Never packaged in the chart.
// Use the Linux clock syscalls so our interposed functions do not call themselves.
// No libc headers or host libc linkage are needed when cross-compiling.
extern long syscall(long number, ...);
extern int open(const char *, int, ...);
extern long read(int, void *, unsigned long);
extern long write(int, const void *, unsigned long);
extern int close(int);
extern int memcmp(const void *, const void *, unsigned long);

enum { SYS_gettimeofday = 96, SYS_clock_gettime = 228 };
enum { REALTIME = 0, MONOTONIC = 1, REALTIME_COARSE = 5, MONOTONIC_COARSE = 6, BOOTTIME = 7 };
enum { WRITE_CREATE_APPEND = 01 | 0100 | 02000 };
typedef struct { long seconds, fraction; } instant;

static const char *marker;

// Only advance elapsed time in the two native services. Sleep deadlines in the
// watchdog, probes and NGINX stay on the real monotonic clock.
__attribute__((constructor)) static void select_service(void) {
    char name[32] = {0};
    int fd = open("/proc/self/comm", 0);
    if (fd < 0) return;
    long count = read(fd, name, sizeof(name));
    close(fd);
    if (count < 12) return;
    if (!memcmp(name, "cp-nano-http", 12)) marker = "/tmp/handler.clock";
    if (!memcmp(name, "cp-nano-att", 11)) marker = "/tmp/registrar.clock";
}

static long offset(void) {
    unsigned int days = 0;
    int fd = open("/test-days", 0);
    if (fd < 0) return 0;
    long count = read(fd, &days, sizeof(days));
    close(fd);
    return count == sizeof(days) && days <= 3650 ? (long)days * 86400 : 0;
}

int clock_gettime(int id, instant *value) {
    int rc = syscall(SYS_clock_gettime, (long)id, value);
    if (rc) return rc;
    if (id == REALTIME || id == REALTIME_COARSE) value->seconds += offset();
    if (marker && (id == MONOTONIC || id == MONOTONIC_COARSE || id == BOOTTIME)) {
        long advance = offset();
        value->seconds += advance;
        // Record actual monotonic reads, independent of timestamps in wall-clock logs.
        static long previous = -1;
        if (id == MONOTONIC && __atomic_exchange_n(&previous, advance, __ATOMIC_RELAXED) != advance) {
            int fd = open(marker, WRITE_CREATE_APPEND, 0600);
            if (fd >= 0) {
                write(fd, &advance, sizeof(advance));
                close(fd);
            }
        }
    }
    return rc;
}

int gettimeofday(instant *value, void *zone) {
    int rc = syscall(SYS_gettimeofday, value, zone);
    if (!rc && value) value->seconds += offset();
    return rc;
}

long time(long *out) {
    instant value;
    if (clock_gettime(REALTIME, &value)) return -1;
    if (out) *out = value.seconds;
    return value.seconds;
}
