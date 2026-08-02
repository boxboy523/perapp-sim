export type PlaygroundCommand =
  | { name: "next" | "prev"; count: number }
  | { name: "goto"; step: number }
  | { name: "policy"; policy: string }
  | { name: "play"; speed?: number }
  | { name: "pause" | "reset" | "help" };

export function parsePlaygroundCommand(input: string): PlaygroundCommand {
  const [rawName, rawArgument, ...extra] = input.trim().split(/\s+/u);
  if (rawName === undefined || rawName.length === 0) {
    throw new Error("Enter a command. Try: help");
  }
  if (extra.length > 0) throw new Error("Too many command arguments");
  const name = rawName.toLowerCase();
  if (name === "next" || name === "prev") {
    const count = rawArgument === undefined ? 1 : Number(rawArgument);
    if (!Number.isInteger(count) || count < 1) {
      throw new Error(`${name} count must be a positive integer`);
    }
    return { name, count };
  }
  if (name === "goto") {
    const step = Number(rawArgument);
    if (!Number.isInteger(step) || step < 0) {
      throw new Error("goto requires a non-negative step number");
    }
    return { name, step };
  }
  if (name === "policy") {
    if (rawArgument === undefined)
      throw new Error("policy requires a policy name");
    return { name, policy: rawArgument };
  }
  if (name === "play") {
    if (rawArgument === undefined) return { name };
    const speed = Number(rawArgument);
    if (!Number.isFinite(speed) || speed <= 0) {
      throw new Error("play speed must be positive");
    }
    return { name, speed };
  }
  if (name === "pause" || name === "reset" || name === "help") {
    if (rawArgument !== undefined) throw new Error(`${name} takes no argument`);
    return { name };
  }
  throw new Error(`Unknown command: ${rawName}. Try: help`);
}
