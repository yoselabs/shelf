// Two DOM helpers every page re-writes: `$` finds by id, `el` makes an element whose text is data, never markup.
export const $ = (id) => document.getElementById(id);

export const el = (tag, cls, text) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
};
