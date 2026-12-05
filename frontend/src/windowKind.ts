// Which window this page is. On first run Python opens the welcome window as `#window=welcome`
// (beside `theme=`, in the fragment: .NET escapes a file URL's "?"); the main window needs nothing.
export type WindowKind = "main" | "welcome";

export function initialWindow(hash: string = window.location.hash): WindowKind {
  return new URLSearchParams(hash.replace(/^#/, "")).get("window") === "welcome" ? "welcome" : "main";
}
