"use strict";
// Robot 36 SSTV: VIS 8, 320x240, 150ms per line. Generate phase-continuous
// audio locally from the verified compact raster, never transport PCM over Telnet.
function robot36Samples(rgba, rate=24000) {
  if (rgba.length!==320*240*4) throw new Error("Expected 320x240 RGBA");
  const samples=new Float32Array(Math.ceil(36.91*rate));
  let phase=0, position=0, time=0;
  function tone(hz,ms) {
    time+=ms;
    const end=Math.min(samples.length,Math.round(time*rate/1000));
    const step=2*Math.PI*hz/rate;
    while(position<end){samples[position++]=.65*Math.sin(phase);phase=(phase+step)%(2*Math.PI);}
  }
  tone(1900,300);tone(1200,10);tone(1900,300);tone(1200,30);
  let parity=0;
  for(let bit=0;bit<7;bit++){const v=(8>>bit)&1;parity^=v;tone(v?1100:1300,30);}
  tone(parity?1100:1300,30);tone(1200,30);
  const freq=v=>1500+800*Math.max(0,Math.min(255,v))/255;
  for(let y=0;y<240;y++){
    tone(1200,9);tone(1500,3);
    for(let x=0;x<320;x++){
      const i=(y*320+x)*4;
      tone(freq(16+.257*rgba[i]+.504*rgba[i+1]+.098*rgba[i+2]),88/320);
    }
    const even=y%2===0;
    tone(even?1500:2300,4.5);tone(1900,1.5);
    for(let x=0;x<320;x++){
      const i=((y&~1)*320+x)*4,j=i+320*4;
      const r=(rgba[i]+rgba[j])/2,g=(rgba[i+1]+rgba[j+1])/2,b=(rgba[i+2]+rgba[j+2])/2;
      tone(freq(even?128+.439*r-.368*g-.071*b:128-.148*r-.291*g+.439*b),44/320);
    }
  }
  return samples;
}
function decodePCX(data) {
  if(data.length<897 || data[0]!==10 || data[2]!==1 || data[3]!==8 || data[65]!==1 || data[data.length-769]!==12) throw new Error("Unsupported PCX");
  const u16=i=>data[i]+256*data[i+1];
  const width=u16(8)-u16(4)+1,height=u16(10)-u16(6)+1,stride=u16(66);
  if(width<1||width>160||height<1||height>120||stride<width||stride>162)throw new Error("PCX dimensions");
  const pixels=new Uint8ClampedArray(width*height*4),palette=data.length-768;
  let p=128;
  for(let y=0;y<height;y++){
    let x=0;
    while(x<stride){
      if(p>=palette-1)throw new Error("Truncated PCX");
      let value=data[p++],run=1;
      if((value&192)===192){run=value&63;if(!run||p>=palette-1)throw new Error("Invalid PCX");value=data[p++];}
      if(x+run>stride)throw new Error("Invalid PCX run");
      for(let n=0;n<run;n++,x++)if(x<width){
        const i=(y*width+x)*4,c=palette+value*3;
        pixels.set([data[c],data[c+1],data[c+2],255],i);
      }
    }
  }
  return {width,height,pixels};
}
if(typeof module!=="undefined") module.exports={robot36Samples,decodePCX};
