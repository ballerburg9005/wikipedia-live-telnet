'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {pixelSpans,resampleText}=require('../tools/web_demo/dual-render.js');
const {motionAccumulator}=require('../tools/web_demo/win1.js');

test('shrink and magnify without dropping any native row or column',()=>{
  for(const n of [8,9,14,16])for(let o=1;o<=32;o++){
    const covered=new Set(pixelSpans(n,o).flatMap(([start,count])=>Array.from({length:count},(_,i)=>start+i)));
    assert.equal(covered.size,n);
  }
});
test('scaled text keeps thin upper strokes and reverse-video glyphs at narrow desktop widths',()=>{
  const cols=80,sw=720,sh=350,w=606,h=325,black=0xff000000,green=0xff00ff00;
  for(const reverse of [false,true]){
    const bg=reverse?green:black,fg=reverse?black:green;
    const source=new Uint32Array(sw*sh).fill(bg),out=new Uint32Array(w*h);
    for(let row=0;row<25;row++)for(let col=0;col<cols;col++){
      // A one-pixel foreground stroke at the very top of every cell.
      source[(row*14)*sw+col*9+2]=fg;
      source[(row*14+12)*sw+col*9+4]=fg;
    }
    resampleText(source,sw,sh,out,w,h,cols);
    for(let row=0;row<25;row++)for(let col=0;col<cols;col++){
      const x=Math.floor(col*w/cols),end=Math.floor((col+1)*w/cols);
      assert.ok(out.slice(row*13*w+x,row*13*w+end).includes(fg));
      assert.ok(out.slice((row*13+1)*w+x,(row*13+1)*w+end).every(p=>p===bg));
      assert.ok(out.slice(row*13*w+x,(row*13+1)*w).every(p=>p===bg||p===fg));
      assert.ok(Array.from({length:13},(_,i)=>out.slice((row*13+i)*w+x,(row*13+i)*w+end)).slice(8).some(p=>p.includes(fg)));
    }
  }
});
test('mouse movement is independent of browser event frequency and stays horizontal',()=>{
  const a=motionAccumulator(),b=motionAccumulator();
  a.add(125,0);
  for(let i=0;i<1000;i++)b.add(.125,0);
  assert.deepEqual(a.drain(),b.drain());assert.deepEqual(a.drain(),[0,0]);
  for(let i=0;i<20;i++)b.add(-.25,.25);
  assert.deepEqual(b.drain(),[-5,5]);
  b.add(.5,-.5);assert.deepEqual(b.drain(),[0,0]);
  b.add(.5,-.5);assert.deepEqual(b.drain(),[1,-1]);
  b.add(98765,-98765);b.reset();assert.deepEqual(b.drain(),[0,0]);
});
