export const customAssets = {
  clock: "Station clock",
  satellite: "Orbital satellite",
  chip: "Processor die",
  turbine: "Wind farm",
  helix: "DNA double helix",
} as const;

const subjects: [keyof typeof customAssets, RegExp][] = [
  ["clock", /\b(clocks?|countdown|deadlines?|stopwatch|timepiece)\b/i],
  ["satellite", /\b(satellites?|orbiter|spacecraft|gps)\b/i],
  [
    "chip",
    /\b(microchips?|semiconductors?|processors?|cpu|gpu|silicon chips?|transistors?)\b/i,
  ],
  ["turbine", /\b(wind (farms?|turbines?|energy|power)|windmills?)\b/i],
  ["helix", /\b(dna|genomes?|genetics?|double helix|genes?)\b/i],
];
export function matchingAsset(text: string) {
  return subjects.find(([, pattern]) => pattern.test(text))?.[0];
}
