import { describe, expect, it } from "vitest";

import { createFrameParser } from "../lib/sse";

describe("createFrameParser", () => {
  it("reads a whole frame", () => {
    const parse = createFrameParser();
    expect(parse('event: answer\ndata: {"text":"hi"}\n\n')).toEqual([
      { event: "answer", data: '{"text":"hi"}' },
    ]);
  });

  it("reads several frames from one chunk in order", () => {
    const parse = createFrameParser();
    const frames = parse(
      'event: progress\ndata: {"kind":"tool_call"}\n\nevent: progress\ndata: {"kind":"tool_result"}\n\n',
    );
    expect(frames.map((f) => f.data)).toEqual([
      '{"kind":"tool_call"}',
      '{"kind":"tool_result"}',
    ]);
  });

  it("buffers a frame split across chunks", () => {
    // The case that works on localhost and fails through a proxy.
    const parse = createFrameParser();
    expect(parse("event: ans")).toEqual([]);
    expect(parse('wer\ndata: {"text":')).toEqual([]);
    expect(parse('"hi"}\n')).toEqual([]);
    expect(parse("\n")).toEqual([{ event: "answer", data: '{"text":"hi"}' }]);
  });

  it("skips a keepalive rather than reporting a nameless event", () => {
    // The backend sends one every 15 seconds while a tool runs. A client that
    // surfaced it would render an empty answer on every quiet interval.
    const parse = createFrameParser();
    expect(parse(": keepalive\n\n")).toEqual([]);
    expect(parse("event: answer\ndata: {}\n\n")).toEqual([{ event: "answer", data: "{}" }]);
  });

  it("survives keepalives interleaved with a split frame", () => {
    const parse = createFrameParser();
    expect(parse("event: progress\nda")).toEqual([]);
    expect(parse('ta: {"kind":"verifying"}\n\n: keepalive\n\n')).toEqual([
      { event: "progress", data: '{"kind":"verifying"}' },
    ]);
  });

  it("accepts CRLF separators", () => {
    const parse = createFrameParser();
    expect(parse("event: answer\r\ndata: {}\r\n\r\n")).toEqual([
      { event: "answer", data: "{}" },
    ]);
  });

  it("joins multiple data lines with newlines, per the spec", () => {
    const parse = createFrameParser();
    expect(parse("event: x\ndata: one\ndata: two\n\n")).toEqual([
      { event: "x", data: "one\ntwo" },
    ]);
  });

  it("strips exactly one leading space from a data line", () => {
    const parse = createFrameParser();
    expect(parse("event: x\ndata:  padded\n\n")).toEqual([{ event: "x", data: " padded" }]);
  });

  it("defaults a nameless frame to message", () => {
    const parse = createFrameParser();
    expect(parse("data: bare\n\n")).toEqual([{ event: "message", data: "bare" }]);
  });

  it("holds an incomplete tail rather than emitting half a frame", () => {
    const parse = createFrameParser();
    expect(parse("event: answer\ndata: {}\n\nevent: prog")).toEqual([
      { event: "answer", data: "{}" },
    ]);
    expect(parse("ress\ndata: {}\n\n")).toEqual([{ event: "progress", data: "{}" }]);
  });
});
