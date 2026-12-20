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
