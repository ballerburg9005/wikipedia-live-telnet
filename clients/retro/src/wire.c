#include "wire.h"
#include <string.h>
uint8_t nic_image[NIC_MAX_IMAGE];
uint16_t nic_width,nic_height,nic_length,nic_crc;
uint8_t nic_valid;
/* Numeric wire constants: cc65 target charmaps must never translate ASCII. */
static const char prefix[]={66,69,71,73,78,32,82,78,69,84,45,77,49,32,0};
static const char ending[]={69,78,68,32,82,78,69,84,45,77,49,0};
static uint8_t state,match,line_len,quad_len,quad[4],bad,padded;
static uint16_t expected,received,chars;
static char line[97];
enum {TEXT,HEADER,BODY};
uint16_t nic_crc_byte(uint16_t crc,uint8_t byte){
    uint8_t i;
    crc^=(uint16_t)byte<<8;
    for(i=0;i<8;i++)crc=(uint16_t)((crc<<1)^((crc&0x8000u)?0x1021u:0u));
    return crc;
}
void nic_reset(void){
    state=TEXT;match=line_len=quad_len=bad=padded=0;
    expected=received=chars=0;nic_valid=0;nic_crc=0xffffu;
}
static uint8_t hexchar(uint8_t c){return (c>=48&&c<=57)||(c>=97&&c<=102);}
static uint8_t header(const char *p){
    uint16_t n=0;uint8_t digits=0,i;
    while(*p>=48&&*p<=57){
        if(++digits>4)return 0;
        n=(uint16_t)(n*10u+(uint8_t)(*p++-48));
    }
    if(!digits||*p++!=32||(n!=508u&&n!=2008u&&n!=8008u))return 0;
    for(i=0;i<64;i++){if(!*p||!hexchar((uint8_t)*p++))return 0;}
    if(*p)return 0;
    expected=n;received=chars=0;quad_len=bad=padded=0;nic_crc=0xffffu;nic_valid=0;
    return 1;
}
static uint8_t b64(uint8_t c){
    if(c>=65&&c<=90)return c-65;
    if(c>=97&&c<=122)return c-97+26;
    if(c>=48&&c<=57)return c-48+52;
    if(c==43)return 62;
    if(c==47)return 63;
    if(c==61)return 64;
    return 255;
}
static void byte_in(uint8_t v){
    if(received>=expected){bad=1;return;}
    nic_image[received]=v;
    if(received!=6&&received!=7)nic_crc=nic_crc_byte(nic_crc,v);
    ++received;
}
static void base64_char(uint8_t c){
    uint8_t a,b,d,e;
    if(bad)return;
    c=b64(c);
    if(c>64||padded){bad=1;return;}
    quad[quad_len++]=c;
    if(quad_len<4)return;
    quad_len=0;a=quad[0];b=quad[1];d=quad[2];e=quad[3];
    if(a>=64||b>=64||(d==64&&e!=64)||(d==64&&(b&15))||(e==64&&d<64&&(d&3))){bad=1;return;}
    byte_in((uint8_t)((a<<2)|(b>>4)));
    if(d==64){padded=1;return;}
    byte_in((uint8_t)((b<<4)|(d>>2)));
    if(e==64){padded=1;return;}
    byte_in((uint8_t)((d<<6)|e));
}
static void finish_frame(void){
    uint16_t w,h,crc;
    if(bad||quad_len||received!=expected||nic_image[0]!=77||nic_image[1]!=49)goto fail;
    w=(uint16_t)(((uint16_t)nic_image[2]<<8)|nic_image[3]);
    h=(uint16_t)(((uint16_t)nic_image[4]<<8)|nic_image[5]);
    crc=(uint16_t)(((uint16_t)nic_image[6]<<8)|nic_image[7]);
    if(!((w==80&&h==50&&expected==508)||(w==160&&h==100&&expected==2008)||(w==320&&h==200&&expected==8008))||crc!=nic_crc)goto fail;
    nic_width=w;nic_height=h;nic_length=received;nic_valid=1;nic_picture();return;
fail:
    nic_valid=0;nic_bad_frame();
}
static void complete_line(void){
    uint8_t i;
    line[line_len]=0;
    if(state==HEADER){
        if(header(line)){state=BODY;}
        else{state=TEXT;nic_bad_frame();}
    }else if(!strcmp(line,ending)){
        state=TEXT;finish_frame();
    }else if(!strncmp(line,prefix,sizeof(prefix)-1)){
        nic_valid=0;nic_bad_frame();
        state=header(line+sizeof(prefix)-1)?BODY:TEXT;
    }else{
        for(i=0;i<line_len;i++)base64_char((uint8_t)line[i]);
    }
    line_len=0;
}
void nic_feed(uint8_t c){
    uint8_t i;
    if(state==TEXT){
        if(c==(uint8_t)prefix[match]){
            if(++match==sizeof(prefix)-1){state=HEADER;line_len=0;match=0;nic_valid=0;}
            return;
        }
        for(i=0;i<match;i++)nic_text((uint8_t)prefix[i]);
        match=0;
        if(c==(uint8_t)prefix[0])match=1;else nic_text(c);
        return;
    }
    if(state==BODY&&++chars>16000u){state=TEXT;match=line_len=0;nic_valid=0;nic_bad_frame();return;}
    if(c==13)return;
    if(c==10){complete_line();return;}
    if(line_len<sizeof(line)-1)line[line_len++]=(char)c;
    else{bad=1;}
}
