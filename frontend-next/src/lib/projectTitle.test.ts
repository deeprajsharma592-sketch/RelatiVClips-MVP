import { expect, it } from "vitest";
import { formatProjectTitle } from "./projectStorage";

it.each([
  ['Youtube Video : "isRH9mqc6-I"', "YouTube video"],
  ["YouTube video · isRH9mqc6-I", "YouTube video"],
  ['Youtube Video : "Reaction highlights"', "Reaction highlights"],
  ["My folder", "My folder"],
])("formats %s for display", (title, expected) => {
  expect(formatProjectTitle(title)).toBe(expected);
});
