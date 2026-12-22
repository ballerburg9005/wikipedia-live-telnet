/* Executed as 8086 DOS in the Unicorn fixture, not a graphics simulation.
 * Generate C1 frames independently and drive the exact linked parser/video.
 */
#include "nicvideo.h"
#include <string.h>
static NicByte payload[16006];
static const char alphabet[]="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
static const char expected_text[]="BEGIN ordinary text\r\nARTICLE";
static NicWord text_seen=0;
static bool bad_text=false;
static void text_callback(const NicByte *data,NicWord len){
    for(NicWord i=0;i<len;i++){
        if(text_seen>=sizeof(expected_text)-1||data[i]!=(NicByte)expected_text[text_seen])bad_text=true;
        text_seen++;
    }
}
static void feed(const char *p){nic_feed((const NicByte *)p,(NicWord)strlen(p));}
/* Reference bit-at-a-time CCITT, independent from the production table. */
static NicWord crc_byte(NicWord crc,NicByte x){
    crc^=(NicWord)x<<8;
    for(NicByte b=0;b<8;b++)crc=(NicWord)((crc<<1)^((crc&0x8000)?0x1021:0));
    return crc;
}
static void frame(NicByte scale,bool compressed,bool corrupt){
    NicWord width=80/scale,height=200/scale,n=6;
    payload[0]='C';payload[1]='1';payload[2]=scale;payload[3]=(NicByte)compressed;
    NicWord crc=0xffffu;
    for(NicByte h=0;h<4;h++)crc=crc_byte(crc,payload[h]);
    for(NicWord y=0;y<height;y++){
        NicByte v=(NicByte)((y&1)?0xe4:0x1b);
        if(compressed){payload[n++]=(NicByte)(0x80|width-1);payload[n++]=v;}
        for(NicWord x=0;x<width;x++){
            crc=crc_byte(crc,v);
            if(!compressed)payload[n++]=v;
        }
    }
    if(corrupt)crc^=1;
    payload[4]=(NicByte)(crc>>8);payload[5]=(NicByte)crc;
    feed("BEGIN RNET-CGA ");
    char digits[6];NicWord q=n;NicByte pos=sizeof(digits);digits[--pos]=0;
    do{digits[--pos]=(char)('0'+q%10);q/=10;}while(q);
    feed(digits+pos);
    feed(" 0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef\r\n");
    for(NicWord i=0;i<n;i+=3){
        NicByte a=payload[i],b=(i+1<n)?payload[i+1]:0,c=(i+2<n)?payload[i+2]:0;
        NicByte encoded[4]={(NicByte)alphabet[a>>2],(NicByte)alphabet[((a&3)<<4)|(b>>4)],
            (NicByte)((i+1<n)?alphabet[((b&15)<<2)|(c>>6)]:'='),
            (NicByte)((i+2<n)?alphabet[c&63]:'=')};
        nic_feed(encoded,1);nic_feed(encoded+1,3);
        if((i%48)==0)feed("\r\n");
    }
    feed("\r\nEND RNET-CGA");
}
int main(){
    if(!nic_video_open())return 5;
    nic_init(text_callback,nic_video_picture,nic_video_status);
    feed("BE");feed("GIN ordinary text\r\n");
    for(NicByte scale=1;scale<=4;scale*=2){
        frame(scale,false,false);
        frame(scale,true,false);
    }
    frame(2,true,true);
    feed("ARTICLE");
    nic_interrupt();
    nic_video_close();
    return bad_text||text_seen!=sizeof(expected_text)-1?6:0;
}
