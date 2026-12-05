"use client";

import { useEffect, useMemo, useRef, useState } from "react";

const WORD_MS = 90;

export function prefersReducedMotion() {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

// Types the reply in word by word. The untyped words keep their space so the bubble never reflows.
export function Typewriter({ text, animate, onDone }: { text: string; animate: boolean; onDone?: () => void }) {
  const tokens = useMemo(() => text.split(/(\s+)/), [text]);
  const [shown, setShown] = useState(animate ? 0 : tokens.length);
  const done = useRef(onDone);
  done.current = onDone;

  useEffect(() => {
    if (!animate || prefersReducedMotion()) {
      setShown(tokens.length);
      if (animate) done.current?.();
      return;
    }
    let count = 0;
    setShown(0);
    const timer = window.setInterval(() => {
      count += 2;
      setShown(count);
      if (count >= tokens.length) {
        window.clearInterval(timer);
        done.current?.();
      }
    }, WORD_MS);
    return () => window.clearInterval(timer);
  }, [tokens, animate]);

  return (
    <>
      <span aria-hidden="true">
        {tokens.slice(0, shown).join("")}
        <span className="tw-rest">{tokens.slice(shown).join("")}</span>
      </span>
      <span className="sr-only">{text}</span>
    </>
  );
}
