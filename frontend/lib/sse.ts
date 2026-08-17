/**
 * Server-sent event parsing, as a pure function over text chunks.
 *
 * The backend's framing is in `app/api/sse.py`: an `event:` line, one `data:`
 * line, a blank line. This reads it back, and it is a separate module from
 * anything that touches the network so the awkward parts can be tested without
 * one.
 *
 * The awkward parts, all of which are real rather than defensive:
 *
 * - a frame can arrive split across chunks, so the tail has to be buffered. A
 *   parser that assumed one chunk is one frame works on localhost and fails
 *   through a proxy.
 * - keepalive frames are comments (`: keepalive`) and must be skipped, not
 *   surfaced as an event with no name. The backend sends one every 15 seconds
 *   while a tool runs.
 * - `data:` is a per-line field. The backend puts one line in a frame because
 *   JSON escapes newlines, but the joining rule is the spec's, and reading only
 *   the first line would silently drop the rest of anything that ever changes.
 * - the separator is `\n\n`, and `\r\n\r\n` on anything that normalises line
 *   endings on the way through.
 */

export type SseFrame = {
  /** The `event:` name, or "message" when a frame carries none, per the spec. */
  event: string;
  /** The `data:` payload, with multiple data lines joined by newlines. */
  data: string;
};

/**
 * A stateful parser. Feed it chunks in order; it returns whole frames and keeps
 * any partial tail for the next call.
 */
export function createFrameParser(): (chunk: string) => SseFrame[] {
  let buffer = "";

  return (chunk: string): SseFrame[] => {
    buffer += chunk;
    const frames: SseFrame[] = [];

    for (;;) {
      const boundary = nextBoundary(buffer);
      if (boundary === null) break;
      const block = buffer.slice(0, boundary.index);
      buffer = buffer.slice(boundary.index + boundary.length);
      const frame = parseBlock(block);
      if (frame !== null) frames.push(frame);
    }

    return frames;
  };
}

function nextBoundary(text: string): { index: number; length: number } | null {
  const lf = text.indexOf("\n\n");
  const crlf = text.indexOf("\r\n\r\n");
  if (lf === -1 && crlf === -1) return null;
  if (crlf !== -1 && (lf === -1 || crlf < lf)) return { index: crlf, length: 4 };
  return { index: lf, length: 2 };
}

function parseBlock(block: string): SseFrame | null {
  let event = "";
  const data: string[] = [];

  for (const raw of block.split("\n")) {
    const line = raw.endsWith("\r") ? raw.slice(0, -1) : raw;
    if (line === "" || line.startsWith(":")) continue; // blank or comment
    if (line.startsWith("event:")) event = line.slice("event:".length).trim();
    else if (line.startsWith("data:")) data.push(stripOneSpace(line.slice("data:".length)));
  }

  // A block of nothing but comments is a keepalive, and a keepalive is not an
  // event. Returning one would make every client filter it, and the first client
  // that forgot would render an empty answer every fifteen seconds.
  if (event === "" && data.length === 0) return null;
  return { event: event || "message", data: data.join("\n") };
}

function stripOneSpace(value: string): string {
  return value.startsWith(" ") ? value.slice(1) : value;
}

/**
 * Read a response body as frames.
 *
 * `{ stream: true }` on the decoder is not optional: an answer can be Chinese, a
 * multi-byte codepoint can straddle a chunk boundary, and without it the
 * character is replaced silently and only sometimes.
 */
export async function* readFrames(
  body: ReadableStream<Uint8Array>,
): AsyncGenerator<SseFrame> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const parse = createFrameParser();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      for (const frame of parse(decoder.decode(value, { stream: true }))) yield frame;
    }
    // Flush whatever a final chunk left in the decoder, then any last frame.
    for (const frame of parse(decoder.decode())) yield frame;
  } finally {
    reader.releaseLock();
  }
}
