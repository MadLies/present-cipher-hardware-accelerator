#include <stdint.h>
#include "present_sw.h"
#include "simple_printf.h"
#include "perf_timer.h"
#include "dma_test.h"

static uint64_t sbox(uint64_t d)
{
    switch (d & 0xF) {
        case 0x0: return 0xC;
        case 0x1: return 0x5;
        case 0x2: return 0x6;
        case 0x3: return 0xB;
        case 0x4: return 0x9;
        case 0x5: return 0x0;
        case 0x6: return 0xA;
        case 0x7: return 0xD;
        case 0x8: return 0x3;
        case 0x9: return 0xE;
        case 0xA: return 0xF;
        case 0xB: return 0x8;
        case 0xC: return 0x4;
        case 0xD: return 0x7;
        case 0xE: return 0x1;
        case 0xF: return 0x2;
        default:  return 0x0;
    }
}

static void SBoxLayer(uint64_t *d)
{
    int i;

    for (i = 0; i < 16; i++) {
        uint64_t t = *d >> (4 * i);
        *d = (*d & ~(0xFULL << (4 * i))) | (sbox(t) << (4 * i));
    }
}

static void pLayer(uint64_t *d)
{
#define BIT(i) (((*d) & (0x1ULL << (i))) >> (i))

    *d =
        BIT(63) << 63 | BIT(62) << 47 | BIT(61) << 31 | BIT(60) << 15 |
        BIT(59) << 62 | BIT(58) << 46 | BIT(57) << 30 | BIT(56) << 14 |
        BIT(55) << 61 | BIT(54) << 45 | BIT(53) << 29 | BIT(52) << 13 |
        BIT(51) << 60 | BIT(50) << 44 | BIT(49) << 28 | BIT(48) << 12 |
        BIT(47) << 59 | BIT(46) << 43 | BIT(45) << 27 | BIT(44) << 11 |
        BIT(43) << 58 | BIT(42) << 42 | BIT(41) << 26 | BIT(40) << 10 |
        BIT(39) << 57 | BIT(38) << 41 | BIT(37) << 25 | BIT(36) <<  9 |
        BIT(35) << 56 | BIT(34) << 40 | BIT(33) << 24 | BIT(32) <<  8 |
        BIT(31) << 55 | BIT(30) << 39 | BIT(29) << 23 | BIT(28) <<  7 |
        BIT(27) << 54 | BIT(26) << 38 | BIT(25) << 22 | BIT(24) <<  6 |
        BIT(23) << 53 | BIT(22) << 37 | BIT(21) << 21 | BIT(20) <<  5 |
        BIT(19) << 52 | BIT(18) << 36 | BIT(17) << 20 | BIT(16) <<  4 |
        BIT(15) << 51 | BIT(14) << 35 | BIT(13) << 19 | BIT(12) <<  3 |
        BIT(11) << 50 | BIT(10) << 34 | BIT( 9) << 18 | BIT( 8) <<  2 |
        BIT( 7) << 49 | BIT( 6) << 33 | BIT( 5) << 17 | BIT( 4) <<  1 |
        BIT( 3) << 48 | BIT( 2) << 32 | BIT( 1) << 16 | BIT( 0) <<  0;

#undef BIT
}

static void UpdateKey(present_sw_key_t *k, uint8_t round)
{
    present_sw_key_t tk;

    tk.kl = (k->kl << 61) | (k->kh >> (64 - 61));
    tk.kh = (k->kh << 61) | (k->kl >> (64 - 61));

#define SBOX_NIB(pos) \
    ((tk.kh & ~(0xFULL << ((pos) - 64))) | \
    (sbox((tk.kh & (0xFULL << ((pos) - 64))) >> ((pos) - 64)) << ((pos) - 64)))

    tk.kh = SBOX_NIB(124);
    tk.kh = SBOX_NIB(120);

#undef SBOX_NIB

    tk.kl = (tk.kl & ~(0x3ULL << 62)) |
            (((tk.kl >> 62) ^ (round & 0x3)) << 62);

    tk.kh = (tk.kh & ~0x7ULL) |
            ((tk.kh ^ (round >> 2)) & 0x7ULL);

    *k = tk;
}

static void present_core(uint64_t *d, present_sw_key_t *k)
{
    uint8_t round;

    for (round = 1; round < 32; round++) {
        *d = *d ^ k->kh;
        SBoxLayer(d);
        pLayer(d);
        UpdateKey(k, round);
    }

    *d = *d ^ k->kh;
}

uint64_t present_sw_encrypt_block(uint64_t plaintext, present_sw_key_t key)
{
    uint64_t d = plaintext;

    present_core(&d, &key);

    return d;
}

static volatile uint32_t sw_dst[MAX_TEST_BLOCKS * 2u] __attribute__((aligned(8)));

static present_sw_key_t present_sw_get_key(void)
{
    present_sw_key_t key;

    key.kl = ((uint64_t)K1 << 32) | K0;
    key.kh = ((uint64_t)K3 << 32) | K2;

    return key;
}

static uint64_t present_sw_get_iv(void)
{
    return ((uint64_t)IV1 << 32) | IV0;
}

/*
 * Same deterministic plaintext pattern used by the hardware DMA test.
 */
static uint32_t plain_low(uint32_t block_index)
{
    return 0x11111111u + (0x22222222u * block_index);
}

static uint32_t plain_high(uint32_t block_index)
{
    return 0x22222222u + (0x22222222u * block_index);
}

static uint64_t present_sw_load_plain_block(uint32_t block_index)
{
    uint32_t low  = plain_low(block_index);
    uint32_t high = plain_high(block_index);

    return ((uint64_t)high << 32) | low;
}

static void present_sw_init_buffers(uint32_t num_blocks)
{
    if (num_blocks > MAX_TEST_BLOCKS) {
        num_blocks = MAX_TEST_BLOCKS;
    }

    for (uint32_t i = 0; i < num_blocks * 2u; i++) {
        sw_dst[i] = 0x00000000u;
    }
}

static int present_sw_check_result(int cbc_mode, uint32_t num_blocks, int verbose)
{
    int errors = 0;
    uint64_t previous_cipher = present_sw_get_iv();
    present_sw_key_t key = present_sw_get_key();

    if (num_blocks > MAX_TEST_BLOCKS) {
        num_blocks = MAX_TEST_BLOCKS;
    }

    for (uint32_t block = 0; block < num_blocks; block++) {
        uint64_t plaintext = present_sw_load_plain_block(block);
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

        expected_low  = (uint32_t)(expected_ciphertext & 0xFFFFFFFFu);
        expected_high = (uint32_t)(expected_ciphertext >> 32);

        got_low  = sw_dst[(2u * block) + 0u];
        got_high = sw_dst[(2u * block) + 1u];

        if (got_low != expected_low) {
            simple_printf("[SW ERROR] block=%d low expected=0x%x got=0x%x\n",
                          (int)block,
                          (int)expected_low,
                          (int)got_low);
            errors++;
        } else if (verbose) {
            simple_printf("[SW OK] block=%d low = 0x%x\n", (int)block, (int)got_low);
        }

        if (got_high != expected_high) {
            simple_printf("[SW ERROR] block=%d high expected=0x%x got=0x%x\n",
                          (int)block,
                          (int)expected_high,
                          (int)got_high);
            errors++;
        } else if (verbose) {
            simple_printf("[SW OK] block=%d high = 0x%x\n", (int)block, (int)got_high);
        }
    }

    return errors;
}

uint32_t present_by_software(int cbc_mode, uint32_t num_blocks, int verbose)
{
    present_sw_key_t key;
    uint64_t previous_cipher;
    uint32_t elapsed_cycles;

    if (num_blocks > MAX_TEST_BLOCKS) {
        num_blocks = MAX_TEST_BLOCKS;
    }

    present_sw_init_buffers(num_blocks);

    key = present_sw_get_key();
    previous_cipher = present_sw_get_iv();

    perf_timer_start();

    for (uint32_t i = 0; i < num_blocks; i++) {
        uint64_t plaintext;
        uint64_t cipher_input;
        uint64_t ciphertext;

        plaintext = present_sw_load_plain_block(i);

        if (cbc_mode) {
            cipher_input = plaintext ^ previous_cipher;
        } else {
            cipher_input = plaintext;
        }

        ciphertext = present_sw_encrypt_block(cipher_input, key);

        if (cbc_mode) {
            previous_cipher = ciphertext;
        }

        sw_dst[(2u * i) + 0u] = (uint32_t)(ciphertext & 0xFFFFFFFFu);
        sw_dst[(2u * i) + 1u] = (uint32_t)(ciphertext >> 32);
    }

    elapsed_cycles = perf_timer_elapsed_cycles();

    if (present_sw_check_result(cbc_mode, num_blocks, verbose) != 0) {
        return 0u;
    }

    return elapsed_cycles;
}
