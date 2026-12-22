/* GPL-3.0-or-later. Direct, independent CGA adapter, MDA remains primary. */
#ifndef NICVIDEO_H
#define NICVIDEO_H
#include "nicwire.h"
bool nic_video_open(void);
void nic_video_close(void);
void nic_video_status(NicByte status);
void nic_video_picture(const NicByte *raw,NicByte scale);
#endif
