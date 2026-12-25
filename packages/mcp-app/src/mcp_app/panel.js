// mcp-app panel runtime. Include in a <script>; needs #wrapper (sized) and optional #root. Snapshot model: the host gives no
// panel->server channel on Claude Desktop, so paint from tool-result _meta and persist small state locally across remounts.
(() => {
  const META = "mcp-app/html",
    pending = new Map();
  let serial = 0,
    ready = false,
    lastSize = "";
  const wrapper = document.getElementById("wrapper"),
    root = document.getElementById("root") || wrapper;
  const post = (m) => parent.postMessage({ jsonrpc: "2.0", ...m }, "*");
  const rpc = (method, params) =>
    new Promise((resolve, reject) => {
      const id = ++serial,
        t = setTimeout(() => {
          pending.delete(id);
          reject(new Error(`${method} timed out`));
        }, 7000);
      pending.set(id, { resolve, reject, t });
      post({ id, method, params });
    });
  const size = () => {
    const p = { width: wrapper.offsetWidth, height: wrapper.offsetHeight },
      k = JSON.stringify(p);
    if (ready && k !== lastSize) {
      lastSize = k;
      post({ method: "ui/notifications/size-changed", params: p });
    }
  };
  addEventListener("message", (e) => {
    if (e.source !== parent || e.data?.jsonrpc !== "2.0") return;
    const m = e.data,
      p = pending.get(m.id);
    if (p) {
      pending.delete(m.id);
      clearTimeout(p.t);
      m.error ? p.reject(new Error(m.error.message)) : p.resolve(m.result);
    } else if (m.method === "ui/notifications/tool-result") {
      const html = m.params?._meta?.[META];
      if (typeof html === "string") {
        root.innerHTML = html;
        requestAnimationFrame(size);
      }
    } else if (m.id !== undefined && (m.method === "ping" || m.method === "ui/resource-teardown")) post({ id: m.id, result: {} });
  });
  new ResizeObserver(() => requestAnimationFrame(size)).observe(wrapper);
  const store = (f) => {
    try {
      return f(localStorage);
    } catch {
      return null;
    }
  };
  window.mcpApp = {
    // content must be an array of blocks; a bare string is rejected by the host
    message: (text) => rpc("ui/message", { role: "user", content: [{ type: "text", text }] }),
    // the host rejects model context over 16000 tokens; keep it small
    updateContext: (text) => rpc("ui/update-model-context", { content: [{ type: "text", text }] }),
    // https opens; loopback is refused by the host: show the url as text instead
    openLink: (url) =>
      rpc("ui/open-link", { url }).then((r) => {
        if (r?.isError) throw new Error("link refused");
      }),
    saveState: (key, value) => store((s) => s.setItem(`mcp-app:${key}`, JSON.stringify(value))),
    loadState: (key) => store((s) => JSON.parse(s.getItem(`mcp-app:${key}`))),
  };
  rpc("ui/initialize", {
    protocolVersion: "2026-01-26",
    appInfo: { name: "mcp-app", version: "0.1.0" },
    appCapabilities: { availableDisplayModes: ["inline", "fullscreen"] },
  })
    .then(() => {
      post({ method: "ui/notifications/initialized", params: {} });
      ready = true;
      size();
    })
    .catch((e) => {
      root.textContent = e.message;
    });
})();
