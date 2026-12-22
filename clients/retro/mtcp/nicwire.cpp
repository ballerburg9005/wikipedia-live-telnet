/* GPL-3.0-or-later. NIC C1, printable base64 plus CRC-16/CCITT-FALSE.
 * Only verified complete geometry reaches the rendering callback.
 * DOS large memory model and host builds use the same code.
 */
#include "nicwire.h"
#include <string.h>
static const char prefix[]="BEGIN RNET-CGA ";
static const char footer[]="END RNET-CGA";
enum { TEXT,HEADER,DIGEST,HEADER_END,BODY,FOOTER,DISCARD };
static NicByte state,match,hexcount,quad_len,quad[4],padding,discard_match;
static NicWord length,encoded,count,received,discard_count;
static NicByte packed[16006],raw[16000];
static NicText text_cb;
static NicPicture picture_cb;
static NicStatus status_cb;

static NicWord crc_byte(NicWord crc,NicByte value){
    static const NicWord table[16]={0x0000,0x1021,0x2042,0x3063,0x4084,0x50a5,0x60c6,0x70e7,
        0x8108,0x9129,0xa14a,0xb16b,0xc18c,0xd1ad,0xe1ce,0xf1ef};
    crc=(NicWord)((crc<<4)^table[(crc>>12)^(value>>4)]);
    return (NicWord)((crc<<4)^table[(crc>>12)^(value&15)]);
}
static void reset(void){
    state=TEXT;match=hexcount=quad_len=padding=discard_match=0;
    length=encoded=count=received=discard_count=0;
}
void nic_init(NicText text,NicPicture picture,NicStatus status){
    text_cb=text;picture_cb=picture;status_cb=status;reset();
}
static void fail(void){
    state=DISCARD;match=discard_match=0;discard_count=0;
    status_cb(NIC_INVALID);
}
void nic_interrupt(void){
    if(state==TEXT){if(match)text_cb((const NicByte *)prefix,match);}
    else if(state!=DISCARD)status_cb(NIC_INVALID);
    reset();
}
static bool decode(){
    if(length<7||packed[0]!='C'||packed[1]!='1')return false;
    NicByte scale=packed[2],flag=packed[3];
    if((scale!=1&&scale!=2&&scale!=4)||flag>1)return false;
    NicWord n=(NicWord)(16000/(scale*scale)),i=6,o=0;
    if(!flag){
        if(length-6!=n)return false;
        memcpy(raw,packed+6,n);
        o=n;
    }else{
        while(i<length){
            NicByte c=packed[i++];
            NicWord k=(c&127)+1;
            if(k>n-o)return false;
            if(c&128){
                if(i==length)return false;
                memset(raw+o,packed[i++],k);
            }else{
                if(k>length-i)return false;
                memcpy(raw+o,packed+i,k);i+=k;
            }
            o+=k;
        }
    }
    if(o!=n)return false;
    NicWord crc=0xffffu;
    for(i=0;i<4;i++)crc=crc_byte(crc,packed[i]);
    for(i=0;i<n;i++)crc=crc_byte(crc,raw[i]);
    if(crc!=(NicWord)(((NicWord)packed[4]<<8)|packed[5]))return false;
    picture_cb(raw,scale);
    return true;
}
static NicByte b64(NicByte b){
    if(b>='A'&&b<='Z')return b-'A';
    if(b>='a'&&b<='z')return b-'a'+26;
    if(b>='0'&&b<='9')return b-'0'+52;
    if(b=='+')return 62;
    if(b=='/')return 63;
    if(b=='=')return 64;
    return 255;
}
static bool byte_in(NicByte c){
    if(received>=length)return false;
    packed[received++]=c;
    return true;
}
static bool quartet(){
    NicByte a=quad[0],b=quad[1],c=quad[2],d=quad[3];
    if(a>=64||b>=64||(c==64&&(d!=64||(b&15)))||(d==64&&c<64&&(c&3)))return false;
    if(!byte_in((NicByte)((a<<2)|(b>>4))))return false;
    if(c==64)padding=1;
    else{
        if(!byte_in((NicByte)((b<<4)|(c>>2))))return false;
        if(d==64)padding=1;
        else if(!byte_in((NicByte)((c<<6)|d)))return false;
    }
    return true;
}
static void eat(NicByte c){
    switch(state){
    case TEXT:
        if(c==(NicByte)prefix[match]){
            if(++match==sizeof(prefix)-1){state=HEADER;length=0;match=hexcount=0;}
            return;
        }
        if(match)text_cb((const NicByte*)prefix,match);
        match=(c=='B')?1:0;
        if(!match)text_cb(&c,1);
        return;
    case HEADER:
        if(c==' '&&length>=7){state=DIGEST;hexcount=0;return;}
        if(c<'0'||c>'9'||hexcount>=5||length>1600){fail();return;}
        length=(NicWord)(length*10+c-'0');hexcount++;
        if(length>16006)fail();
        return;
    case DIGEST:
        if(!((c>='0'&&c<='9')||(c>='a'&&c<='f'))){fail();return;}
        if(++hexcount==64){state=HEADER_END;discard_count=0;}
        return;
    case HEADER_END:
        if(c=='\r'&&discard_count++==0)return;
        if(c!='\n'){fail();return;}
        state=BODY;received=count=quad_len=padding=0;
        encoded=(NicWord)(((length+2)/3)*4);
        discard_count=0;status_cb(NIC_RECEIVING);
        return;
    case BODY:
        if(++discard_count>32000){fail();return;}
        if(c=='\r'||c=='\n')return;
        c=b64(c);
        if(c>64||padding||count>=encoded){fail();return;}
        count++;quad[quad_len++]=c;
        if(quad_len==4){
            quad_len=0;
            if(!quartet()){fail();return;}
        }
        if(count==encoded){
            if(quad_len||received!=length){fail();return;}
            state=FOOTER;match=0;
        }
        return;
    case FOOTER:
        if(!match&&(c=='\r'||c=='\n')){
            if(++discard_count>32000)fail();
            return;
        }
        if(c!=(NicByte)footer[match]){fail();return;}
        if(++match==sizeof(footer)-1){
            if(!decode())status_cb(NIC_INVALID);
            reset();
        }
        return;
    case DISCARD:
        /* Bound a malformed payload and regain text at its end or the
           beginning of a new frame. An ANSI escape also resets the parser. */
        if(c==(NicByte)footer[discard_match]){
            if(++discard_match==sizeof(footer)-1){reset();return;}
        }else discard_match=(c=='E')?1:0;
        if(c==(NicByte)prefix[match]){
            if(++match==sizeof(prefix)-1){
                reset();state=HEADER;return;
            }
        }else match=(c=='B')?1:0;
        if(++discard_count>32000)reset();
        return;
    }
}
void nic_feed(const NicByte *data,NicWord len){
    NicWord pos=0;
    while(pos<len){
        if(state==TEXT&&!match&&data[pos]!='B'){
            NicWord start=pos;
            while(pos<len&&data[pos]!='B')pos++;
            text_cb(data+start,(NicWord)(pos-start));
        }else eat(data[pos++]);
    }
}
static NicByte twice(NicByte value){
    return (NicByte)(((value&12)<<4)|((value&12)<<2)|((value&3)<<2)|(value&3));
}
void nic_cga_row(const NicByte *image,NicByte scale,NicWord row,NicByte *out){
    const NicByte *p=image+((row/scale)*(80/scale));
    if(scale==1){memcpy(out,p,80);return;}
    if(scale==2){
        for(NicWord i=0;i<40;i++){NicByte b=p[i];*out++=twice(b>>4);*out++=twice(b&15);}
    }else{
        for(NicWord i=0;i<20;i++){
            NicByte b=p[i];
            *out++=(NicByte)((b>>6)*0x55);*out++=(NicByte)(((b>>4)&3)*0x55);
            *out++=(NicByte)(((b>>2)&3)*0x55);*out++=(NicByte)((b&3)*0x55);
        }
    }
}
