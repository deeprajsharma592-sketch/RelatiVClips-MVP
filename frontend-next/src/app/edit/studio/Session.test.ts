import { expect, it } from "vitest";
import { estimateTime, topPost, type Post } from "./Session";
it("estimates only with enough completed edits, using the median of the latest eight", () => {
  const projects = [100000, 1, 2, 3, 4, 5, 6, 7, 8].map((ms, at) => ({
    firstCut: { ms, at },
  }));
  expect(estimateTime([...projects.slice(0, 2), {}])).toBeNull();
  expect(estimateTime(projects)).toBe(4.5);
});
it("does not invent platform history or highlight private uploads", () => {
  const post: Post = { title: "Test", platform: "youtube", views: 21 };
  const unavailable = [
    { ...post, views: null },
    { ...post, visibility: "private" },
    { ...post, views: 0 },
  ];
  expect(topPost(unavailable)).toBeUndefined();
  expect(topPost([...unavailable, { ...post, views: 5 }, post])).toBe(post);
});
