import { expect, it } from "vitest";
import { tidyName } from "@/ownerName";

it("tidies a name as Python keeps it: spaces collapsed, none at the ends", () => {
  expect(tidyName("  Sam \t Rivera\n")).toBe("Sam Rivera");
  expect(tidyName("   ")).toBe("");
});
