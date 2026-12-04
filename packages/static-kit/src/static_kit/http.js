// JSON over fetch. A failed request throws an HttpError that carries the status and the server's one-word reason.
export class HttpError extends Error {
  constructor(message, status, word) {
    super(message);
    this.name = "HttpError";
    this.status = status;
    this.word = word;
  }
}

// `word` is the `error` field of the server's JSON body, when it sent one.
export async function getJson(path, { signal, fetchImpl = globalThis.fetch } = {}) {
  const response = await fetchImpl(path, { headers: { accept: "application/json" }, signal });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new HttpError(body.error ?? `${path}: ${response.status}`, response.status, body.error);
  }
  return response.json();
}
