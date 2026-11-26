#ifndef PRESENT_SW_H
#define PRESENT_SW_H

#include <stdint.h>

typedef struct {
    uint64_t kl;
    uint64_t kh;
} present_sw_key_t;

uint64_t present_sw_encrypt_block(uint64_t plaintext, present_sw_key_t key);

uint32_t present_by_software(int cbc_mode, uint32_t num_blocks, int verbose);

#endif
