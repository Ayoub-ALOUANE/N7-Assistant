import { useState } from "react";

export interface Message { from: "user" | "assistant"; text: string; source?: string }
interface Props {
  messages: Message[];
  onAsk: (q: string) => void;
  onListen: () => void;
  listening: boolean;
  micLevel?: number;
}

const BARS = [0.45, 0.75, 1.0, 0.85, 1.0, 0.7, 0.45];

export default function Chat({ messages, onAsk, onListen, listening, micLevel = 0 }: Props) {
  const [question, setQuestion] = useState("");
  return (
    <div className="space-y-3 border-t border-slate-200 pt-3">
      <div className="flex max-h-60 flex-col-reverse gap-2 overflow-y-auto pr-1">
        {messages.length === 0 && (
          <p className="rounded-xl bg-slate-50 p-3 text-center text-xs text-slate-500">
            Posez une question à l’écrit ou avec le micro.
          </p>
        )}
        {[...messages].reverse().map((m, i) => (
          <div
            key={messages.length - i}
            className={`rounded-2xl px-3.5 py-2 text-sm ${
              m.from === "user" ? "ml-6 bg-teal-700 text-white" : "mr-6 bg-slate-100 text-slate-900"
            }`}
          >
            <p className="whitespace-pre-wrap">{m.text}</p>
            {m.source && <p className="mt-1 text-xs text-slate-500">Source : {m.source}</p>}
          </div>
        ))}
      </div>
      {listening && (
        <div
          aria-label="Niveau sonore du microphone"
          className="flex items-center justify-center gap-1.5 rounded-2xl border border-amber-200 bg-amber-50 px-3 py-2"
        >
          <span className="mr-1 text-xs font-semibold text-amber-900">
            {micLevel > 0.12 ? "Voix détectée" : "En écoute…"}
          </span>
          <div className="flex h-6 items-center gap-1" aria-hidden="true">
            {BARS.map((weight, i) => {
              const height = Math.round(4 + micLevel * weight * 20);
              return (
                <span
                  key={i}
                  className={`w-1.5 rounded-full transition-all duration-75 ${
                    micLevel > 0.12 ? "bg-teal-700" : "bg-amber-400"
                  }`}
                  style={{ height: `${height}px` }}
                />
              );
            })}
          </div>
        </div>
      )}
      <button type="button" onClick={onListen} className={`btn w-full text-sm ${listening ? "accent" : "primary"}`}>
        {listening ? "Terminer et envoyer" : "Parler au micro"}
      </button>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (question.trim()) onAsk(question.trim());
          setQuestion("");
        }}
      >
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ou écrivez votre question"
          className="min-w-0 flex-1 rounded-full border border-slate-300 bg-white px-3.5 py-1.5 text-sm"
        />
        <button type="submit" className="btn px-4 py-1.5 text-sm">Envoyer</button>
      </form>
    </div>
  );
}
