const casual = [
  "Wspp", "Les create something", "You gon make it", "The great",
  "Let’s cook", "Locked in?", "Your move", "What’s the vision?",
  "Big W energy", "Back at it", "Yo", "Ready to roll?",
];

export function greetingOptions(hour: number) {
  const timed = hour < 5 ? ["Still up?", "Late night", "Night shift"]
    : hour < 12 ? ["Gd Morn", "Good Morning", "Morning"]
    : hour < 17 ? ["Good Afternoon", "Afternoon", "How’s your day going?"]
    : ["Good Evening", "Evening", "Gd Evening"];
  return { timed, casual };
}

export function pickGreeting(hour: number, previous: string | null) {
  const { timed, casual } = greetingOptions(hour);
  const choices = (Math.random() < .45 ? timed : casual).filter(item => item !== previous);
  return choices[Math.floor(Math.random() * choices.length)];
}
