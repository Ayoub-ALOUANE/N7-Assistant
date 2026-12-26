import { useState } from "react";

export interface Message { from: "user" | "assistant"; text: string; source?: string }
interface Props { messages: Message[]; onAsk: (q: string) => void; onListen: () => void; listening: boolean }

export default function Chat({ messages, onAsk, onListen, listening }: Props) {
  const [question, setQuestion] = useState("");
  return (
    <div className="panel space-y-3">
      <div className="flex max-h-72 flex-col-reverse gap-2 overflow-y-auto">
        {[...messages].reverse().map((m, i) => (
          <div key={messages.length - i} className={`rounded-2xl px-4 py-2 ${m.from === "user" ? "ml-10 bg-teal-700 text-white" : "mr-10 bg-slate-100"}`}>
            <p>{m.text}</p>
            {m.source && <p className="text-sm text-slate-600">Source : {m.source}</p>}
          </div>
        ))}
      </div>
      <button type="button" onClick={onListen} className="btn primary w-full">{listening ? "Terminer et envoyer" : "Parler"}</button>
      <form className="flex gap-2" onSubmit={(e) => {
        e.preventDefault();
        if (question.trim()) onAsk(question.trim());
        setQuestion("");
      }}>
        <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Ou écrivez votre question"
          className="min-w-0 flex-1 rounded-full border border-slate-300 px-4" />
        <button className="btn bg-slate-200!">Envoyer</button>
      </form>
    </div>
  );
}
