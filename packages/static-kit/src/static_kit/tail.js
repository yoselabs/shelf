// Sticky scroll for a live log: follow new lines only when the reader already sits at the end.
// Call `before()`, change the box, then `after()`; `dropped` is true when lines were removed from the top.
export function stickToEnd(box, { slack = 8 } = {}) {
  let follow = false;
  let height = 0;
  return {
    atEnd: () => box.scrollHeight - box.scrollTop - box.clientHeight < slack,
    before() {
      follow = box.scrollHeight - box.scrollTop - box.clientHeight < slack;
      height = box.scrollHeight;
    },
    after({ dropped = false } = {}) {
      if (follow) box.scrollTop = box.scrollHeight;
      else if (dropped) box.scrollTop -= height - box.scrollHeight;
    },
  };
}
