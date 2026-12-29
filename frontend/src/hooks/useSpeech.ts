import { useRef, useState } from "react";

import { withAuth } from "../api";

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
  const [micLevel, setMicLevel] = useState(0);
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
    setMicLevel(0);
    setState("idle");
  }

  async function speak(text: string) {
    stop();
    if (muted) return;
    const mine = turn.current;
    const ctx = audioContext();
    setState("thinking");

    const spoken = text.slice(0, 1500).replace(/\[\d+\]/g, "");
    const sentences = (spoken.match(/[^.!?]+[.!?]*/g) ?? [spoken])
      .map((s) => s.trim())
      .filter((s) => /[\p{L}\p{N}]/u.test(s));
    if (sentences.length === 0) {
      setState("idle");
      return;
    }

    const fetchTts = async (chunk: string) => {
      const r = await fetch("/api/tts", {
        method: "POST",
        headers: withAuth({ "Content-Type": "application/json" }),
        body: JSON.stringify({ text: chunk }),
      });
      if (!r.ok) throw new Error("La voix est indisponible. Le texte reste affiché.");
      const { audio, alignment } = await r.json();
      if (!audio) return { buffer: null, alignment: null, chunk };
      const bytes = Uint8Array.from(atob(audio), (c) => c.charCodeAt(0));
      const buffer = await ctx.decodeAudioData(bytes.buffer);
      return { buffer, alignment, chunk };
    };

    try {
      let nextPromise: ReturnType<typeof fetchTts> | null = fetchTts(sentences[0]);
      for (let idx = 0; idx < sentences.length; idx++) {
        if (mine !== turn.current || !nextPromise) return;
        const { buffer, alignment, chunk } = await nextPromise;
        nextPromise = idx + 1 < sentences.length ? fetchTts(sentences[idx + 1]) : null;
        if (mine !== turn.current) return;
        if (!buffer) continue;

        await new Promise<void>((resolve) => {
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
            let i = Math.floor((t / buffer.duration) * chunk.length);
            if (alignment) i = alignment.starts.filter((s: number) => s <= t).length - 1;
            cue.current = chunk;
            mouth.current = loud ? shape((alignment ? alignment.chars[i] : chunk[i]) ?? " ") : "rest";
            frame = requestAnimationFrame(tick);
          };
          stopper.current = () => {
            cancelAnimationFrame(frame);
            source.onended = null;
            source.stop();
            stopper.current = () => {};
            resolve();
          };
          source.onended = () => {
            cancelAnimationFrame(frame);
            stopper.current = () => {};
            resolve();
          };
          source.start();
          setState("speaking");
          tick();
        });
      }
      if (mine === turn.current) {
        mouth.current = "rest";
        setState("idle");
      }
    } catch (error) {
      if (mine === turn.current) { setState("idle"); onError(error); }
    }
  }

  // Click to talk, click again to send. Also sends after 2 s of silence.
  async function listen(onText: (t: string) => void) {
    if (recorder.current) return recorder.current.stop();
    stop();
    const ctx = audioContext();
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (error) {
      return onError(new Error(`Micro inaccessible (${(error as Error).name}). Autorisez-le, puis rechargez la page.`));
    }
    const rec = new MediaRecorder(stream);
    const chunks: Blob[] = [];
    const analyser = ctx.createAnalyser();
    const input = ctx.createMediaStreamSource(stream);
    input.connect(analyser);
    const wave = new Uint8Array(analyser.fftSize);
    const began = Date.now();
    let heard = 0, floor = 128;
    const timer = setInterval(() => {
      analyser.getByteTimeDomainData(wave);
      const level = wave.reduce((max, v) => Math.max(max, Math.abs(v - 128)), 0);
      floor = Math.min(floor, level);
      const normalized = Math.min(1, Math.max(0, (level - floor - 1.5) / 26));
      setMicLevel(normalized);
      const now = Date.now();
      if (level > floor + 3) heard = now;
      if ((heard && now - heard > 2000 && now - began > 3000) || now - began > 30000) rec.stop();
    }, 60);
    rec.ondataavailable = (e) => chunks.push(e.data);
    rec.onstop = async () => {
      clearInterval(timer);
      setMicLevel(0);
      input.disconnect();
      stream.getTracks().forEach((t) => t.stop());
      recorder.current = null;
      setState("thinking");
      try {
        const data = new FormData();
        data.append("file", new Blob(chunks, { type: rec.mimeType }), "question");
        const r = await fetch("/api/stt", { method: "POST", headers: withAuth(), body: data });
        const body = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(body.detail ?? `Transcription en échec (erreur ${r.status}).`);
        if (!body.text) throw new Error("Aucune parole détectée. Vérifiez le micro choisi dans le navigateur.");
        setState("idle");
        onText(body.text);
      } catch (error) { setState("idle"); onError(error); }
    };
    recorder.current = rec;
    rec.start();
    setState("listening");
  }

  return { speak, listen, cue, mouth, micLevel, muted, toggleMute: () => { stop(); setMuted(!muted); } };
}
