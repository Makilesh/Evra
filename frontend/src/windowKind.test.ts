import { expect, it } from "vitest";
import { tidyName } from "@/ownerName";
import { initialWindow } from "@/windowKind";

it("is the welcome window only when Python opens it as one", () => {
  expect(initialWindow("#theme=dark&window=welcome")).toBe("welcome");
  expect(initialWindow("#window=welcome")).toBe("welcome");
  expect(initialWindow("#theme=dark")).toBe("main");
  expect(initialWindow("")).toBe("main");
  expect(initialWindow("#window=settings")).toBe("main");
});

it("tidies a name as Python keeps it: spaces collapsed, none at the ends", () => {
  expect(tidyName("  Sam \t Rivera\n")).toBe("Sam Rivera");
  expect(tidyName("   ")).toBe("");
});
