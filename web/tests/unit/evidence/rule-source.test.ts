import { expect, it } from "vitest";
import { editorRange } from "../../../src/rules/editor/source";

it("maps the compiler's UTF-8 offsets into a CRLF and Unicode source buffer", () => {
  const prefix = 'criterion x = "😀";\r\n';
  const start = new TextEncoder().encode(prefix).byteLength;
  const diagnostic = {
    code: "MSPEC_LEXICAL",
    message: "unexpected input",
    line: 2,
    column: 1,
    start,
    end: start + 1,
  };
  expect(editorRange(prefix + "?", diagnostic)).toEqual({
    from: prefix.length - 1,
    to: prefix.length,
  });
  expect(
    editorRange(prefix + "?", { ...diagnostic, start: 17 }),
  ).toBeUndefined();
});
