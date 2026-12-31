import { expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import Wave, { formatElapsed } from "./Wave";

it("shows only the portrait wave and elapsed time for a resumed job", () => {
  const html = renderToStaticMarkup(
    <Wave inline elapsedSeconds={289} progress={31} />,
  );
  expect(html).toContain('width="540" height="960"');
  expect(html.replace(/<[^>]*>/g, "")).toBe("Working for 4:49");
  expect(formatElapsed(1126)).toBe("18:46");
  expect(formatElapsed(-1)).toBe("0:00");
});
