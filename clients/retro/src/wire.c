#include "wire.h"
#include <string.h>
uint8_t nic_image[NIC_MAX_IMAGE];
uint16_t nic_width,nic_height,nic_length,nic_crc;
uint8_t nic_valid;
/* Numeric wire constants: cc65 target charmaps must never translate ASCII. */
static const char prefix[]={66,69,71,73,78,32,82,78,69,84,45,77,49,32,0};
static const char ending[]={69,78,68,32,82,78,69,84,45,77,49,0};
static uint8_t state,match,line_len,quad_len,quad[4],bad,padded,body_mode;
static uint16_t expected,received,chars;
static char line[97];
enum {TEXT,HEADER,BODY};
enum {PROBE,PAYLOAD,MARKER};
uint16_t nic_crc_byte(uint16_t crc,uint8_t byte){
    /* Nibble lookup: bounded ROM cost, substantially less work than eight
       shift/XOR iterations for each byte on an unbuffered 8-bit UART. */
    static const uint16_t t[16]={0x0000,0x1021,0x2042,0x3063,
        0x4084,0x50a5,0x60c6,0x70e7,0x8108,0x9129,0xa14a,0xb16b,
        0xc18c,0xd1ad,0xe1ce,0xf1ef};
    crc=(uint16_t)((crc<<4)^t[(crc>>12)^(byte>>4)]);
    crc=(uint16_t)((crc<<4)^t[(crc>>12)^(byte&15)]);
    return crc;
}
void nic_reset(void){
    state=TEXT;match=line_len=quad_len=bad=padded=0;
    expected=received=chars=0;nic_valid=0;nic_crc=0xffffu;body_mode=PROBE;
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
        if(!bad&&header(line)){state=BODY;}
        else{state=TEXT;nic_bad_frame();}
    }else if(body_mode==MARKER&&!strcmp(line,ending)){
        state=TEXT;finish_frame();
    }else if(body_mode==MARKER&&!strncmp(line,prefix,sizeof(prefix)-1)){
        nic_valid=0;nic_bad_frame();
        /* A fresh header can recover from a corrupt/interrupted body. */
        state=header(line+sizeof(prefix)-1)?BODY:TEXT;
    }else if(body_mode!=PAYLOAD){
        for(i=0;i<line_len;i++)base64_char((uint8_t)line[i]);
    }
    line_len=0;body_mode=PROBE;
}
void nic_feed(uint8_t c){
    uint8_t i;
    if(state==TEXT){
        if(c==(uint8_t)prefix[match]){
            if(++match==sizeof(prefix)-1){state=HEADER;line_len=0;match=0;nic_valid=0;bad=0;}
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
    if(state==BODY&&body_mode==PAYLOAD){base64_char(c);return;}
    if(line_len<sizeof(line)-1)line[line_len++]=(char)c;
    else{bad=1;return;}
    if(state==BODY&&body_mode==PROBE){
        /* Hold only potential control prefixes, not an entire Base64
           line. Decode the rest as received to avoid a burst on CR/LF. */
        if(line_len<=sizeof(prefix)-1&&!memcmp(line,prefix,line_len)){
            if(line_len==sizeof(prefix)-1)body_mode=MARKER;
            return;
        }
        if(line_len<=sizeof(ending)-1&&!memcmp(line,ending,line_len)){
            if(line_len==sizeof(ending)-1)body_mode=MARKER;
            return;
        }
        for(i=0;i<line_len;i++)base64_char((uint8_t)line[i]);
        line_len=0;body_mode=PAYLOAD;
    }
}
