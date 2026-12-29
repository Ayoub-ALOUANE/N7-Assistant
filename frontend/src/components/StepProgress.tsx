export type StudentStep = 1 | 2 | 3 | 4 | 5;

const STEPS: { id: StudentStep; label: string }[] = [
  { id: 1, label: "Démarche" },
  { id: 2, label: "Documents" },
  { id: 3, label: "Vérification" },
  { id: 4, label: "Envoi" },
  { id: 5, label: "Suivi" },
];

export default function StepProgress({
  current,
  onSelect,
  maxReached,
}: {
  current: StudentStep;
  onSelect?: (step: StudentStep) => void;
  maxReached: StudentStep;
}) {
  return (
    <nav aria-label="Progression du dossier" className="panel py-3">
      <ol className="flex flex-wrap items-center justify-between gap-2">
        {STEPS.map((step, index) => {
          const active = step.id === current;
          const done = step.id < current;
          const clickable = onSelect && step.id <= maxReached;
          return (
            <li key={step.id} className="flex flex-1 items-center gap-2 min-w-[100px]">
              <button
                type="button"
                disabled={!clickable}
                onClick={() => clickable && onSelect(step.id)}
                aria-current={active ? "step" : undefined}
                className={`flex w-full items-center gap-2 rounded-full px-3 py-1.5 text-left text-xs font-semibold transition ${
                  active
                    ? "bg-[#e8a33d] text-[#17233f]"
                    : done
                      ? "bg-teal-50 text-teal-900 hover:bg-teal-100"
                      : "bg-slate-100 text-slate-500"
                } ${!clickable ? "cursor-default" : "cursor-pointer"}`}
              >
                <span
                  className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-bold ${
                    active
                      ? "bg-[#17233f] text-white"
                      : done
                        ? "bg-teal-700 text-white"
                        : "bg-slate-300 text-slate-700"
                  }`}
                >
                  {done ? "✓" : step.id}
                </span>
                <span className="truncate">{step.label}</span>
              </button>
              {index < STEPS.length - 1 && (
                <span aria-hidden="true" className="hidden h-px w-3 bg-slate-300 sm:block" />
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
