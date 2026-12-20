#include "wire.h"
#include <stdio.h>
#include <string.h>
static unsigned good,bad,letters;
void nic_text(uint8_t c){if(c=='x')++letters;}
void nic_picture(void){++good;}
void nic_bad_frame(void){++bad;}
int main(void){
    int c;
    nic_reset();
    while((c=getchar())!=EOF)nic_feed(c);
    if(good!=3||bad!=1||!nic_valid||nic_width!=320||nic_height!=200||nic_length!=8008||nic_image[8]!=0xaa||letters!=2){
        printf("FAIL good=%u bad=%u width=%u length=%u letters=%u\n",good,bad,nic_width,nic_length,letters);
        return 1;
    }
    puts("PASS all geometries / corrupted CRC / frame recovery");
    return 0;
}
