import { expect, it } from "vitest";
import { greetingOptions, pickGreeting } from "./greetings";

it.each([[0,"Night shift"], [4,"Late night"], [5,"Morning"], [11,"Gd Morn"],
  [12,"Afternoon"], [16,"Good Afternoon"], [17,"Evening"], [23,"Good Evening"]] as const)(
  "uses the local time at %i", (hour, expected) => {
    expect(greetingOptions(hour).timed).toContain(expected);
  });
it("avoids repeating the last greeting, including slang", () => {
  for (const previous of ["Morning", "Wspp"]) {
    for (let n=0;n<100;n++) expect(pickGreeting(9,previous)).not.toBe(previous);
  }
});
