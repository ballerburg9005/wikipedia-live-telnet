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
    for(let x=0;x<160;x++){
      const i=((y&~1)*320+x*2)*4,j=i+320*4;
      const r=(rgba[i]+rgba[i+4]+rgba[j]+rgba[j+4])/4,g=(rgba[i+1]+rgba[i+5]+rgba[j+1]+rgba[j+5])/4,b=(rgba[i+2]+rgba[i+6]+rgba[j+2]+rgba[j+6])/4;
      tone(freq(even?128+.439*r-.368*g-.071*b:128-.148*r-.291*g+.439*b),44/160);
    }
  }
  return samples;
}
// A little receiver hiss, added to the *actual PCM* before both playback and
// demodulation. Deterministic seed makes regression tests reproducible.
function simulateSstvChannel(samples,seed=Date.now()|0,strength=.0015){
  const noisy=new Float32Array(samples.length);
  let state=seed>>>0;
  for(let i=0;i<samples.length;i++){
    state=(Math.imul(state,1664525)+1013904223)>>>0;
    noisy[i]=samples[i]*(.985+.008*Math.sin(i/11000))+strength*(2*state/4294967296-1);
  }
  return noisy;
}
// A clean-channel FM demodulator. Uses the recurrence of three consecutive
// sine samples, independent of phase, not the original image or tone values.
// Transmission timing is known (local digital Robot36 loopback), not recovered
// from room noise; no microphone access or PCM transfer over the network.
function robot36Frequency(samples, rate, startMs, endMs) {
  const start=Math.round(startMs*rate/1000),end=Math.round(endMs*rate/1000);
  let num=0,den=0;
  for(let n=start+1;n<Math.min(end-1,samples.length-1);n++){
    const v=samples[n];num+=v*(samples[n-1]+samples[n+1]);den+=2*v*v;
  }
  if(den<1e-8)return 1900;
  return Math.acos(Math.max(-1,Math.min(1,num/den)))*rate/(2*Math.PI);
}
function decodeRobot36Pair(samples,y,rate=24000){
  if(y<0||y>=240||y%2)throw new Error("Expected even Robot36 scanline");
  const pixel=(ms,duration,x,n)=>{
    const f=robot36Frequency(samples,rate,ms+duration*x/n,ms+duration*(x+1)/n);
    return Math.max(0,Math.min(255,(f-1500)*255/800));
  };
  const time=910+y*150, rgb=new Uint8ClampedArray(320*2*4);
  const cr=Array.from({length:160},(_,x)=>pixel(time+106,44,x,160)-128);
  const cb=Array.from({length:160},(_,x)=>pixel(time+256,44,x,160)-128);
  for(let row=0;row<2;row++)for(let x=0;x<320;x++){
    const l=1.164*(pixel(time+row*150+12,88,x,320)-16),i=(row*320+x)*4;
    rgb[i]=l+1.596*cr[x>>1];rgb[i+1]=l-.392*cb[x>>1]-.813*cr[x>>1];rgb[i+2]=l+2.017*cb[x>>1];rgb[i+3]=255;
  }
  return rgb;
}
function decodePCX(data) {
  if(data.length<897 || data[0]!==10 || data[2]!==1 || data[3]!==8 || data[65]!==1 || data[data.length-769]!==12) throw new Error("Unsupported PCX");
  const u16=i=>data[i]+256*data[i+1];
  const width=u16(8)-u16(4)+1,height=u16(10)-u16(6)+1,stride=u16(66);
  if(width<1||width>320||height<1||height>240||stride<width||stride>322)throw new Error("PCX dimensions");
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
if(typeof module!=="undefined") module.exports={robot36Samples,simulateSstvChannel,decodeRobot36Pair,robot36Frequency,decodePCX};
