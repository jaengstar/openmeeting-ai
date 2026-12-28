// No I/O here. Only the owner-facing UI can export a prompt.
"use strict";
const {documentFor, retrieve} = require("./search.js");
const {compact} = require("./compact.js");
const encoders = {
  o200k_base: require("gpt-tokenizer/encoding/o200k_base"),
  cl100k_base: require("gpt-tokenizer/encoding/cl100k_base")
};
const budgets = Object.freeze({direct:0, eco:50, balanced:150, deep:500});
const size = s => new TextEncoder().encode(s).length;
const clean = s => s.normalize("NFC").replace(/\s+/gu, " ").trim();
const norm = s => clean(s).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const ordinary = {disallowedSpecial:new Set()};

function profile(model) {
  if (/^gpt-(?:3\.5|4(?:$|-))/.test(model)) return {encoding:"cl100k_base", known:true};
  return {encoding:"o200k_base", known:/^(?:gpt-(?:4o|4\.1|4\.5|5)|o[134])(?:[.\-]|$)/.test(model)};
}
function count(s, model="gpt-4o") {
  return encoders[profile(model).encoding].countTokens(s,ordinary);
}

class LocalMeeting {
  #docs = [];
  #active = false;
  #seq = 0;
  #copied = new Set();
  #full = new Map();
  start(consent) {
    if (consent !== true) throw Error("consent required");
    this.#active = true;
  }
  end() {
    this.#active = false;
    this.#docs = [];
    this.#copied.clear();
    this.#full.clear();
    for (const encoder of Object.values(encoders)) encoder.clearMergeCache();
  }
  get active() { return this.#active; }
  get lines() { return this.#docs.map(d=>d.line); }
  add(text, source = "human") {
    if (!this.active || source !== "human") return;
    for (const part of text.split(/[\r\n]+|(?<=[.!?。])\s+/u)) {
      const body = clean(part);
      const key = norm(body);
      if (!key || body.length > 2000 || key === this.#docs.at(-1)?.line.key) continue;
      const line = Object.freeze({id:++this.#seq, body, key});
      this.#docs.push(documentFor(line,this.#docs.at(-1)));
      this.#full.clear();
      if (this.#docs.length > 1200) {
        this.#copied.delete(this.#docs.shift().line.id);
        if (this.#docs[0].parent) this.#docs[0] = documentFor(this.#docs[0].line);
      }
    }
  }

  // Only the user can know whether the paste destination retains earlier turns.
  rememberCopy(picks) {
    const ids = new Set(this.#docs.map(d=>d.line.id));
    for (const line of picks) if (ids.has(line.id)) this.#copied.add(line.id);
  }

  preview(question, {mode="eco", model="gpt-4o", manual="", excluded=[], compactEco=false, continuing=false} = {}) {
    if (!this.active) throw Error("inactive meeting");
    const q = question.trim();
    if (!q || !Object.hasOwn(budgets,mode)) throw Error("invalid request");
    const {encoding,known} = profile(model);
    const tokens = s => count(s,model);
    const input = tokens(q);
    const reference = manual.trim() ? tokens(manual.trim()) : null;
    const cap = Math.min(budgets[mode], reference===null ? Infinity : Math.max(0,reference-input));
    const key = norm(q);
    const docs = this.#docs.filter(d=>!excluded.includes(d.line.id) && d.line.key!==key);
    const found = mode==="direct" ? [] : retrieve(docs,key);
    const seen = new Set();
    let reused = 0;
    const relevant = found.filter(line=>{
      if (excluded.includes(line.id) || seen.has(line.key)) return false;
      seen.add(line.key);
      if (continuing && this.#copied.has(line.id)) { reused++; return false; }
      return !(" "+key+" ").includes(" "+line.key+" ");
    });

    const render = lines => [...lines.map(x=>x.body),q].join("\n");
    // Measure the actual message including separators. Keep multi-part evidence atomic.
    const raw = render(relevant);
    const shorter = compactEco && mode==="eco" && relevant.length
      ? render(relevant.map(line=>({body:compact(line.body)}))) : raw;
    const saved = shorter !== raw ? Math.max(0,tokens(raw)-tokens(shorter)) : 0;
    const candidate = saved ? shorter : raw;
    const proposed = candidate===q ? input : tokens(candidate);
    const skipped = proposed-input > cap ? relevant.length : 0;
    const picks = skipped ? [] : relevant;
    const prompt = skipped ? q : candidate;
    const total = skipped ? input : proposed;
    // Clean lines end in a non-space. A newline before the next line is a BPE boundary.
    if (!this.#full.has(encoding))
      this.#full.set(encoding,tokens(this.lines.map(x=>x.body+"\n").join("")));
    return {prompt,picks,saved: skipped ? 0 : saved,skipped,reused,cap,input,total,extra:total-input,
      full:this.#full.get(encoding)+input,manual:reference,encoding,known,model};
  }
}
globalThis.Meet = {LocalMeeting,size,count,budgets};
