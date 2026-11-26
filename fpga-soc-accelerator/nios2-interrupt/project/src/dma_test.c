#include "dma_test.h"
#include "present_sw.h"
#include "simple_printf.h"

static volatile uint32_t src[MAX_TEST_BLOCKS * 2u] __attribute__((aligned(8)));
static volatile uint32_t dst[MAX_TEST_BLOCKS * 2u] __attribute__((aligned(8)));

static present_sw_key_t dma_test_get_key(void)
{
    present_sw_key_t key;

    key.kl = ((uint64_t)K1 << 32) | K0;
    key.kh = ((uint64_t)K3 << 32) | K2;

    return key;
}

static uint64_t dma_test_get_iv(void)
{
    return ((uint64_t)IV1 << 32) | IV0;
}

/*
 * Deterministic plaintext pattern.
 *
 * For the first three blocks this preserves the old test vectors:
 *   block 0 = 0x22222222_11111111
 *   block 1 = 0x44444444_33333333
 *   block 2 = 0x66666666_55555555
 */
static uint32_t plain_low(uint32_t block_index)
{
    return 0x11111111u + (0x22222222u * block_index);
}

static uint32_t plain_high(uint32_t block_index)
{
    return 0x22222222u + (0x22222222u * block_index);
}

static uint64_t dma_test_load_src_block(uint32_t block_index)
{
    uint32_t low  = src[(2u * block_index) + 0u];
    uint32_t high = src[(2u * block_index) + 1u];

    return ((uint64_t)high << 32) | low;
}

static uint32_t low32(uint64_t x)
{
    return (uint32_t)(x & 0xFFFFFFFFu);
}

static uint32_t high32(uint64_t x)
{
    return (uint32_t)(x >> 32);
}

void dma_test_delay_cycles(uint32_t n)
{
    volatile uint32_t i = n;

    while (i--) {
        __asm__ volatile ("nop");
    }
}

void dma_test_init_buffers(uint32_t num_blocks)
{
    if (num_blocks > MAX_TEST_BLOCKS) {
        num_blocks = MAX_TEST_BLOCKS;
    }

    for (uint32_t block = 0; block < num_blocks; block++) {
        src[(2u * block) + 0u] = plain_low(block);
        src[(2u * block) + 1u] = plain_high(block);
    }

    for (uint32_t i = 0; i < num_blocks * 2u; i++) {
        dst[i] = 0x00000000u;
    }
}

void dma_test_print_info(int cbc_mode, uint32_t num_blocks)
{
    simple_printf("[INFO] Mode              = ");
    if (cbc_mode) {
        simple_printf("CBC\n");
    } else {
        simple_printf("ECB\n");
    }

    simple_printf("[INFO] Accelerator base  = 0x%x\n", (int)_AVALON_ACCEL_BASE);
    simple_printf("[INFO] src address       = 0x%x\n", (int)src);
    simple_printf("[INFO] dst address       = 0x%x\n", (int)dst);
    simple_printf("[INFO] num blocks        = %d\n", (int)num_blocks);

    if (cbc_mode) {
        simple_printf("[INFO] IV                = 0x%x%x\n", (int)IV1, (int)IV0);
    }
}

void dma_test_configure_accelerator(int cbc_mode, uint32_t num_blocks)
{
    if (num_blocks > MAX_TEST_BLOCKS) {
        num_blocks = MAX_TEST_BLOCKS;
    }

    DMA->k[0] = K0;
    DMA->k[1] = K1;
    DMA->k[2] = K2;
    DMA->k[3] = K3;

    DMA->src  = (uint32_t)src;
    DMA->dest = (uint32_t)dst;
    DMA->num  = num_blocks;

    /* These registers are ignored in ECB mode, but writing them is harmless. */
    DMA->iv0 = IV0;
    DMA->iv1 = IV1;

    /* Keep the accelerator idle until dma_test_start_accelerator() is called. */
    DMA->ctrl = 0x00000000u;

    (void)cbc_mode;
}

void dma_test_start_accelerator(int cbc_mode)
{
    uint32_t ctrl = DMA_CTRL_START;

    if (cbc_mode) {
        ctrl |= DMA_CTRL_CBC_MODE;
    }

    DMA->ctrl = ctrl;
}

void dma_test_ack_accelerator(void)
{
    DMA->ctrl = 0x00000000u;
}

int dma_test_check_result(int cbc_mode, uint32_t num_blocks, int verbose)
{
    int errors = 0;
    uint64_t previous_cipher = dma_test_get_iv();
    present_sw_key_t key = dma_test_get_key();

    if (num_blocks > MAX_TEST_BLOCKS) {
        num_blocks = MAX_TEST_BLOCKS;
    }

    for (uint32_t block = 0; block < num_blocks; block++) {
        uint64_t plaintext = dma_test_load_src_block(block);
        uint64_t cipher_input;
        uint64_t expected_ciphertext;
        uint32_t expected_low;
        uint32_t expected_high;
        uint32_t got_low;
        uint32_t got_high;

        if (cbc_mode) {
            cipher_input = plaintext ^ previous_cipher;
        } else {
            cipher_input = plaintext;
        }

        expected_ciphertext = present_sw_encrypt_block(cipher_input, key);

        if (cbc_mode) {
            previous_cipher = expected_ciphertext;
        }

        expected_low  = low32(expected_ciphertext);
        expected_high = high32(expected_ciphertext);

        got_low  = dst[(2u * block) + 0u];
        got_high = dst[(2u * block) + 1u];

        if (got_low != expected_low) {
            simple_printf("[ERROR] block=%d low expected=0x%x got=0x%x\n",
                          (int)block,
                          (int)expected_low,
                          (int)got_low);
            errors++;
        } else if (verbose) {
            simple_printf("[OK] block=%d low = 0x%x\n", (int)block, (int)got_low);
        }

        if (got_high != expected_high) {
            simple_printf("[ERROR] block=%d high expected=0x%x got=0x%x\n",
                          (int)block,
                          (int)expected_high,
                          (int)got_high);
            errors++;
        } else if (verbose) {
            simple_printf("[OK] block=%d high = 0x%x\n", (int)block, (int)got_high);
        }
    }

    return errors;
}

int dma_test_is_busy(void)
{
    return (DMA->ctrl & DMA_CTRL_BUSY_MASK) != 0u;
}

int dma_test_wait_done(uint32_t timeout)
{
    while (dma_test_is_busy()) {
        if (timeout == 0u) {
            return -1;
        }

        timeout--;
    }

    return 0;
}
