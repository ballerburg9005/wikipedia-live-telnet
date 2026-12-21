"use strict";
// A clean-channel FM demodulator. Uses the recurrence of three consecutive
// sine samples, independent of phase, not the original image or tone values.
// Transmission timing is known from the station's framed PCM stream. This
// receiver does not require the source image, microphone access, or a local
// SSTV transmitter.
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
// A bounded continuous 24 kHz voice-channel receiver. Demodulate a pair
// only after every sample for that pair has actually arrived over the wire.
const SSTV_MODES={Robot24:[160,120,200,88,44],Robot36:[320,240,150,88,44],Robot72:[320,240,300,138,69]};
function decodeRobotLine(samples,y,rate,mode){
  const [w,h,line,luma,chroma]=SSTV_MODES[mode],time=910+y*line;
  const pixel=(ms,duration,x,n)=>Math.max(0,Math.min(255,(robot36Frequency(samples,rate,ms+duration*x/n,ms+duration*(x+1)/n)-1500)*255/800));
  const cr=Array.from({length:w/2},(_,x)=>pixel(time+18+luma,chroma,x,w/2)-128);
  const cb=Array.from({length:w/2},(_,x)=>pixel(time+24+luma+chroma,chroma,x,w/2)-128);
  const rgb=new Uint8ClampedArray(w*4);
  for(let x=0;x<w;x++){
    const l=1.164*(pixel(time+12,luma,x,w)-16),i=x*4;
    rgb[i]=l+1.596*cr[x>>1];rgb[i+1]=l-.392*cb[x>>1]-.813*cr[x>>1];rgb[i+2]=l+2.017*cb[x>>1];rgb[i+3]=255;
  }
  return rgb;
}
class Robot36Receiver {
  constructor(rate=24000,count=885840,mode="Robot36"){
    const m=SSTV_MODES[mode];
    if(!m||rate!==24000||count!==Math.round((910+m[1]*m[2])*rate/1000))throw new Error("Unsupported SSTV signal");
    this.mode=mode;[this.width,this.height,this.line]=m;this.step=mode==="Robot36"?2:1;
    this.rate=rate;this.samples=new Float32Array(count);this.offset=0;this.row=0;
  }
  push(bytes,onPair=()=>{}){
    if(!(bytes instanceof Uint8Array)||!bytes.length||bytes.length%2||
       this.offset+bytes.length/2>this.samples.length)throw new Error("Invalid SSTV PCM frame");
    const start=this.offset, view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
    for(let i=0;i<bytes.length;i+=2)this.samples[this.offset++]=view.getInt16(i,true)/32768;
    while(this.row<this.height&&this.offset>=Math.round((910+(this.row+this.step)*this.line)*this.rate/1000)){
      onPair(this.row,this.step===2?decodeRobot36Pair(this.samples,this.row,this.rate):decodeRobotLine(this.samples,this.row,this.rate,this.mode));
      this.row+=this.step;
    }
    return this.samples.subarray(start,this.offset);
  }
  get complete(){return this.offset===this.samples.length&&this.row===this.height;}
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

function decodeMono(data){
  if(data.length<8||data[0]!==77||data[1]!==49)throw new Error("Missing M1 header");
  const w=(data[2]<<8)|data[3],h=(data[4]<<8)|data[5];
  if(![[80,50],[160,100],[320,200]].some(s=>s[0]===w&&s[1]===h)||data.length!==8+w*h/8)throw new Error("M1 dimensions");
  let crc=65535;
  for(let i=0;i<data.length;i++){if(i===6||i===7)continue;crc^=data[i]<<8;for(let j=0;j<8;j++)crc=((crc<<1)^((crc&32768)?4129:0))&65535;}
  if(crc!==((data[6]<<8)|data[7]))throw new Error("M1 CRC");
  const pixels=new Uint8ClampedArray(w*h*4);
  for(let i=0;i<w*h;i++){const c=(data[8+(i>>3)]&(128>>(i&7)))?0:255;pixels.set([c,c,c,255],i*4);}
  return {width:w,height:h,pixels};
}

// Local transmitter for low-data mode. It encodes the received raster into
// the same continuous FM signal as the station, then the ordinary receiver
// demodulates those samples. No image pixels are painted directly.
function encodeLocalSSTV(rgba,mode,noise=.0015){
  const m=SSTV_MODES[mode];
  if(!m)throw Error("Unsupported SSTV mode");
  const [w,h,line,luma,chroma]=m,vis={Robot24:4,Robot36:8,Robot72:12}[mode],rate=24000;
  if(rgba.length!==w*h*4)throw Error("Invalid raster");
  const pcm=new Uint8Array(Math.round((910+h*line)*rate/1000)*2),view=new DataView(pcm.buffer);
  let phase=0,elapsed=0,at=0;
  function tone(hz,ms){
    elapsed+=ms;const end=Math.min(pcm.length/2,Math.round(elapsed*rate/1000)),step=2*Math.PI*hz/rate;
    while(at<end){
      view.setInt16(at++*2,Math.round((.65*Math.sin(phase)+noise*(2*Math.random()-1))*32767),true);
      phase=(phase+step)%(2*Math.PI);
    }
  }
  const freq=v=>1500+800*Math.max(0,Math.min(255,v))/255;
  tone(1900,300);tone(1200,10);tone(1900,300);tone(1200,30);
  let parity=0;
  for(let bit=0;bit<7;bit++){const v=(vis>>bit)&1;parity^=v;tone(v?1100:1300,30);}
  tone(parity?1100:1300,30);tone(1200,30);
  for(let y=0;y<h;y++){
    tone(1200,9);tone(1500,3);
    for(let x=0;x<w;x++){
      const i=(y*w+x)*4;
      tone(freq(16+.257*rgba[i]+.504*rgba[i+1]+.098*rgba[i+2]),luma/w);
    }
    function component(red){
      tone(red?1500:2300,4.5);tone(red||mode==="Robot36"?1900:1500,1.5);
      for(let x=0;x<w/2;x++){
        const i=((mode==="Robot36"?y&~1:y)*w+x*2)*4;
        const avg=k=>mode==="Robot36"?(rgba[i+k]+rgba[i+4+k]+rgba[i+w*4+k]+rgba[i+w*4+4+k])/4:
          (rgba[i+k]+rgba[i+4+k])/2;
        const r=avg(0),g=avg(1),b=avg(2);
        tone(freq(red?128+.439*r-.368*g-.071*b:128-.148*r-.291*g+.439*b),chroma/(w/2));
      }
    }
    if(mode==="Robot36")component(y%2===0);else{component(true);component(false);}
  }
  if(at!==pcm.length/2)throw Error("Invalid signal length");
  return pcm;
}

if(typeof module!=="undefined") module.exports={Robot36Receiver,decodeRobot36Pair,robot36Frequency,decodePCX,decodeMono,encodeLocalSSTV};
