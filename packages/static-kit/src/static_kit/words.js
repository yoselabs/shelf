// Codes in plain words. A code with no words shows as itself, so nothing hides behind a missing entry; the raw code stays as hover text.
// `table` maps a code to words; `families` is a list of [prefix, words] for codes like "hold_<cause>" (the rest is kept after the words).
export function makeSay(table, families = []) {
  return function say(code) {
    if (typeof code !== "string") return code;
    if (Object.hasOwn(table, code)) return table[code];
    const family = families.find(([prefix]) => code.startsWith(prefix) && code.length > prefix.length);
    return family ? `${family[1]}${code.slice(family[0].length)}` : code;
  };
}

export function wordNode(say, el, code, cls) {
  const node = el("span", cls, say(code));
  if (say(code) !== code) node.title = code;
  return node;
}
