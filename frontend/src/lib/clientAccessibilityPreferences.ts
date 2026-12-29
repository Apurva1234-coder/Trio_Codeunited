export type AccessibilityPreferences = { contrast: boolean; size: "normal" | "large" | "extra"; reduceMotion: boolean };
export const defaultAccessibilityPreferences: AccessibilityPreferences = { contrast: false, size: "normal", reduceMotion: false };
export const accessibilityStorageKey = "briefready_accessibility_v1";

export function parsePreferences(raw: string | null): AccessibilityPreferences {
  try {
    const value = JSON.parse(raw ?? "{}");
    return {
      contrast: value?.contrast === true,
      size: ["normal", "large", "extra"].includes(value?.size) ? value.size : "normal",
      reduceMotion: value?.reduceMotion === true,
    };
  } catch { return { ...defaultAccessibilityPreferences }; }
}
