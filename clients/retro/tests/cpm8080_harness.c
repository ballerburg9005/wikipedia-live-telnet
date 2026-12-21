/* Execute the actual 8080-subset binary in a Z80 instruction engine,
 * with CP/M console calls and 8251-like ports modelled. */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <z80ex/z80ex.h>
static unsigned char m[65536],sent[32];
static const unsigned char keys[]="10\r11\r02\r01\r00\r00\rWiki\r";
static const unsigned char response[]="HELLO FROM NIC\r\n";
static size_t ki,rx,tx,li;
static char logbuf[4096];
static unsigned exit_phase;
static Z80EX_BYTE mr(Z80EX_CONTEXT*c,Z80EX_WORD a,int m1,void*d){return m[a];}
static void mw(Z80EX_CONTEXT*c,Z80EX_WORD a,Z80EX_BYTE v,void*d){m[a]=v;}
static Z80EX_BYTE pr(Z80EX_CONTEXT*c,Z80EX_WORD a,void*d){
    if((a&255)==0x11)return 1|(rx<sizeof(response)-1?2:0);
    if((a&255)==0x10&&rx<sizeof(response)-1)return response[rx++];
    return 0;
}
static void pw(Z80EX_CONTEXT*c,Z80EX_WORD a,Z80EX_BYTE v,void*d){
    if((a&255)==0x10 && tx<sizeof(sent))sent[tx++]=v;
}
static Z80EX_BYTE ir(Z80EX_CONTEXT*c,void*d){return 0xff;}
static void bdos(Z80EX_CONTEXT*c){
    unsigned fn=z80ex_get_reg(c,regBC)&255,de=z80ex_get_reg(c,regDE),sp=z80ex_get_reg(c,regSP),a=0;
    if(fn==2){if(li+1<sizeof(logbuf))logbuf[li++]=(char)de;}
    else if(fn==6){
        if(ki<sizeof(keys)-1)a=keys[ki++];
        else if(rx==sizeof(response)-1&&tx==5){
            if(exit_phase==0){a=24;exit_phase=1;}
            else if(exit_phase==1){a='Q';exit_phase=2;}
        }
    }else{fprintf(stderr,"unexpected BDOS %u\n",fn);exit(1);}
    z80ex_set_reg(c,regAF,a<<8);
    z80ex_set_reg(c,regPC,m[sp]|(m[sp+1]<<8));z80ex_set_reg(c,regSP,sp+2);
}
int main(int argc,char **argv){
    if(argc!=2)return 1;
    FILE *f=fopen(argv[1],"rb");if(!f)return 1;fread(m+0x100,1,0x2f00,f);fclose(f);
    m[6]=0;m[7]=0xe0;
    Z80EX_CONTEXT *c=z80ex_create(mr,0,mw,0,pr,0,pw,0,ir,0);
    z80ex_set_reg(c,regPC,0x100);
    unsigned long i;for(i=0;i<2000000;i++){
        unsigned pc=z80ex_get_reg(c,regPC);
        if(!pc)break;if(pc==5)bdos(c);else z80ex_step(c);
    }
    puts(logbuf);
    if(i==2000000||exit_phase!=2||tx!=5||memcmp(sent,"Wiki\r",5)||!strstr(logbuf,"HELLO FROM NIC"))return 1;
    puts("PASS actual 8080-subset CP/M COM, port I/O, bidirectional ASCII, exit");return 0;
}
