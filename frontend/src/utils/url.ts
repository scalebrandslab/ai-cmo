/** Accept "example.com" or "www.example.com/page" as well as full URLs: add https:// when no scheme is given. */
export function normalizeUrl(input: string): string {
  const value = input.trim();
  if (!value) return "";
  return /^[a-z][a-z0-9+.-]*:\/\//i.test(value) ? value : `https://${value.replace(/^\/+/, "")}`;
}

/** Props for a website input that accepts addresses without "https://" (type="url" would reject them). */
export const urlInputProps = {
  type: "text",
  inputMode: "url",
  autoComplete: "url",
  autoCapitalize: "none",
  spellCheck: false,
} as const;
