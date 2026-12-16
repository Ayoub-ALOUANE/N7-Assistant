import { useState } from "react";

export interface Message {
  from: "user" | "assistant";
  text: string;
  source?: string;
}

interface Props {
  messages: Message[];
  onAsk: (question: string) => void;
  onListen?: () => void;
}

export default function Chat({ messages, onAsk, onListen }: Props) {
  const [question, setQuestion] = useState("");

  return (
    <div className="flex flex-col gap-3">
      <div className="max-h-80 space-y-2 overflow-y-auto">
        {messages.map((message, index) => (
          <div key={index}
            className={`rounded-lg p-2 text-sm ${message.from === "user" ? "bg-indigo-50" : "bg-slate-100"}`}>
            <p>{message.text}</p>
            {message.source && <p className="text-xs text-slate-500">Source : {message.source}</p>}
          </div>
        ))}
      </div>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (question.trim()) onAsk(question.trim());
          setQuestion("");
        }}
        className="flex gap-2"
      >
        <input value={question} onChange={(event) => setQuestion(event.target.value)}
          placeholder="Posez votre question" className="min-w-0 flex-1 rounded border px-2 py-1" />
        {onListen && <button type="button" onClick={onListen} aria-label="Parler">🎤</button>}
        <button className="rounded bg-indigo-700 px-3 py-1 text-white">Envoyer</button>
      </form>
    </div>
  );
}
