// Browser speech APIs as a first version. Owner: student 4.
// Replace with Whisper (speech-to-text) and Piper (text-to-speech) later.
import { useState } from "react";

export type AvatarState = "idle" | "listening" | "thinking" | "speaking";

export function useSpeech(setState: (state: AvatarState) => void) {
  const [muted, setMuted] = useState(false);
  const Recognition =
    (window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition;

  function speak(text: string) {
    if (muted || !("speechSynthesis" in window)) return setState("idle");
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "fr-FR";
    utterance.onstart = () => setState("speaking");
    utterance.onend = () => setState("idle");
    utterance.onerror = () => setState("idle");
    window.speechSynthesis.speak(utterance);
  }

  function listen(onText: (text: string) => void) {
    if (!Recognition) return;
    const recognition = new Recognition();
    recognition.lang = "fr-FR";
    recognition.onstart = () => setState("listening");
    recognition.onresult = (event: any) => onText(event.results[0][0].transcript);
    recognition.onend = () => setState("idle");
    recognition.start();
  }

  function toggleMute() {
    window.speechSynthesis?.cancel();
    setMuted((value) => !value);
    setState("idle");
  }

  return { speak, listen, muted, toggleMute, canListen: Boolean(Recognition) };
}
