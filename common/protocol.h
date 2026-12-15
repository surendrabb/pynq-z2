/* Result packet, little-endian, 40 bytes. Must stay byte-identical to
 * common/protocol.py and quest/Assets/Scripts/Protocol.cs.
 *
 * The spec table totals 39 bytes with `pad u8[2]`; this header uses a 3-byte pad
 * so the struct really is 40. crc32 covers the first 36 bytes.
 *
 * Shenanigans avoided on purpose: no bitfields, explicit little-endian field
 * order, compiler packing asserted below.
 */
#ifndef COMMON_PROTOCOL_H
#define COMMON_PROTOCOL_H

#include <stddef.h>
#include <stdint.h>

#define PKT_MAGIC      0xD1A5u
#define PKT_VERSION    1u
#define PKT_K          5u
#define PKT_SIZE       40u
#define PKT_CRC_OFFSET 36u

#define CHANNEL_A 1u
#define CHANNEL_B 2u
#define CHANNEL_C 3u
#define CHANNEL_D 4u

#define STATUS_OK    0u
#define STATUS_FAULT 1u

typedef struct __attribute__((packed)) {
    uint16_t magic;
    uint8_t  version;
    uint8_t  channel_id;
    uint32_t frame_id;
    uint64_t t_send_ns;
    uint8_t  status;
    uint8_t  k;
    uint8_t  class_ids[PKT_K];
    int16_t  logits_q[PKT_K];
    uint8_t  pad[3];
    uint32_t crc32;
} pkt_result_t;

_Static_assert(sizeof(pkt_result_t) == PKT_SIZE, "packet must be 40 bytes");
_Static_assert(offsetof(pkt_result_t, crc32) == PKT_CRC_OFFSET, "crc position");

/* crc32 (IEEE, reflected, poly 0xEDB88320, init/final 0xFFFFFFFF) over the
 * packet body, stored by the caller into `crc32`. */
static inline uint32_t pkt_crc32(const uint8_t *data, size_t len)
{
    uint32_t crc = 0xFFFFFFFFu;
    for (size_t i = 0; i < len; i++) {
        crc ^= data[i];
        for (int b = 0; b < 8; b++)
            crc = (crc >> 1) ^ (0xEDB88320u & (~(crc & 1u) + 1u));
    }
    return ~crc;
}

static inline uint32_t pkt_seal(pkt_result_t *p)
{
    p->magic = PKT_MAGIC;
    p->version = PKT_VERSION;
    p->k = PKT_K;
    p->crc32 = pkt_crc32((const uint8_t *)p, PKT_CRC_OFFSET);
    return p->crc32;
}

static inline int pkt_valid(const pkt_result_t *p)
{
    return p->magic == PKT_MAGIC && p->version == PKT_VERSION &&
           p->k == PKT_K && p->crc32 == pkt_crc32((const uint8_t *)p, PKT_CRC_OFFSET);
}

static inline int16_t pkt_quantise_logit(float v)
{
    long q = (long)(v * 256.0f + (v >= 0.0f ? 0.5f : -0.5f));
    if (q > 32767) q = 32767;
    if (q < -32768) q = -32768;
    return (int16_t)q;
}

#endif /* COMMON_PROTOCOL_H */
