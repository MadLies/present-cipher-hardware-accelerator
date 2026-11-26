#ifndef PERF_TIMER_H
#define PERF_TIMER_H

#include <stdint.h>

#ifndef TIMER_CLOCK_HZ
#define TIMER_CLOCK_HZ 50000000u
#endif

void perf_timer_start(void);
uint32_t perf_timer_elapsed_cycles(void);
void perf_timer_print_result(uint32_t cycles, uint32_t num_blocks);

#endif