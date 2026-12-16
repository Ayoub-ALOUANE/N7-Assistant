import type { AvatarState } from "../hooks/useSpeech";

const LABELS: Record<AvatarState, string> = {
  idle: "Disponible",
  listening: "Je vous écoute",
  thinking: "Je réfléchis",
  speaking: "Je parle",
};

export default function Avatar({ state }: { state: AvatarState }) {
  return (
    <div className="flex flex-col items-center gap-2">
      <svg viewBox="0 0 120 120" className="h-32 w-32" role="img" aria-label={LABELS[state]}>
        <circle cx="60" cy="60" r="56" className="fill-indigo-100" />
        <circle cx="42" cy="52" r="6" className="fill-indigo-900" />
        <circle cx="78" cy="52" r="6" className="fill-indigo-900" />
        {state === "speaking" ? (
          <ellipse cx="60" cy="82" rx="14" ry="9" className="animate-pulse fill-indigo-900" />
        ) : (
          <path d="M42 80 Q60 94 78 80" fill="none" strokeWidth="5" className="stroke-indigo-900" />
        )}
      </svg>
      <p className="text-sm text-slate-600">{LABELS[state]}</p>
    </div>
  );
}
