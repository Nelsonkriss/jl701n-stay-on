/* The test driver includes the two functions preprocessed by JieLi's compiler. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "line %d: %s\n", __LINE__, #x); exit(1); } } while (0)
#define log_tag_const_d_BT 0
#define log_print(...) ((void)0)
typedef uint8_t u8;
enum { APP_BT_TASK = 1 };

static struct {
    int auto_shut_down_timer;
    uint16_t auto_off_time;
} app_var;

static uint64_t now_ms, deadline_ms;
static unsigned int shutdowns, registrations;
static void (*pending)(void *);
static void *pending_arg;

static unsigned char app_get_curr_task(void) { return APP_BT_TASK; }
static void sys_enter_soft_poweroff(void *ignored) { (void)ignored; ++shutdowns; }

static uint16_t sys_timeout_add(void *arg, void (*callback)(void *), uint32_t ms)
{
    CHECK(pending == NULL);
    pending = callback;
    pending_arg = arg;
    deadline_ms = now_ms + ms;
    ++registrations;
    return 1;
}

static void sys_timeout_del(uint16_t id)
{
    CHECK(id == 1 && pending != NULL);
    pending = NULL;
}

void sys_auto_shut_down_disable(void);
#include "sdk_idle_timer.inc"

static void advance(uint64_t milliseconds)
{
    now_ms += milliseconds;
    if (pending && now_ms >= deadline_ms) {
        void (*callback)(void *) = pending;
        pending = NULL;
        callback(pending_arg);
    }
}

static void reset(unsigned int configured_seconds)
{
    app_var.auto_shut_down_timer = 0;
    app_var.auto_off_time = (uint16_t)configured_seconds;
    now_ms = deadline_ms = 0;
    pending = NULL;
    pending_arg = NULL;
    shutdowns = registrations = 0;
}

int main(void)
{
    const uint32_t day = 24u * 60u * 60u * 1000u;
    reset(900);
    sys_auto_shut_down_enable();
    advance(899999);
    CHECK(shutdowns == 0);
    advance(1);
#if EXPECT_DISABLED
    CHECK(shutdowns == 0 && registrations == 0);
    advance(day);
    CHECK(shutdowns == 0 && pending == NULL);
    puts("PASS  Unconnected for 24 simulated hours with a stored 15-minute timeout");

    /* Exercise the SDK entry points used on connection and disconnection. */
    reset(900);
    for (int cycle = 0; cycle < 10; ++cycle) {
        sys_auto_shut_down_enable();
        sys_auto_shut_down_enable();
        advance(1800000);
        sys_auto_shut_down_disable();
    }
    CHECK(shutdowns == 0 && registrations == 0);
    puts("PASS  Ten disconnect/reconnect cycles and duplicate timer requests");

    const unsigned int stored_times[] = { 0, 180, 900, 3600 };
    for (unsigned int i = 0; i < sizeof(stored_times) / sizeof(stored_times[0]); ++i) {
        reset(stored_times[i]);
        sys_auto_shut_down_enable();
        advance(day);
        CHECK(shutdowns == 0 && registrations == 0);
    }
    puts("PASS  Zero, 3-, 15-, and 60-minute stored settings all stay on");
#else
    CHECK(shutdowns == 1 && registrations == 1);
    puts("PASS  Control powers off at exactly 900 simulated seconds");

    reset(900);
    sys_auto_shut_down_enable();
    advance(899999);
    sys_auto_shut_down_disable();
    advance(day);
    CHECK(shutdowns == 0 && pending == NULL);
    sys_auto_shut_down_enable();
    advance(900000);
    CHECK(shutdowns == 1 && registrations == 2);
    puts("PASS  Control cancels on reconnect and rearms on a later disconnect");

    reset(900);
    sys_auto_shut_down_enable();
    advance(500000);
    sys_auto_shut_down_enable();
    advance(400000);
    CHECK(shutdowns == 0 && registrations == 2);
    advance(500000);
    CHECK(shutdowns == 1);
    puts("PASS  A repeat control request replaces the previous deadline");
#endif
    return 0;
}
