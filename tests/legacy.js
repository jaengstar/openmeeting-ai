// Frozen 34cb128 lean baseline. Keep the original byte caps and ranking for comparison.
(function (root) {
  "use strict";
  const size = s => new TextEncoder().encode(s).length;
  const clean = s => s.normalize("NFC").replace(/\s+/gu, " ").trim();
  const norm = s => clean(s).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  const recent = /방금|직전|지금|마지막|최근|just now|last point/iu;
  const stop = new Set("언제 어디 누가 무엇 어떻게 무슨 어떤 뭐야 뭐지 알려줘 알려 정리해 정리 요약 요약해 회의 내용 얘기 관련 우리 방금 지금 결정 했어 했지 됐어 됐지 했나요 하나요 인가요 the what when how where did was have".split(" "));
  function terms(text) {
    const keys = new Set();
    for (let w of norm(text).split(" ")) {
      if (w.length < 2 || stop.has(w)) continue;
      if (/^[가-힣]{3,}$/u.test(w)) w = w.replace(/(?:에서는|으로|에서|까지|은|는|이|가|을|를|에|도|로|와|과)$/u, "");
      if (stop.has(w)) continue;
      keys.add(w);
      if (/^[가-힣]+$/u.test(w)) {
        for (let i = 0; i < w.length - 1; i++) keys.add(w.slice(i, i + 2));
      }
    }
    return keys;
  }

  class LocalMeeting {
    #lines = [];
    #active = false;
    #seq = 0;
    start(consent) {
      if (consent !== true) throw Error("consent required");
      this.#active = true;
    }
    end() { this.#active = false; this.#lines = []; }
    get active() { return this.#active; }
    get lines() { return this.#lines.slice(); }
    add(text, source = "human") {
      if (!this.active || source !== "human") return;
      for (const part of text.split(/[\r\n]+|(?<=[.!?。])\s+/u)) {
        const body = clean(part);
        const key = norm(body);
        if (!key || body.length > 2000 || key === this.#lines.at(-1)?.key) continue;
        this.#lines.push(Object.freeze({id: ++this.#seq, body, key}));
        if (this.#lines.length > 1200) this.#lines.shift();
      }
    }

    // Cap the complete addition, including the separator, never the question.
    preview(question, {mode = "lean", manual = "", excluded = []} = {}) {
      if (!this.active) throw Error("inactive meeting");
      const q = question.trim();
      const limits = {off: 0, lean: 180, wide: 480};
      if (!q || !Object.hasOwn(limits, mode)) throw Error("invalid request");
      const reference = manual.trim();
      const cap = Math.min(limits[mode], reference ? Math.max(0, size(reference) - size(q)) : Infinity);
      const wanted = terms(q);
      const lines = this.#lines;
      const docFreq = new Map();
      const candidates = lines.map((line, idx) => {
        const hits = [...terms(line.body)].filter(k => wanted.has(k));
        for (const k of hits) docFreq.set(k, (docFreq.get(k) || 0) + 1);
        return {line, hits, idx};
      });
      const ranked = candidates.filter(({line, hits, idx}) =>
        !excluded.includes(line.id) && line.key !== norm(q) &&
        (hits.length || (recent.test(q) && idx >= lines.length - 2))
      ).map(({line, hits, idx}) => ({
        ...line,
        score: hits.reduce((s,k) => s + Math.log(1 + lines.length / docFreq.get(k)),0)
          + (recent.test(q) ? 4 : 0.6) / (lines.length - idx)
      })).sort((a,b) => b.score - a.score || b.id - a.id);
      const picks = [];
      const render = rows => rows.length
        ? rows.map(x => x.body).join("\n") + "\n" + q
        : q;
      let skipped = 0;
      for (const item of ranked) {
        if (picks.length >= (mode === "wide" ? 3 : 1)) break;
        if (picks.some(x => x.key === item.key)) continue;
        if (size(render([...picks, item])) - size(q) > cap) {
          skipped++;
          // Don't silently replace an overlong latest correction with an older statement.
          if (!picks.length) break;
          continue;
        }
        picks.push(item);
      }
      picks.sort((a,b)=>a.id-b.id);
      const prompt = render(picks);
      const full = lines.length ? size(render(lines)) : size(q);
      return {prompt, picks, skipped, cap, input: size(q), total: size(prompt),
        extra: size(prompt) - size(q), full, manual: reference ? size(reference) : null};
    }
  }
  module.exports = {LocalMeeting, size};
})(globalThis);
