import { useEffect, useState } from "react";

// The current time as state, refreshed every `intervalMs` (a minute by default). Reading Date.now() while
// rendering is impure (oxlint's react/purity), and a value frozen at mount goes stale in a tab left open, so
// "has it started yet?" decisions read this instead. For a ticking clock down to the second, see useCountdown.
export function useNow(intervalMs = 60_000): number {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const interval = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(interval);
  }, [intervalMs]);

  return now;
}
