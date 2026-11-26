#include <stdint.h>
#include "simple_printf.h"
#include "dma_test.h"
#include "perf_timer.h"
#include "present_sw.h"

#define VERBOSE_CHECK 0

static void print_mode_name(int cbc_mode)
{
    if (cbc_mode) {
        simple_printf("CBC");
    } else {
        simple_printf("ECB");
    }
}

static void print_speedup(uint32_t hw_cycles, uint32_t sw_cycles)
{
    if (hw_cycles == 0u || sw_cycles == 0u) {
        simple_printf("N/A");
        return;
    }

    uint32_t speedup_x100 = (uint32_t)(((uint64_t)sw_cycles * 100u) / hw_cycles);

    simple_printf("%d.%d%d",
                  (int)(speedup_x100 / 100u),
                  (int)((speedup_x100 / 10u) % 10u),
                  (int)(speedup_x100 % 10u));
}

uint32_t testing_dma(int cbc_mode, uint32_t num_blocks)
{
    uint32_t elapsed_cycles = 0;

    if (num_blocks > MAX_TEST_BLOCKS) {
        num_blocks = MAX_TEST_BLOCKS;
    }

    dma_test_init_buffers(num_blocks);
    dma_test_configure_accelerator(cbc_mode, num_blocks);

    perf_timer_start();

    dma_test_start_accelerator(cbc_mode);

    int ret = dma_test_wait_done(DMA_TEST_TIMEOUT);

    elapsed_cycles = perf_timer_elapsed_cycles();

    dma_test_ack_accelerator();

    if (ret != 0) {
        simple_printf("[ERROR] Timeout while waiting for accelerator. mode=");
        print_mode_name(cbc_mode);
        simple_printf(" blocks=%d\n", (int)num_blocks);
        return 0u;
    }

    if (dma_test_check_result(cbc_mode, num_blocks, VERBOSE_CHECK) != 0) {
        simple_printf("[ERROR] Hardware validation failed. mode=");
        print_mode_name(cbc_mode);
        simple_printf(" blocks=%d\n", (int)num_blocks);
        return 0u;
    }

    return elapsed_cycles;
}

static void run_one_benchmark(int cbc_mode, uint32_t num_blocks)
{
    uint32_t hw_cycles;
    uint32_t sw_cycles;
    uint32_t bytes;
    uint32_t hw_cpb = 0u;
    uint32_t sw_cpb = 0u;
    uint32_t hw_cpbyte_x100 = 0u;
    uint32_t sw_cpbyte_x100 = 0u;

    bytes = num_blocks * 8u;

    hw_cycles = testing_dma(cbc_mode, num_blocks);
    sw_cycles = present_by_software(cbc_mode, num_blocks, VERBOSE_CHECK);

    if (num_blocks != 0u) {
        hw_cpb = hw_cycles / num_blocks;
        sw_cpb = sw_cycles / num_blocks;
    }

    if (bytes != 0u) {
        hw_cpbyte_x100 = (uint32_t)(((uint64_t)hw_cycles * 100u) / bytes);
        sw_cpbyte_x100 = (uint32_t)(((uint64_t)sw_cycles * 100u) / bytes);
    }

    print_mode_name(cbc_mode);
    simple_printf(",");
    simple_printf("%d,", (int)num_blocks);
    simple_printf("%d,", (int)bytes);
    simple_printf("%d,", (int)hw_cycles);
    simple_printf("%d,", (int)sw_cycles);
    simple_printf("%d,", (int)hw_cpb);
    simple_printf("%d,", (int)sw_cpb);

    simple_printf("%d.%d%d,",
                  (int)(hw_cpbyte_x100 / 100u),
                  (int)((hw_cpbyte_x100 / 10u) % 10u),
                  (int)(hw_cpbyte_x100 % 10u));

    simple_printf("%d.%d%d,",
                  (int)(sw_cpbyte_x100 / 100u),
                  (int)((sw_cpbyte_x100 / 10u) % 10u),
                  (int)(sw_cpbyte_x100 % 10u));

    print_speedup(hw_cycles, sw_cycles);
    simple_printf("\n");
}

static void run_benchmark_suite(void)
{
    static const uint32_t test_sizes[] = {
        1u, 3u, 8u, 16u, 64u, 256u, 1024u
    };

    uint32_t num_tests = sizeof(test_sizes) / sizeof(test_sizes[0]);

    simple_printf("\n=== PRESENT ECB/CBC treatment time benchmark ===\n");
    simple_printf("mode,blocks,bytes,hw_cycles,sw_cycles,hw_cycles_per_block,sw_cycles_per_block,hw_cycles_per_byte,sw_cycles_per_byte,speedup\n");

    for (uint32_t i = 0; i < num_tests; i++) {
        run_one_benchmark(DMA_MODE_ECB, test_sizes[i]);
    }

    for (uint32_t i = 0; i < num_tests; i++) {
        run_one_benchmark(DMA_MODE_CBC, test_sizes[i]);
    }

    simple_printf("=== Benchmark finished ===\n");
}

int main(void)
{
    run_benchmark_suite();

    while (1) {
        /* Stop here */
    }

    return 0;
}
