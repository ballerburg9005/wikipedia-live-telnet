#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <z80ex/z80ex.h>
static unsigned char m[65536],wire[16000],disk[9000];
static size_t wn,wi,dn,ki;
static unsigned dma=128,phase;
static char logbuf[8192];static unsigned li;
static const unsigned char keys[]="210\r11\r01\r20\r00\r00\r";
static Z80EX_BYTE mr(Z80EX_CONTEXT*c,Z80EX_WORD a,int m1,void*d){return m[a];}
static void mw(Z80EX_CONTEXT*c,Z80EX_WORD a,Z80EX_BYTE v,void*d){m[a]=v;}
static Z80EX_BYTE pr(Z80EX_CONTEXT*c,Z80EX_WORD a,void*d){
    if((a&255)==0x11)return 0x20|(wi<wn);
    if((a&255)==0x10&&wi<wn)return wire[wi++];return 0;
}
static void pw(Z80EX_CONTEXT*c,Z80EX_WORD a,Z80EX_BYTE v,void*d){}
static Z80EX_BYTE ir(Z80EX_CONTEXT*c,void*d){return 0xff;}
static void bdos(Z80EX_CONTEXT*c){
    unsigned fn=z80ex_get_reg(c,regBC)&255, de=z80ex_get_reg(c,regDE),sp=z80ex_get_reg(c,regSP),a=0;
    if(fn==2){if(li<sizeof(logbuf)-1)logbuf[li++]=de; }
    else if(fn==6){
        if(ki<sizeof(keys)-1)a=keys[ki++];
        else if(wi==wn && strstr(logbuf,"verified")){
            if(phase==0){a=29;phase++;}
            else if(phase==1){a='S';phase++;}
            else if(phase==2 && strstr(logbuf,"Saved")){a=29;phase++;}
            else if(phase==3){a='Q';phase++;}
        }
    }else if(fn==15)a=255;
    else if(fn==22||fn==16)a=0;
    else if(fn==26)dma=de;
    else if(fn==21){if(dn+128>sizeof(disk))a=1;else{memcpy(disk+dn,m+dma,128);dn+=128;}}
    else{fprintf(stderr,"unexpected BDOS %u\n",fn);exit(1);}
    z80ex_set_reg(c,regAF,a<<8);
    z80ex_set_reg(c,regPC,m[sp]|(m[sp+1]<<8));z80ex_set_reg(c,regSP,sp+2);
}
int main(int argc,char**argv){
    FILE*f=fopen(argv[1],"rb");if(!f)return 1;fread(m+0x100,1,0x2f00,f);fclose(f);
    f=fopen(argv[2],"rb");if(!f)return 1;wn=fread(wire,1,sizeof(wire),f);fclose(f);
    memset(m+0x3000,0xcc,0x2100);m[6]=0;m[7]=0xe0;
    Z80EX_CONTEXT*c=z80ex_create(mr,0,mw,0,pr,0,pw,0,ir,0);
    z80ex_set_reg(c,regPC,0x100);
    unsigned long i;for(i=0;i<20000000;i++){unsigned pc=z80ex_get_reg(c,regPC);
        if(!pc)break;if(pc==5)bdos(c);else z80ex_step(c);
    }
    printf("%s\n",logbuf);
    if(i==20000000||phase!=4||dn!=512||memcmp(disk,"P4\n80 50\n",9))return 1;
    for(i=0;i<500;i++)if(disk[9+i]!=(i%2?0x55:0xaa))return 2;
    puts("PASS actual Z80 CP/M executable / port I/O / PBM disk records");return 0;
}
