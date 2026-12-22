"use strict";
// Copy the actual PCjs framebuffers. Never interpret text, character ROMs,
// guest video memory or picture packets here.
// A span covers every native pixel when shrinking; nearest-neighbour
// replication when growing. The same mapping is used in every text cell.
function pixelSpans(src,dst){
  return Array.from({length:dst},(_,i)=>dst>=src
    ? [Math.min(src-1,Math.floor((i+.5)*src/dst)),1]
    : [Math.floor(i*src/dst),Math.floor((i+1)*src/dst)-Math.floor(i*src/dst)]);
}
function contrast(a,b){
  return Math.abs((a&255)-(b&255))+Math.abs((a>>>8&255)-(b>>>8&255))+Math.abs((a>>>16&255)-(b>>>16&255));
}
// With fewer physical pixels than the native raster, retain thin strokes
// instead of letting point sampling discard an entire row or column.
// Pick a source colour (never a blended half pixel), relative to the cell's
// corner/background colour. This preserves reverse-video text as well.
function resampleText(src,sw,sh,dst,w,h,cols){
  const cw=Math.floor(w/cols),ch=h/25,cellW=sw/cols,cellH=sh/25;
  const crop=cellW===9&&cw<=8?8:cellW;
  const xs=pixelSpans(crop,cw),ys=pixelSpans(cellH,ch);
  for(let row=0;row<25;row++)for(let col=0;col<cols;col++){
    const sx=col*cellW,sy=row*cellH,left=Math.floor(col*w/cols),right=Math.floor((col+1)*w/cols);
    const bg=src[(sy+cellH-1)*sw+sx+cellW-1];
    for(let y=0;y<ch;y++){
      const [yy,ny]=ys[y],out=(row*ch+y)*w+left;
      for(let x=0;x<cw;x++){
        const [xx,nx]=xs[x];let color=src[(sy+yy)*sw+sx+xx];
        if(nx>1||ny>1){
          let best=contrast(color,bg);
          for(let j=0;j<ny;j++)for(let i=0;i<nx;i++){
            const p=src[(sy+yy+j)*sw+sx+xx+i],d=contrast(p,bg);
            if(d>best){best=d;color=p;}
          }
        }
        dst[out+x]=color;
      }
      // Spare columns become cell-edge spacing, including MDA's replicated
      // ninth column on box-drawing characters.
      if(right-left>cw){
        let edge=src[(sy+yy)*sw+sx+cellW-1],best=contrast(edge,bg);
        for(let j=1;j<ny;j++){
          const p=src[(sy+yy+j)*sw+sx+cellW-1],d=contrast(p,bg);
          if(d>best){best=d;edge=p;}
        }
        for(let x=cw;x<right-left;x++)dst[out+x]=edge;
      }
    }
  }
}
if(typeof module!=="undefined")module.exports={pixelSpans,resampleText};
if(typeof document!=="undefined")(()=>{
  const views=[...document.querySelectorAll(".monitor .screen")].map((screen,index)=>{
    const source=screen.querySelector(".pcjs-canvas"),target=screen.querySelector(".crt-view");
    const scratch=document.createElement("canvas");
    return {screen,source,target,scratch,index,ctx:target.getContext("2d",{alpha:false}),temp:scratch.getContext("2d",{alpha:false}),layout:"",output:null};
  });
  function geometry(view,cols){
    const r=view.screen.getBoundingClientRect(),dpr=window.devicePixelRatio||1;
    const pad=Math.max(2,Math.round(Math.min(r.width,r.height)*dpr*.012));
    const w=Math.max(1,Math.floor(r.width*dpr)-2*pad);
    const available=Math.max(1,Math.floor(r.height*dpr)-2*pad);
    const h=cols&&available>=25?Math.floor(available/25)*25:available;
    const x=(Math.round(r.left*dpr+(r.width*dpr-w)/2)-r.left*dpr)/dpr;
    const y=(Math.round(r.top*dpr+(r.height*dpr-h)/2)-r.top*dpr)/dpr;
    const key=[w,h,x,y,dpr].join("/");
    // Canvas bitmap == physical screen pixels; no second CSS scaling pass.
    if(view.layout!==key){view.layout=key;view.target.width=w;view.target.height=h;view.output=null;
      Object.assign(view.target.style,{left:x+"px",top:y+"px",width:w/dpr+"px",height:h/dpr+"px",imageRendering:"pixelated"});}
    view.ctx.imageSmoothingEnabled=false;return {w,h};
  }
  function textFrame(view,cols,w,h){
    const src=view.source,sw=src.width/cols,sh=src.height/25;
    if(!Number.isInteger(sw)||!Number.isInteger(sh)||w<cols||h<25){view.ctx.drawImage(src,0,0,w,h);return;}
    const cw=Math.floor(w/cols),ch=h/25,crop=sw===9&&cw<=8?8:sw;
    if(cw<crop||ch<sh){
      // Downsampling must preserve coverage of every stroke, not rely on
      // the browser compositor's fractional interpolation of the bitmap.
      const input=src.getContext("2d").getImageData(0,0,src.width,src.height);
      if(!view.output)view.output=view.ctx.createImageData(w,h);
      resampleText(new Uint32Array(input.data.buffer),src.width,src.height,new Uint32Array(view.output.data.buffer),w,h,cols);
      view.ctx.putImageData(view.output,0,0);return;
    }
    // Fast path: no shrinking, so nearest-neighbour can retain every pixel.
    if(view.scratch.width!==w||view.scratch.height!==src.height){view.scratch.width=w;view.scratch.height=src.height;}
    view.temp.imageSmoothingEnabled=false;
    for(let i=0;i<cols;i++){
      const left=Math.floor(i*w/cols),right=Math.floor((i+1)*w/cols);
      view.temp.drawImage(src,i*sw,0,crop,src.height,left,0,cw,src.height);
      if(right-left>cw)view.temp.drawImage(src,(i+1)*sw-1,0,1,src.height,left+cw,0,right-left-cw,src.height);
    }
    for(let y=0;y<25;y++)view.ctx.drawImage(view.scratch,0,y*sh,w,sh,0,y*ch,w,ch);
  }
  let previous=0;
  function paint(now){requestAnimationFrame(paint);if(now-previous<50)return;previous=now;
    let mode;try{mode=Component.getComponentByID("nicpc.cga",false)?.nMode}catch(e){}
    for(const view of views){
      if(!view.source.width||!view.source.height)continue;
      const cols=view.index===0?80:[0,1].includes(mode)?40:[2,3,7].includes(mode)?80:0;
      const {w,h}=geometry(view,cols);
      if(cols)textFrame(view,cols,w,h);else view.ctx.drawImage(view.source,0,0,w,h);
      view.screen.dataset.render=cols?"cells":"raster";
    }
  }
  requestAnimationFrame(paint);
})();
