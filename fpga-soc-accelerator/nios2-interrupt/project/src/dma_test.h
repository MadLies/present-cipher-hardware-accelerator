#ifndef DMA_TEST_H
#define DMA_TEST_H

#include <stdint.h>

#ifndef _AVALON_ACCEL_BASE
#error "_AVALON_ACCEL_BASE is not defined. Add -D_AVALON_ACCEL_BASE=0x... in the Makefile"
#endif

/*
 * Avalon register map used by avalon_accel.sv with CBC support:
 *
 *   0x00 R0 -> K0
 *   0x04 R1 -> K1
 *   0x08 R2 -> K2
 *   0x0C R3 -> K3
 *   0x10 R4 -> source address
 *   0x14 R5 -> destination address
 *   0x18 R6 -> number of 64-bit blocks
 *   0x1C R7 -> control/status
 *   0x20 R8 -> IV0, least significant 32 bits of IV
 *   0x24 R9 -> IV1, most significant 32 bits of IV
 */
typedef struct {
    volatile uint32_t k[4];
    volatile uint32_t src;
    volatile uint32_t dest;
    volatile uint32_t num;
    volatile uint32_t ctrl;
    volatile uint32_t iv0;
    volatile uint32_t iv1;
} DMA_t;

#define DMA ((volatile DMA_t *) _AVALON_ACCEL_BASE)


#define MAX_TEST_BLOCKS 1024u

#define K0 0x01020304u
#define K1 0x05060708u
#define K2 0x090A0B0Cu
#define K3 0x0D0E0F10u


#define IV0 0x89ABCDEFu
#define IV1 0x01234567u

#define DMA_MODE_ECB 0
#define DMA_MODE_CBC 1

#define DMA_CTRL_START     0x00000001u
#define DMA_CTRL_CBC_MODE  0x00000002u

/* The hardware returns the busy status in bit 0 when reading CTRL. */
#define DMA_CTRL_BUSY_MASK 0x00000001u
#define DMA_TEST_TIMEOUT   100000000u

void dma_test_init_buffers(uint32_t num_blocks);
void dma_test_print_info(int cbc_mode, uint32_t num_blocks);
void dma_test_configure_accelerator(int cbc_mode, uint32_t num_blocks);
void dma_test_start_accelerator(int cbc_mode);
void dma_test_ack_accelerator(void);
void dma_test_delay_cycles(uint32_t n);
int  dma_test_check_result(int cbc_mode, uint32_t num_blocks, int verbose);

int dma_test_is_busy(void);
int dma_test_wait_done(uint32_t timeout);

#endif
