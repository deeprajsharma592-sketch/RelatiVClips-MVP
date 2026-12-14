import { expect, it, vi } from "vitest";
import { initLanguage, languageStore } from "@relativ-editor/i18n";
import { pushLanguageToDesktop } from "./init";

it("pushes preference and resolved locale to the desktop bridge", () => {
  const set = vi.fn().mockResolvedValue({ ok: true });
  window.relativEditor = { platform: "desktop", language: { set } } as never;

  initLanguage({ storage: localStorage, systemLanguages: ["en-US"] });
  languageStore.setPreference("zh-CN");
  pushLanguageToDesktop();

  expect(set).toHaveBeenCalledWith({ preference: "zh-CN", locale: "zh-CN" });
  delete (window as { relativEditor?: unknown }).relativEditor;
});
