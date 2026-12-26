import { useRef, useState } from "react";

export type AvatarState = "idle" | "listening" | "thinking" | "speaking";
export type Mouth = "rest" | "a" | "e" | "i" | "o" | "u" | "f" | "l" | "s" | "mbp";

const shape = (c: string): Mouth => {
  const k = c.toLowerCase().normalize("NFD")[0] ?? " ";
  if ("aeiou".includes(k)) return k as Mouth;
  if (k === "y") return "i";
  if (k === "w") return "u";
  if ("fv".includes(k)) return "f";
  if ("mbp".includes(k)) return "mbp";
  if ("lntd".includes(k)) return "l";
  return /[a-z0-9]/.test(k) ? "s" : "rest";
};

export function useSpeech(setState: (s: AvatarState) => void, onError: (e: unknown) => void) {
  const [muted, setMuted] = useState(false);
  const mouth = useRef<Mouth>("rest");
  const cue = useRef("");
  const context = useRef<AudioContext | null>(null);
  const stopper = useRef<() => void>(() => {});
  const recorder = useRef<MediaRecorder | null>(null);
  const turn = useRef(0);
  const audioContext = () => {
    context.current ??= new AudioContext();
    void context.current.resume();
    return context.current;
  };

  function stop() {
    turn.current++;
    stopper.current();
    mouth.current = "rest";
    setState("idle");
  }

  async function speak(text: string) {
    stop();
    if (muted) return;
    const mine = turn.current;
    const ctx = audioContext();
    setState("thinking");
    try {
      const r = await fetch("/api/tts", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: text.slice(0, 1500) }) });
      if (!r.ok) throw new Error("La voix est indisponible. Le texte reste affiché.");
      const { audio, alignment } = await r.json();
      const bytes = Uint8Array.from(atob(audio), (c) => c.charCodeAt(0));
      const buffer = await ctx.decodeAudioData(bytes.buffer);
      if (mine !== turn.current) return;
      const source = ctx.createBufferSource();
      const analyser = ctx.createAnalyser();
      const wave = new Uint8Array(analyser.fftSize);
      source.buffer = buffer;
      source.connect(analyser);
      analyser.connect(ctx.destination);
      const began = ctx.currentTime;
      let frame = 0;
      const tick = () => {
        const t = ctx.currentTime - began;
        analyser.getByteTimeDomainData(wave);
        const loud = wave.some((v) => Math.abs(v - 128) > 3);
        let i = Math.floor((t / buffer.duration) * text.length);
        if (alignment) i = alignment.starts.filter((s: number) => s <= t).length - 1;
        let end = 0;
        cue.current = (text.match(/[^.!?]+[.!?]*/g) ?? [text]).find((s) => (end += s.length) > i) ?? "";
        mouth.current = loud ? shape((alignment ? alignment.chars[i] : text[i]) ?? " ") : "rest";
        frame = requestAnimationFrame(tick);
      };
      stopper.current = () => { cancelAnimationFrame(frame); source.onended = null; source.stop(); stopper.current = () => {}; };
      source.onended = stop;
      source.start();
      setState("speaking");
      tick();
    } catch (error) {
      if (mine === turn.current) { setState("idle"); onError(error); }
    }
  }

  // Click once to talk; stops after 1.5 s of silence or on a second click.
  async function listen(onText: (t: string) => void) {
    if (recorder.current) return recorder.current.stop();
    stop();
    const ctx = audioContext();
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      const rec = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      const analyser = ctx.createAnalyser();
      ctx.createMediaStreamSource(stream).connect(analyser);
      const wave = new Uint8Array(analyser.fftSize);
      const began = Date.now();
      let heard = 0;
      const timer = setInterval(() => {
        analyser.getByteTimeDomainData(wave);
        const now = Date.now();
        if (wave.some((v) => Math.abs(v - 128) > 8)) heard = now;
        if ((heard && now - heard > 1500) || (!heard && now - began > 7000) || now - began > 30000) rec.stop();
      }, 100);
      rec.ondataavailable = (e) => chunks.push(e.data);
      rec.onstop = async () => {
        clearInterval(timer);
        stream.getTracks().forEach((t) => t.stop());
        recorder.current = null;
        setState("thinking");
        try {
          const data = new FormData();
          data.append("file", new Blob(chunks, { type: rec.mimeType }), "question");
          const r = await fetch("/api/stt", { method: "POST", body: data });
          const body = await r.json();
          if (!r.ok || !body.text) throw new Error(body.detail ?? "Je n’ai rien entendu. Réessayez près du micro.");
          onText(body.text);
        } catch (error) { setState("idle"); onError(error); }
      };
      recorder.current = rec;
      rec.start();
      setState("listening");
    } catch {
      onError(new Error("Micro inaccessible. Autorisez-le dans le navigateur."));
    }
  }

  return { speak, listen, cue, mouth, muted, toggleMute: () => { stop(); setMuted(!muted); } };
}
