/*
 * NIC C1 packet decoder and CGA renderer. GPL-3.0-or-later.
 * Independent of TCP and DOS so the identical parser can be tested on a host.
 */
#ifndef NICWIRE_H
#define NICWIRE_H
typedef unsigned char NicByte;
typedef unsigned short NicWord;
typedef void (*NicText)(const NicByte *,NicWord);
typedef void (*NicPicture)(const NicByte *,NicByte);
typedef void (*NicStatus)(NicByte);
enum { NIC_RECEIVING=1,NIC_INVALID=2 };
void nic_init(NicText text,NicPicture picture,NicStatus status);
void nic_feed(const NicByte *data,NicWord len);
void nic_interrupt(void); /* flush held text or abort incomplete frame on ESC */
void nic_cga_row(const NicByte *raw,NicByte scale,NicWord row,NicByte *output);
#endif
