#include "wire.h"
#include <stdio.h>
#include <string.h>
static unsigned good,bad,letters;
void nic_text(uint8_t c){if(c=='x')++letters;}
void nic_picture(void){++good;}
void nic_bad_frame(void){++bad;}
int main(void){
    int c;
    unsigned i;
    /* Use wire ASCII rather than platform-native character encoding. */
    static const uint8_t h[]={66,69,71,73,78,32,82,78,69,84,45,77,49,32,53,48,56,32};
    nic_reset();
    for(i=0;i<sizeof(h);i++)nic_feed(h[i]);
    for(i=0;i<64;i++)nic_feed(48);
    nic_feed(10);
    nic_image[0]=0;
    nic_feed(84);nic_feed(84);nic_feed(69);nic_feed(65);
    if(nic_image[0]!=77){puts("FAIL decoder must consume before newline");return 1;}
    nic_reset();
    while((c=getchar())!=EOF)nic_feed(c);
    if(good!=3||bad!=1||!nic_valid||nic_width!=320||nic_height!=200||nic_length!=8008||nic_image[8]!=0xaa||letters!=2){
        printf("FAIL good=%u bad=%u width=%u length=%u letters=%u\n",good,bad,nic_width,nic_length,letters);
        return 1;
    }
    puts("PASS all geometries / corrupted CRC / frame recovery");
    return 0;
}
