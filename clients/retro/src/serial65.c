/* Native cc65 serial client with statically linked hardware driver.
 * Wire ASCII is deliberately independent of the target's charmap. */
#include "wire.h"
#include <conio.h>
#include <serial.h>
#include <stdio.h>
#include <stdint.h>
#if defined(NIC_APPLE)
#include <apple2.h>
#ifdef __APPLE2ENH__
extern void a2e_ssc_ser[];
#define DRIVER a2e_ssc_ser
#else
#define DRIVER a2_ssc_ser
#endif
#define MACHINE "APPLE II / SSC"
#elif defined(NIC_ATARI)
#include <atari.h>
#ifdef __ATARIXL__
#define DRIVER atrxrdev_ser
#else
#define DRIVER atrrdev_ser
#endif
#define MACHINE "ATARI / R:"
#elif defined(NIC_C128)
#include <c128.h>
#include <cbm.h>
#define DRIVER c128_swlink_ser
#define MACHINE "C128 / SWIFTLINK"
#define CBM_TEXT 1
#elif defined(NIC_C64)
#include <c64.h>
#include <cbm.h>
#define DRIVER c64_swlink_ser
#define MACHINE "C64 / SWIFTLINK"
#define CBM_TEXT 1
#elif defined(NIC_PLUS4)
#include <plus4.h>
#include <cbm.h>
#define DRIVER plus4_stdser_ser
#define MACHINE "PLUS/4 / RS232"
#define CBM_TEXT 1
#elif defined(NIC_ATMOS)
#include <atmos.h>
#define DRIVER atmos_acia_ser
#define MACHINE "ORIC / ACIA"
#else
#error Select the native serial driver.
#endif

static uint8_t lastcr;
static void local(const char *s) {
#ifdef CBM_TEXT
    while(*s){uint8_t c=*s++;if(c!=10)cbm_k_bsout(c);}
#else
    cputs(s);
#endif
}
static void newline(void) {
#ifdef CBM_TEXT
    cbm_k_bsout(13);
#else
    cputc('\r');cputc('\n');
#endif
}
void nic_text(uint8_t c) {
    if(c==13){newline();lastcr=1;return;}
    if(c==10){if(!lastcr)newline();lastcr=0;return;}
    lastcr=0;
#ifdef CBM_TEXT
    if(c==8){cbm_k_bsout(20);return;}
    if(c>=97&&c<=122)c-=32;
    else if(c>=65&&c<=90)c+=128;
    if(c>=32&&c!=127)cbm_k_bsout(c);
#else
    if(c==8){if(wherex())gotoxy(wherex()-1,wherey());return;}
    if(c>=32&&c<127)cputc(c);
#endif
}
void nic_picture(void){newline();
#ifndef NIC_ATMOS
local("[Legacy bitmap verified; Ctrl-X S saves and exits]");
#else
local("[Bitmap ignored; text-only client]");
#endif
newline();}
void nic_bad_frame(void){newline();local("[Bad bitmap; request again]");newline();}
static uint8_t choose(uint8_t low,uint8_t high){
    uint8_t c;do{c=cgetc();}while(c<low||c>high);return c;
}
static uint8_t ascii_key(uint8_t c){
    if(c==CH_ENTER)return 13;
#ifdef NIC_APPLE
    /* Left arrow and Backspace are identical on many Apple II keyboards. */
    if(c==8)return 8;
    if(c==21)return 108;
#else
#ifdef CH_DEL
    if(c==CH_DEL)return 8;
#endif
#ifdef CH_CURS_UP
    if(c==CH_CURS_UP)return 107;
#endif
#ifdef CH_CURS_DOWN
    if(c==CH_CURS_DOWN)return 106;
#endif
#ifdef CH_CURS_LEFT
    if(c==CH_CURS_LEFT)return 104;
#endif
#ifdef CH_CURS_RIGHT
    if(c==CH_CURS_RIGHT)return 108;
#endif
#endif
#ifdef CBM_TEXT
    if(c>=193&&c<=218)return c-128;
    if(c>=65&&c<=90)return c+32;
#endif
    return c;
}
static uint8_t transmit(uint8_t c){
    uint16_t left=20000;
    uint8_t rc;
    do{
        rc=ser_put((char)c);
        if(rc==SER_ERR_OK)return 1;
    }while(rc==SER_ERR_OVERFLOW&&--left);
    newline();local("[Serial TX busy/error; retry key]");newline();return 0;
}
#ifndef NIC_ATMOS
static void save_picture(void){
    /* Close serial before disk I/O, particularly Atari concurrent R: mode.
     * Raw portable P4 bitmap: all bytes are ASCII, regardless of charmap. */
    static const uint8_t h80[]={80,52,10,56,48,32,53,48,10};
    static const uint8_t h160[]={80,52,10,49,54,48,32,49,48,48,10};
    static const uint8_t h320[]={80,52,10,51,50,48,32,50,48,48,10};
    const uint8_t *head=nic_width==80?h80:nic_width==160?h160:h320;
    uint8_t hlen=nic_width==80?sizeof(h80):sizeof(h160);
    FILE *f;
    unsigned n;
    char name[24];
    if(!nic_valid){local("No verified bitmap.");newline();return;}
    for(n=1;n<100;n++){
#ifdef NIC_ATARI
        sprintf(name,"D:NIC%04u.PBM",n);
#else
        sprintf(name,"NIC%04u.PBM",n);
#endif
        f=fopen(name,"rb");
        if(!f)break;
        fclose(f);
    }
    if(n==100){local("No unused filename.");newline();return;}
    f=fopen(name,"wb");
    if(!f){local("Cannot create PBM file.");newline();return;}
    n=(fwrite(head,1,hlen,f)==hlen &&
       fwrite(nic_image+8,1,nic_length-8,f)==nic_length-8);
    if(fclose(f)!=0)n=0;
    local(n?"Saved: ":"Disk write failed: ");local(name);newline();
}

#endif
int main(void){
    static const uint8_t rates[]={SER_BAUD_300,SER_BAUD_600,SER_BAUD_1200,SER_BAUD_2400,SER_BAUD_4800,SER_BAUD_9600};
    struct ser_params p;
    uint8_t c,k,rc,save=0,cols,rows,flow;
    char b;
    char info[45];
#ifdef CBM_TEXT
    cbm_k_bsout(14);
#endif
#if defined(NIC_C128) && defined(NIC_80COL)
    videomode(VIDEOMODE_80COL);
#endif
    clrscr();nic_reset();lastcr=0;
    local("WIKI TELNET NIC / " MACHINE);newline();
    rc=ser_install((void*)DRIVER);
    if(rc!=SER_ERR_OK){local("Serial driver installation failed.");newline();return 1;}
#ifdef NIC_APPLE
    local("SSC slot (1-7; //c port is 2): ");k=choose('1','7');newline();
    if(ser_apple2_slot(k-'0')!=SER_ERR_OK){local("Slot unavailable.");ser_uninstall();return 1;}
#endif
    local("Baud (1=300 2=600 3=1200");newline();
    local("4=2400 5=4800 6=9600): ");k=choose('1','6');newline();
#ifdef NIC_APPLE
    local("Flow: 1=none 2=RTS/CTS: ");flow=choose('1','2');newline();
#else
    /* All other selected cc65 drivers require hardware flow control. */
    flow='2';local("RTS/CTS required; configure modem/bridge.");newline();
#endif
    p.baudrate=rates[k-'1'];p.databits=SER_BITS_8;p.stopbits=SER_STOP_1;
    p.parity=SER_PAR_NONE;p.handshake=flow=='2'?SER_HS_HW:SER_HS_NONE;
    rc=ser_open(&p);
    if(rc!=SER_ERR_OK){sprintf(info,"Serial open failed (%u).",rc);local(info);newline();ser_uninstall();return 1;}
    screensize(&cols,&rows);
    sprintf(info,"Use %ux%u dumb ASCII; graphics none.",cols,rows);local(info);newline();
#ifndef NIC_ATMOS
    local("Optional legacy companion mono; Ctrl-X menu.");newline();
#else
    local("Text only; Ctrl-X menu.");newline();
#endif
    local("Dial modem or wait for serial bridge.");newline();
    for(;;){
        rc=ser_get(&b);
        if(rc==SER_ERR_OK)nic_feed((uint8_t)b);
        if(!kbhit())continue;
        c=cgetc();
        if(c==24||c==27){
            newline();
#ifndef NIC_ATMOS
            local("LOCAL: S save+exit, Q exit, other resume");
#else
            local("LOCAL: Q exit, other resume");
#endif
            newline();
            k=ascii_key(cgetc())&0xdf;
#ifndef NIC_ATMOS
            if(k==83){save=1;break;}
#endif
            if(k==81)break;
            continue;
        }
        c=ascii_key(c);
        if(c==13||c==8||c==3||(c>=32&&c<127))transmit(c);
    }
    ser_close();ser_uninstall();
#ifndef NIC_ATMOS
    if(save)save_picture();
#endif
    return 0;
}
