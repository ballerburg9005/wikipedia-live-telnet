#ifndef NIC_WIRE_H
#define NIC_WIRE_H
#include <stdint.h>
#define NIC_MAX_IMAGE 8008u
/* One bounded packed image; no dynamic memory and no full-frame text buffer. */
extern uint8_t nic_image[NIC_MAX_IMAGE];
extern uint16_t nic_width,nic_height,nic_length,nic_crc;
extern uint8_t nic_valid;
void nic_reset(void);
void nic_feed(uint8_t c);
/* Platform callbacks; image is valid only after END and CRC verification. */
void nic_text(uint8_t c);
void nic_picture(void);
void nic_bad_frame(void);
uint16_t nic_crc_byte(uint16_t crc,uint8_t byte);
#endif
