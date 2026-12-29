export class HttpError extends Error {
  constructor(message, status, word) {
    super(message);
    this.name = "HttpError";
    this.status = status;
    this.word = word;
  }
}

export async function getJson(path, { signal, fetchImpl = globalThis.fetch } = {}) {
  const response = await fetchImpl(path, { headers: { accept: "application/json" }, signal });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new HttpError(body.error ?? `${path}: ${response.status}`, response.status, body.error);
  }
  return response.json();
}
