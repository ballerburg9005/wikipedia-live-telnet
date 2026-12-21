/* C64 terminal: KERNAL user-port RS232 or explicitly selected 6551 ACIA.
 * F1 view/return to text, F3 quit.  Bitmap uses VIC bank 3 and RAM under ROM. */
#include "wire.h"
#include <cbm.h>
#include <conio.h>
#include <string.h>
#define M(a) (*(volatile unsigned char*)(a))
static uint16_t acia;
static uint8_t mode,graphic,lastcr,dd00,d011,d016,d018,d020,d021;
static uint8_t rx(void){
    uint8_t c;
    if(mode)return (M(acia+1)&8)?M(acia):0;
    cbm_k_chkin(2);c=cbm_k_getin();cbm_k_clrch();return c;
}
static void tx(uint8_t c){
    uint16_t tries=65535u;
    if(mode){
        while(!(M(acia+1)&0x10)){if(!--tries)return;}
        M(acia)=c;
    }else{cbm_k_ckout(2);cbm_k_bsout(c);cbm_k_clrch();}
}
static void print0(const char *s){while(*s){uint8_t c=*s++;if(c!=10)cbm_k_bsout(c);}}
void nic_text(uint8_t c){
    if(c==13){cbm_k_bsout(13);lastcr=1;return;}
    if(c==10){if(!lastcr)cbm_k_bsout(13);lastcr=0;return;}
    lastcr=0;
    if(c==8){cbm_k_bsout(20);return;}
    if(c>=97&&c<=122)c-=32;
    else if(c>=65&&c<=90)c+=128;
    if(c>=32&&c!=127)cbm_k_bsout(c);
}
void nic_picture(void){print0("\r\n[M1 verified - F1 view picture]\r\n");}
void nic_bad_frame(void){print0("\r\n[Bad M1 - request again]\r\n");}
static void textmode(void){
    M(0xd011)=d011;M(0xd016)=d016;M(0xd018)=d018;
    M(0xdd00)=(M(0xdd00)&0xfc)|(dd00&3);
    M(0xd020)=d020;M(0xd021)=d021;graphic=0;
}
static void view(void){
    uint8_t y,x,b,scale,n;
    uint16_t off;
    const uint8_t *row;
    if(graphic){textmode();return;}
    if(!nic_valid){print0("\r\nNo verified picture.\r\n");return;}
    dd00=M(0xdd00);d011=M(0xd011);d016=M(0xd016);d018=M(0xd018);d020=M(0xd020);d021=M(0xd021);
    scale=nic_width==80?4:nic_width==160?2:1;
    memset((void*)0xc000,0x01,1000);
    for(y=0;y<200;y++){
        row=nic_image+8+(uint16_t)(y/scale)*(nic_width/8);
        off=(uint16_t)(y>>3)*320+(y&7);
        for(x=0;x<40;x++){
            b=row[x/scale];
            if(scale==2){
                n=(x&1)?b&15:b>>4;
                b=(n&8?0xc0:0)|(n&4?0x30:0)|(n&2?12:0)|(n&1?3:0);
            }else if(scale==4){
                n=(b>>(6-2*(x&3)))&3;
                b=(n&2?0xf0:0)|(n&1?15:0);
            }
            M(0xe000+off)=b;off+=8;
        }
    }
    M(0xdd00)=M(0xdd00)&0xfc;M(0xd018)=0x08;
    M(0xd016)=d016&0xef;M(0xd011)=(d011&0x7f)|0x20;
    M(0xd020)=0;M(0xd021)=1;graphic=1;
}
static uint8_t setup(void){
    uint8_t k,b;
    char config[3];
    print0("Serial: 1 user port, 2 ACIA DE00, 3 ACIA DF00.\r\n");
    do{k=cgetc();}while(k<'1'||k>'3');
    mode=k!='1';acia=k=='2'?0xde00:0xdf00;
    print0("Baud: 1=300 2=600 3=1200");
    if(mode)print0(" 4=2400 5=4800 6=9600");
    print0("\r\n");
    do{k=cgetc();}while(k<'1'||k>(mode?'6':'3'));
    switch(k){case '1':b=6;break;case '2':b=7;break;case '3':b=8;break;case '4':b=10;break;case '5':b=12;break;default:b=14;}
    if(mode){M(acia+1)=0;M(acia+2)=0x0b;M(acia+3)=0x10|b;return 1;}
    config[0]=b;config[1]=0;config[2]=0;
    /* One-byte KERNAL RS232 configuration; default command register. */
    cbm_k_setlfs(2,2,0);cbm_k_setnam(config);
    if(cbm_k_open()!=0){print0("RS232 open failed.\r\n");return 0;}
    return 1;
}
int main(void){
    uint8_t c;
    nic_reset();graphic=lastcr=0;cbm_k_bsout(14);clrscr();
    if(!setup())return 1;
    print0("NIC / F1 picture, F3 quit / use dumb ASCII 40 cols.\r\n");
    for(;;){
        c=rx();if(c)nic_feed(c);
        if(!kbhit())continue;
        c=cgetc();
        if(c==0x85){view();continue;}
        if(c==0x86)break;
        if(graphic)textmode();
        if(c>=0xc1&&c<=0xda)c-=128;
        else if(c>=0x41&&c<=0x5a)c+=32;
        else if(c==20)c=8;
        else if(c==0x11)c=106;else if(c==0x91)c=107;
        else if(c==0x1d)c=108;else if(c==0x9d)c=104;
        if(c==13||c==8||(c>=32&&c<127))tx(c);
    }
    if(graphic)textmode();if(!mode)cbm_k_close(2);
    return 0;
}
