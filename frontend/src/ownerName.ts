// What Evra calls the owner, kept as Python keeps it (config.py clean_owner_name): spaces
// collapsed, at most OWNER_NAME_MAX characters. A name is content: it never goes to a log.
export const OWNER_NAME_MAX = 40;

export function tidyName(raw: string): string {
  return raw.split(/\s+/).filter(Boolean).join(" ");
}
