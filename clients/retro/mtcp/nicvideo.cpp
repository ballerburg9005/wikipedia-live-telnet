/* GPL-3.0-or-later. IBM CGA I/O only; do not invoke BIOS video modes.
 * An actual second CGA-compatible adapter and MDA primary are required.
 */
#include <dos.h>
#include <conio.h>
#include "nicvideo.h"
static bool opened=false;
static const NicByte text_regs[16]={0x71,0x50,0x5a,0x0a,0x1f,6,0x19,0x1c,2,7,6,7,0,0,0,0};
static const NicByte gfx_regs[16]={0x38,0x28,0x2d,0x0a,0x7f,6,0x64,0x70,2,1,6,7,0,0,0,0};

static void mode(const NicByte *regs,NicByte enable){
    outp(0x3d8,0);
    for(NicByte i=0;i<16;i++){
        outp(0x3d4,i);outp(0x3d5,regs[i]);
    }
    outp(0x3d9,0x30); /* cyan, magenta, white on black, high intensity */
    outp(0x3d8,enable);
}
static void message(const char *s){
    mode(text_regs,0x21); /* text display blank while writing it */
    volatile NicWord __far *screen=(volatile NicWord __far *)MK_FP(0xb800,0);
    NicWord i=0;
    while(*s&&i<80)screen[i++]=(NicWord)(0x0f00|(NicByte)*s++);
    while(i<2000)screen[i++]=0x0720;
    outp(0x3d8,0x29);
}
bool nic_video_open(void){
    /* Detect an actual status-register retrace transition before writing
       anything to B800. A floating/open bus must not pass the test. */
    NicByte before=(NicByte)(inp(0x3da)&8);
    bool toggled=false;
    for(unsigned long i=0;i<100000UL;i++){
        if((inp(0x3da)&8)!=before){toggled=true;break;}
    }
    if(!toggled)return false;
    volatile NicWord __far *probe=(volatile NicWord __far *)MK_FP(0xb800,0);
    NicWord saved=*probe;*probe=0x5a3c;bool ok=(*probe==0x5a3c);
    *probe=0xa5c3;ok=ok&&(*probe==0xa5c3);*probe=saved;
    if(!ok)return false;
    opened=true;message("NIC NETWORK GRAPHICS / STANDBY");return true;
}
void nic_video_close(void){
    if(opened){message("NIC NETWORK GRAPHICS / SESSION CLOSED");opened=false;}
}
void nic_video_status(NicByte status){
    if(opened)message(status==NIC_RECEIVING?"NIC NETWORK GRAPHICS / RECEIVING C1 FRAME":"NIC NETWORK GRAPHICS / INVALID FRAME - RETRY");
}
void nic_video_picture(const NicByte *raw,NicByte scale){
    if(!opened||(scale!=1&&scale!=2&&scale!=4))return;
    /* Do not show partially rendered or unchecked graphics. Blank the
       color board only, then fill actual interleaved CGA scanline RAM. */
    mode(gfx_regs,0x02);
    volatile NicByte __far *screen=(volatile NicByte __far *)MK_FP(0xb800,0);
    NicByte line[80];
    for(NicWord y=0;y<200;y++){
        NicWord offset=(NicWord)((y&1)*8192+(y>>1)*80);
        nic_cga_row(raw,scale,y,line);
        for(NicWord x=0;x<80;x++)screen[offset+x]=line[x];
    }
    outp(0x3d8,0x0a);
}
