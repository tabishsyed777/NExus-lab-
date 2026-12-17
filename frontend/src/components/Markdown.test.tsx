import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Markdown } from "./Markdown";

describe("Markdown", () => {
  it("renders headings, lists, inline styles and links", () => {
    render(
      <Markdown
        text={[
          "# Report title",
          "",
          "A **bold** statement with `code` and a [link](https://example.org).",
          "",
          "## Section",
          "",
          "- first item",
          "- second item",
          "",
          "> quoted note",
        ].join("\n")}
      />,
    );
    expect(screen.getByRole("heading", { level: 1, name: "Report title" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Section" })).toBeInTheDocument();
    expect(screen.getByText("bold").tagName).toBe("STRONG");
    expect(screen.getByText("code").tagName).toBe("CODE");
    expect(screen.getByRole("link", { name: "link" })).toHaveAttribute(
      "href",
      "https://example.org",
    );
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText("quoted note").closest("blockquote")).not.toBeNull();
  });

  it("renders fenced code and tables", () => {
    render(
      <Markdown
        text={["```", "print('hi')", "```", "", "| a | b |", "|---|---|", "| 1 | 2 |"].join("\n")}
      />,
    );
    expect(screen.getByText("print('hi')")).toBeInTheDocument();
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "a" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "2" })).toBeInTheDocument();
  });

  it("falls back to paragraphs for unknown syntax", () => {
    render(<Markdown text={"just some text"} />);
    expect(screen.getByText("just some text").tagName).toBe("P");
  });});
