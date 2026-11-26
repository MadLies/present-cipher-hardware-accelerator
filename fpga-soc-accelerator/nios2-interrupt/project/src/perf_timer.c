#include "perf_timer.h"
#include "interval_timer.h"
#include "simple_printf.h"

void perf_timer_start(void)
{
    interval_timer_start();
}

uint32_t perf_timer_elapsed_cycles(void)
{
    return (uint32_t)interval_timer_val();
}

void perf_timer_print_result(uint32_t cycles, uint32_t num_blocks)
{
    uint32_t total_bytes = num_blocks * 8u;


    uint32_t ns_per_cycle = 1000000000u / TIMER_CLOCK_HZ;
    uint32_t elapsed_ns = cycles * ns_per_cycle;

    uint32_t elapsed_us_x100 = elapsed_ns / 10u;

    uint32_t cycles_per_block = 0;
    uint32_t cycles_per_byte_x100 = 0;

    if (num_blocks != 0u) {
        cycles_per_block = cycles / num_blocks;
    }

    if (total_bytes != 0u) {
        cycles_per_byte_x100 = (cycles * 100u) / total_bytes;
    }

    simple_printf("[TIME] Elapsed cycles = %d\n", (int)cycles);
    simple_printf("[TIME] Elapsed ns     = %d\n", (int)elapsed_ns);

    simple_printf("[TIME] Elapsed us     = %d.%d%d\n",
                  (int)(elapsed_us_x100 / 100u),
                  (int)((elapsed_us_x100 / 10u) % 10u),
                  (int)(elapsed_us_x100 % 10u));

    simple_printf("[TIME] Blocks         = %d\n", (int)num_blocks);
    simple_printf("[TIME] Bytes          = %d\n", (int)total_bytes);

    simple_printf("[TIME] Cycles/block   = %d\n", (int)cycles_per_block);

    simple_printf("[TIME] Cycles/byte    = %d.%d%d\n",
                  (int)(cycles_per_byte_x100 / 100u),
                  (int)((cycles_per_byte_x100 / 10u) % 10u),
                  (int)(cycles_per_byte_x100 % 10u));
}