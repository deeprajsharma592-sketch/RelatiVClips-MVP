/**
 * Motion system — folder barrel.
 *
 * Import from `src/graphics` rather than from the individual modules, so the
 * catalog stays a single closed surface: a caller can reach the twelve specs,
 * the placement gate and the seeded picker, and nothing else.
 */

export * from "./types";
export * from "./catalog";
export * from "./resolve";
export * from "./backdrops";
