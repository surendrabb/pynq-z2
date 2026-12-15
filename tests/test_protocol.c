/* Cross-check common/protocol.h against the golden bytes produced by
 * tests/test_protocol.py (same field values, same crc). */
#include <stdio.h>
#include <string.h>

#include "../common/protocol.h"

static const uint8_t GOLDEN[PKT_SIZE] = {
    0xa5, 0xd1, 0x01, 0x03, 0xde, 0xc0, 0xad, 0x0b,
    0x00, 0x00, 0x2a, 0x36, 0xfe, 0x9c, 0x97, 0x17,
    0x01, 0x05, 0x03, 0x0b, 0x2a, 0x00, 0x07,
    0x00, 0x80, 0xff, 0xff, 0x00, 0x00, 0x00, 0x01,
    0xff, 0x7f, 0x00, 0x00, 0x00, 0x8e, 0xa7, 0x1c, 0xe3
};

int main(void)
{
    pkt_result_t p;
    memset(&p, 0, sizeof p);

    p.channel_id = CHANNEL_C;
    p.frame_id = 0x0BADC0DEu;
    p.t_send_ns = 1700000000000000000ull;
    p.status = STATUS_FAULT;
    p.class_ids[0] = 3; p.class_ids[1] = 11; p.class_ids[2] = 42;
    p.class_ids[3] = 0; p.class_ids[4] = 7;
    p.logits_q[0] = -32768; p.logits_q[1] = -1; p.logits_q[2] = 0;
    p.logits_q[3] = 256; p.logits_q[4] = 32767;

    pkt_seal(&p);

    if (sizeof(pkt_result_t) != PKT_SIZE) {
        printf("FAIL size %zu\n", sizeof(pkt_result_t));
        return 1;
    }
    if (memcmp(&p, GOLDEN, PKT_SIZE) != 0) {
        printf("FAIL bytes differ\n");
        for (unsigned i = 0; i < PKT_SIZE; i++) {
            const uint8_t got = ((const uint8_t *)&p)[i];
            printf("%02x%s%s", got, got == GOLDEN[i] ? "" : "*",
                   i + 1 == PKT_SIZE ? "\n" : "");
            if (got != GOLDEN[i])
                printf("(idx %u got %02x want %02x)\n", i, got, GOLDEN[i]);
        }
        return 1;
    }
    if (!pkt_valid(&p)) {
        printf("FAIL pkt_valid rejected own packet\n");
        return 1;
    }
    p.class_ids[0] ^= 1;
    if (pkt_valid(&p)) {
        printf("FAIL pkt_valid accepted corrupt packet\n");
        return 1;
    }
    p.class_ids[0] ^= 1;
    if (pkt_quantise_logit(1.5f) != 384 || pkt_quantise_logit(-1000.0f) != -32768) {
        printf("FAIL quantise\n");
        return 1;
    }
    printf("OK: header matches golden bytes, crc, validity, quantise\n");
    return 0;
}
