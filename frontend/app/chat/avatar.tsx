export type AvatarState = "idle" | "listening" | "thinking" | "speaking";
export type Gesture = { name: "nod" | "present" | "reassure"; id: number } | null;

export const STATUS_LABEL: Record<AvatarState, string> = {
  idle: "Online",
  listening: "Listening",
  thinking: "Thinking",
  speaking: "Speaking",
};

// Four nested layers so movement never repeats: pose → one-off gesture → loop → idle sway.
export function AvatarStage({ state, gesture, caption, captionTone = "plain" }: {
  state: AvatarState;
  gesture: Gesture;
  caption: string;
  captionTone?: "plain" | "risk";
}) {
  return (
    <aside className="stage" aria-label="Sales Agent">
      <div className="avatar" data-state={state}>
        <div className="halo halo-outer" aria-hidden="true" />
        <div className="halo halo-inner" aria-hidden="true"><span className="online-dot" /></div>
        <div className="floor-ripple" aria-hidden="true" />
        <div className="floor-shadow" aria-hidden="true" />
        <div className="thinking-dots" aria-hidden="true"><span /><span /><span /></div>
        <div className="figure">
          <div className="pose">
            <div key={gesture?.id ?? 0} className={gesture ? `gesture g-${gesture.name}` : "gesture"}>
              <div className="loop">
                <div className="sway"><Robot /></div>
              </div>
            </div>
          </div>
        </div>
      </div>
      <p className="stage-name">Sales Agent</p>
      <StatusPill state={state} />
      <p className={`caption caption-${captionTone}`}>{caption}</p>
    </aside>
  );
}

export function StatusPill({ state }: { state: AvatarState }) {
  return (
    <span className="status-pill" data-state={state}>
      <span className="status-dot" aria-hidden="true" />
      {STATUS_LABEL[state]}
    </span>
  );
}

function Robot() {
  return (
    <svg className="robot" viewBox="0 0 160 180" role="img" aria-label="Sales Agent avatar">
      <line x1="80" y1="14" x2="80" y2="34" stroke="var(--ink)" strokeWidth="2.5" strokeLinecap="round" />
      <circle className="antenna" cx="80" cy="12" r="6" fill="var(--accent)" />
      <rect x="30" y="34" width="100" height="72" rx="26" fill="var(--surface)" stroke="var(--ink)" strokeWidth="2.5" />
      <rect x="44" y="50" width="72" height="40" rx="18" fill="var(--ink)" />
      <g className="eyes">
        <rect className="eye" x="59" y="62" width="11" height="15" rx="5.5" fill="var(--accent-line)" />
        <rect className="eye" x="90" y="62" width="11" height="15" rx="5.5" fill="var(--accent-line)" />
      </g>
      <rect className="mouth" x="72" y="82" width="16" height="3" rx="1.5" fill="var(--accent-line)" />
      <rect x="70" y="106" width="20" height="8" fill="var(--ink)" />
      <rect x="40" y="114" width="80" height="54" rx="22" fill="var(--surface)" stroke="var(--ink)" strokeWidth="2.5" />
      <rect x="22" y="120" width="14" height="36" rx="7" fill="var(--surface-sunken)" stroke="var(--ink)" strokeWidth="2.5" />
      <rect x="124" y="120" width="14" height="36" rx="7" fill="var(--surface-sunken)" stroke="var(--ink)" strokeWidth="2.5" />
      <circle className="chest" cx="80" cy="140" r="8" fill="var(--accent)" />
    </svg>
  );
}
