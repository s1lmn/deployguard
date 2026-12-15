/* Fixture clock: 14:30 UTC. No query strings, server, credentials or user data.
   All nine possibilities are compared with the Python planner in tests. */
"use strict";
function decide(minutes, condition) {
  if (![5, 15, 30].includes(minutes) || !["ok", "damaged", "future"].includes(condition)) {
    throw new RangeError("Unknown exercise");
  }
  const snapshots = [
    { time: condition === "future" ? "14:32" : "14:28", age: condition === "future" ? -2 : 2 },
    { time: "14:18", age: 12 },
    { time: "14:06", age: 24 }
  ];
  const candidates = snapshots.map(({ time, age }, i) => ({
    time, age,
    state: i === 0 && condition === "damaged" ? "invalid"
      : age < 0 ? "future" : age > minutes ? "too_old" : "eligible"
  }));
  const proposed = candidates.find(row => row.state === "eligible") || null;
  return { minutes, condition, candidates, proposed, fallback: !!proposed && proposed !== candidates[0] };
}
if (typeof module !== "undefined") module.exports = { decide };
