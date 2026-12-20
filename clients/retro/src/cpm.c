/* CP/M 2.2, Z80, serial terminal and PBM disk receiver. */
#include "wire.h"
#include <string.h>
#include <stdio.h>
static uint8_t dp,sp,rx,tx,ri,ti;
static uint8_t fcb[36],dma[128];
static uint16_t file_no;
static uint16_t bdos(uint16_t fn,uint16_t arg ) __sdcccall(0) __naked {
    fn;arg;
    __asm
    ld hl,#2
    add hl,sp
    ld c,(hl)
    inc hl
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    call 5
    ld l,a
    ld h,#0
    ret
    __endasm;
}
static uint8_t inp(uint16_t port ) __sdcccall(0) __naked {
    port;
    __asm
    ld hl,#2
    add hl,sp
    ld c,(hl)
    ld b,#0
    in a,(c)
    ld l,a
    ret
    __endasm;
}
static void outp(uint16_t port,uint16_t val ) __sdcccall(0) __naked {
    port;val;
    __asm
    ld hl,#2
    add hl,sp
    ld c,(hl)
    inc hl
    inc hl
    ld a,(hl)
    ld b,#0
    out (c),a
    ret
    __endasm;
}
static void put(uint8_t c){bdos(2,c);}
static void puts0(const char *s){while(*s)put(*s++);}
static uint8_t key(void){return (uint8_t)bdos(6,255);}
static uint8_t waitkey(void){uint8_t k;while(!(k=key())){}return k;}
static uint8_t hex(void){
    uint8_t n=0,c,v,count=0;
    for(;;){
        c=waitkey();
        if(c==13&&count){puts0("\r\n");return n;}
        if(c>='0'&&c<='9')v=c-'0';
        else if(c>='A'&&c<='F')v=c-'A'+10;
        else if(c>='a'&&c<='f')v=c-'a'+10;
        else continue;
        if(count<2){n=(uint8_t)((n<<4)|v);++count;put(c);}
    }
}
static uint8_t askhex(const char *s){puts0(s);return hex();}
static void setup(void){
    uint8_t k,b;
    uint16_t div;
    puts0("\r\nUART: 1=8250/16450  2=preconfigured custom\r\n");
    do{k=waitkey();}while(k!='1'&&k!='2');
    if(k=='1'){
        dp=askhex("8250 base port (hex): ");sp=dp+5;
        puts0("Baud: 1=300 2=600 3=1200 4=2400 5=4800 6=9600\r\n");
        do{k=waitkey();}while(k<'1'||k>'6');
        div=(uint16_t)(384u>>(k-'1')); b=dp;
        outp(b+1,0);outp(b+3,0x80);
        outp(b,div&255);outp(b+1,div>>8);
        outp(b+3,3);outp(b+4,3);
        rx=1;tx=0x20;ri=ti=0;
    }else{
        dp=askhex("Data port hex: ");sp=askhex("Status port hex: ");
        rx=askhex("RX ready mask hex: ");tx=askhex("TX ready mask hex: ");
        ri=askhex("RX active-low mask (00 if high): ");ti=askhex("TX active-low mask (00 if high): ");
    }
}
static void send(uint8_t c){
    uint16_t tries=65535;
    while(((inp(sp)^ti)&tx)!=tx){if(!--tries){puts0("\r\nTX timeout\r\n");return;}}
    outp(dp,c);
}
void nic_text(uint8_t c){if(c==13||c==10||c==8||(c>=32&&c<127))put(c);}
void nic_picture(void){puts0("\r\n[M1 picture verified; Ctrl-] S saves PBM]\r\n");}
void nic_bad_frame(void){puts0("\r\n[Bad M1 picture; request again]\r\n");}
static void filename(uint16_t num){
    uint8_t i;
    memset(fcb,0,sizeof(fcb));
    memcpy(fcb+1,"NIC0000 PBM",11);
    for(i=7;i>=4;i--){fcb[i]='0'+num%10;num/=10;}
}
static void save(void){
    const char *head;
    uint8_t hlen,i;
    uint16_t pos=0,total,j;
    if(!nic_valid){puts0("No verified picture.\r\n");return;}
    do{
        if(file_no==9999){puts0("No unused filename.\r\n");return;}
        filename(++file_no);
        if(bdos(15,(uint16_t)fcb)==255)break;
        bdos(16,(uint16_t)fcb);
    }while(1);
    filename(file_no);
    if(bdos(22,(uint16_t)fcb)==255){puts0("Cannot create file.\r\n");return;}
    head=nic_width==80?"P4\n80 50\n":nic_width==160?"P4\n160 100\n":"P4\n320 200\n";
    hlen=strlen(head);total=hlen+nic_length-8;
    bdos(26,(uint16_t)dma);
    while(pos<total){
        for(i=0;i<128;i++){j=pos+i;dma[i]=j<hlen?head[j]:j<total?nic_image[8+j-hlen]:0;}
        if(bdos(21,(uint16_t)fcb)!=0){puts0("Disk write failed.\r\n");break;}
        pos+=128;
    }
    if(bdos(16,(uint16_t)fcb)==255)puts0("Close failed.\r\n");
    bdos(26,0x80);
    if(pos>=total){puts0("Saved ");for(i=1;i<=7;i++)put(fcb[i]);puts0(".PBM\r\n");}
}
void main(void){
    uint8_t c;
    nic_reset();file_no=0;setup();
    puts0("NIC serial / Ctrl-] then S save, C configure, Q quit, other resume.\r\n");
    for(;;){
        if(((inp(sp)^ri)&rx)==rx)nic_feed(inp(dp));
        c=key();
        if(c==29){
            puts0("\r\nLOCAL: S save / C configure / Q quit / other resume\r\n");
            c=waitkey()&0xdf;
            if(c=='Q')return;
            if(c=='S')save();
            if(c=='C')setup();
        }else if(c)send(c);
    }
}
