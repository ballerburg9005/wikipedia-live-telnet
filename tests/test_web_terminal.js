const test = require("node:test");
const assert = require("node:assert/strict");
const Screen = require("../tools/web_demo/terminal.js");
test("clear, absolute cursor, split escape and low-byte selection updates", () => {
  const s = new Screen(20, 6);
  s.write("0. -> First\r\n1.    Second\r\n\r\nPage 1/1");
  const original = s.text();
  s.write("\x1b[1;"); s.write("4H  \x1b[2;4H->\x1b[4;9H");
  assert.equal(s.cells[0].join("").slice(0, 11), "0.    First");
  assert.equal(s.cells[1].join("").slice(0, 12), "1. -> Second");
  assert.equal(s.cells[3].join(""), original.split("\n")[3]);
  assert.equal(s.x, 8); assert.equal(s.y, 3);
  s.write("\x1b[2J\x1b[Hnew");
  assert.equal(s.text().split("\n")[0].trim(), "new");
  assert.equal(s.text().split("\n")[1].trim(), "");
});
test("CRLF, pending wrap, scrolling and backspace", () => {
  const s = new Screen(5, 3);
  s.write("12345\r\nabcde\r\nfghi");
  assert.equal(s.text(), "12345\nabcde\nfghi ");
  s.write("j!"); assert.equal(s.text(), "abcde\nfghij\n!    ");
  s.write("\b?"); assert.equal(s.text().split("\n")[2], "?    ");
  s.write("\r\x1b[K"); assert.equal(s.text().split("\n")[2], "     ");
});
test("untrusted escape sequences do not render as markup", () => {
  const s = new Screen(30, 3);
  s.write("<script>\x1b]0;fake-title\x07text");
  assert.equal(s.text().split("\n")[0].trim(), "<script>text");
});

const {robot36Samples,decodePCX}=require("../tools/web_demo/sstv.js");
test("Robot36 has correct duration and VIS leader frequency",()=>{
  const samples=robot36Samples(new Uint8ClampedArray(320*240*4),24000);
  assert.equal(samples.length,885840);
  let crossings=0;
  for(let i=1;i<2400;i++)if(samples[i-1]<0&&samples[i]>=0)crossings++;
  assert.ok(crossings>=189&&crossings<=191);
  assert.ok(samples.every(Number.isFinite));
});
test("PCX RLE palette decoder",()=>{
  const data=new Uint8Array(128+4+769);
  data.set([10,5,1,8]);data[8]=1;data[65]=1;data[66]=2;
  data.set([1,2],128);data[data.length-769]=12;
  data.set([255,0,0],data.length-768+3);data.set([0,255,0],data.length-768+6);
  assert.deepEqual(Array.from(decodePCX(data).pixels),[255,0,0,255,0,255,0,255]);
});

test("live Robot36 demodulates actual PCM, not source pixels",()=>{
  const {decodeRobot36Pair}=require("../tools/web_demo/sstv.js");
  const source=new Uint8ClampedArray(320*240*4);
  for(let i=0;i<320*240;i++) source.set(i%320<160?[200,40,50,255]:[35,200,70,255],4*i);
  const samples=robot36Samples(source);
  for(const y of [0,2,100,238]){
    const decoded=decodeRobot36Pair(samples,y);
    assert.deepEqual(Array.from(decoded.slice(80*4,80*4+4)),[200,40,50,255]);
    assert.deepEqual(Array.from(decoded.slice(240*4,240*4+4)),[35,200,70,255]);
  }
  const muted=decodeRobot36Pair(new Float32Array(samples.length),0);
  assert.notDeepEqual(Array.from(muted.slice(80*4,80*4+4)),[200,40,50,255]);
});

test("mild channel noise affects the actual demodulated pixels",()=>{
  const {simulateSstvChannel,decodeRobot36Pair}=require("../tools/web_demo/sstv.js");
  const source=new Uint8ClampedArray(320*240*4);
  for(let i=0;i<320*240;i++)source.set([200,40,50,255],i*4);
  const clean=robot36Samples(source), noisy=simulateSstvChannel(clean,1234);
  assert.notDeepEqual(noisy.slice(100,200),clean.slice(100,200));
  const decoded=decodeRobot36Pair(noisy,0);let err=0,max=0;
  for(let i=0;i<decoded.length;i++){let d=Math.abs(decoded[i]-source[i]);err+=d;max=Math.max(max,d);}
  assert.ok(err/decoded.length>0&&err/decoded.length<4);
  assert.ok(max<40);
});
