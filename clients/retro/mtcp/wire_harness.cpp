/* Host harness for exactly the C1 parser and row scaler linked into NICNET. */
#include "nicwire.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static unsigned pictures;
static void text(const NicByte *data,NicWord len){fwrite(data,1,len,stdout);}
static void picture(const NicByte *raw,NicByte scale){
    NicByte vram[16384],row[80];memset(vram,0,sizeof(vram));
    for(NicWord y=0;y<200;y++){
        nic_cga_row(raw,scale,y,row);
        memcpy(vram+(y&1)*8192+(y>>1)*80,row,80);
    }
    char filename[40];sprintf(filename,"picture-%u.bin",++pictures);
    FILE *f=fopen(filename,"wb");if(!f)exit(3);
    fwrite(vram,1,sizeof(vram),f);fclose(f);
    fprintf(stderr,"picture %u\n",scale);
}
static void status(NicByte code){fprintf(stderr,"status %u\n",code);}
int main(int argc,char **argv){
    nic_init(text,picture,status);
    NicByte data[257];unsigned chunk=argc>1?(unsigned)atoi(argv[1]):257;
    if(!chunk||chunk>sizeof(data))return 2;
    size_t n;
    while((n=fread(data,1,chunk,stdin))){
        /* Simulate the ANSI ESC boundary at the mTCP integration hook. */
        size_t start=0;
        for(size_t i=0;i<n;i++)if(data[i]==27){
            nic_feed(data+start,(NicWord)(i-start));nic_interrupt();
            text(data+i,1);start=i+1;
        }
        nic_feed(data+start,(NicWord)(n-start));
    }
    nic_interrupt();return 0;
}
