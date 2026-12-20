/* Small 80-column ANSI screen emulator for the research gateway.
 * Controls used by the gateway: CR/LF/BS, CSI H A B C D J K. Unknown
 * escape sequences are swallowed, never passed to HTML. No third-party code.
 */
(function (root) {
  "use strict";
  class Screen {
    constructor(cols = 80, rows = 24) {
      this.cols = cols; this.rows = rows; this.state = "normal"; this.seq = "";
      this.reset();
    }
    reset() {
      this.cells = Array.from({length: this.rows}, () => Array(this.cols).fill(" "));
      this.x = 0; this.y = 0; this.wrap = false;
      this.state = "normal"; this.seq = "";
    }
    lineFeed() {
      this.wrap = false;
      if (this.y === this.rows - 1) {
        this.cells.shift(); this.cells.push(Array(this.cols).fill(" "));
      } else this.y++;
    }
    csi(s, op) {
      const n = s.replace(/^\?/, "").split(";").map(x => Number(x) || 0);
      const count = Math.max(1, n[0] || 1);
      const oldWrap = this.wrap;
      switch (op) {
        case "H": case "f":
          this.y = Math.max(0, Math.min(this.rows - 1, (n[0] || 1) - 1));
          this.x = Math.max(0, Math.min(this.cols - 1, (n[1] || 1) - 1)); break;
        case "A": this.y = Math.max(0, this.y - count); break;
        case "B": this.y = Math.min(this.rows - 1, this.y + count); break;
        case "C": this.x = Math.min(this.cols - 1, this.x + count); break;
        case "D": this.x = Math.max(0, this.x - count); break;
        case "G": this.x = Math.max(0, Math.min(this.cols - 1, count - 1)); break;
        case "J":
          if (n[0] === 2 || n[0] === 3) this.cells.forEach(row => row.fill(" "));
          else if (n[0] === 1) {
            for (let y = 0; y < this.y; y++) this.cells[y].fill(" ");
            this.cells[this.y].fill(" ", 0, this.x + 1);
          } else {
            this.cells[this.y].fill(" ", this.x);
            for (let y = this.y + 1; y < this.rows; y++) this.cells[y].fill(" ");
          } break;
        case "K":
          if (n[0] === 2) this.cells[this.y].fill(" ");
          else if (n[0] === 1) this.cells[this.y].fill(" ", 0, this.x + 1);
          else this.cells[this.y].fill(" ", this.x);
          break;
        default: this.wrap = oldWrap; return;
      }
      this.wrap = false;
    }
    write(data) {
      for (const ch of data) {
        if (this.state === "osc") {
          if (ch === "\x07") this.state = "normal";
          else if (ch === "\x1b") this.state = "oscEsc";
          continue;
        }
        if (this.state === "oscEsc") {
          this.state = ch === "\\" ? "normal" : "osc"; continue;
        }
        if (this.state === "esc") {
          this.state = ch === "[" ? "csi" : ch === "]" ? "osc" : "normal";
          this.seq = ""; continue;
        }
        if (this.state === "csi") {
          if (ch >= "@" && ch <= "~") {
            this.csi(this.seq, ch); this.state = "normal";
          } else if (this.seq.length < 40) this.seq += ch;
          else this.state = "normal";
          continue;
        }
        if (ch === "\x1b") { this.state = "esc"; continue; }
        if (ch === "\r") { this.x = 0; this.wrap = false; continue; }
        if (ch === "\n") { this.lineFeed(); continue; }
        if (ch === "\b") { this.x = Math.max(0, this.x - 1); this.wrap = false; continue; }
        if (ch === "\t") { this.x = Math.min(this.cols - 1, (Math.floor(this.x / 8) + 1) * 8); this.wrap = false; continue; }
        if (ch < " " || ch === "\x7f") continue;
        if (this.wrap) { this.x = 0; this.lineFeed(); }
        this.cells[this.y][this.x] = ch;
        if (this.x === this.cols - 1) this.wrap = true;
        else this.x++;
      }
    }
    text() { return this.cells.map(row => row.join("")).join("\n"); }
  }
  if (typeof module !== "undefined") module.exports = Screen;
  else root.RnetScreen = Screen;
})(typeof globalThis !== "undefined" ? globalThis : this);
