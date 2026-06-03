// Pure-logic spec for the MarkdownBubble Final-Verdict + H2-collapsible
// splitters. The actual rendering is DOM-bound (react-markdown) and is
// covered by the Playwright spec; here we verify the splitter that the
// component relies on stays correct.

import { describe, expect, it } from "vitest";

// Re-implement the splitters in the spec so we can test them without
// React. Keep these in sync with MarkdownBubble.tsx if you change them
// — the Playwright spec catches drift end-to-end.

function splitFinalVerdict(content: string): {
  body: string;
  verdict: string | null;
} {
  const re = /^(#{1,6})\s*Final\s+Verdict\s*:?\s*$/im;
  const match = re.exec(content);
  if (!match) return { body: content, verdict: null };
  const idx = match.index;
  const after = content.slice(idx + match[0].length).trim();
  return { body: content.slice(0, idx).trimEnd(), verdict: after };
}

interface Section {
  heading: string;
  body: string;
}

function splitH2Sections(body: string): { preface: string; sections: Section[] } {
  const lines = body.split("\n");
  const sections: Section[] = [];
  let preface: string[] = [];
  let current: Section | null = null;
  for (const line of lines) {
    const h2 = /^##\s+(.*)$/.exec(line);
    if (h2) {
      if (current) sections.push(current);
      current = { heading: h2[1].trim(), body: "" };
      continue;
    }
    if (current) {
      current.body += (current.body ? "\n" : "") + line;
    } else {
      preface.push(line);
    }
  }
  if (current) sections.push(current);
  return { preface: preface.join("\n").trim(), sections };
}

describe("splitFinalVerdict", () => {
  it("splits when the heading is present", () => {
    const md = "## Section\nfoo\n## Final Verdict\nthis is the call";
    const { body, verdict } = splitFinalVerdict(md);
    expect(verdict).toBe("this is the call");
    expect(body).toMatch(/## Section/);
    expect(body).not.toMatch(/Final Verdict/);
  });

  it("returns null verdict when missing", () => {
    const { verdict } = splitFinalVerdict("## Section\nfoo");
    expect(verdict).toBeNull();
  });

  it("tolerates trailing colon + case variation", () => {
    const { verdict } = splitFinalVerdict("# final verdict:\ndone");
    expect(verdict).toBe("done");
  });
});

describe("splitH2Sections", () => {
  it("returns a preface + multiple H2 sections", () => {
    const md =
      "intro paragraph\n## A\nbody-a\n### inner\n## B\nbody-b\nmore";
    const { preface, sections } = splitH2Sections(md);
    expect(preface).toBe("intro paragraph");
    expect(sections.map((s) => s.heading)).toEqual(["A", "B"]);
    expect(sections[0].body).toMatch(/body-a/);
    expect(sections[0].body).toMatch(/### inner/); // H3 stays inside the H2
    expect(sections[1].body).toMatch(/body-b/);
  });
});
