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
