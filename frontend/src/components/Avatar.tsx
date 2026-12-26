import { useEffect, useRef, type MutableRefObject } from "react";
import type { AvatarState, Mouth } from "../hooks/useSpeech";

const NAMES = "rest a e i o u f l s mbp half blink look_left look_right listening thinking happy surprised concerned wave1 wave2 explain1 explain2 point1 point2".split(" ");
type Box = [number, number, number, number];
const OPEN: Record<Mouth, number> = { rest: 2, mbp: 1, f: 8, s: 10, l: 16, e: 22, i: 14, u: 20, o: 30, a: 36 };

// The sentence being spoken decides how he acts.
const act = (line: string): string[] => {
  if (/bonjour|bienvenue|au revoir/i.test(line)) return ["wave1", "wave2"];
  if (/manqu|incomplet|erreur|correspond pas|expir|impossible|ne trouve/i.test(line)) return ["concerned"];
  if (/complet|prêt|parfait|bravo|merci/i.test(line)) return ["happy"];
  if (/attention|!/i.test(line)) return ["surprised"];
  if (/veuillez|devez|import|fourni|\d/i.test(line)) return ["point1", "point2"];
  return ["explain1", "explain2"];
};

interface Props { state: AvatarState; mouth: MutableRefObject<Mouth>; cue: MutableRefObject<string> }

export default function Avatar({ state, mouth, cue }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const live = useRef(state);
  live.current = state;

  useEffect(() => {
    const g = canvas.current!.getContext("2d")!;
    const art: Record<string, HTMLImageElement> = {};
    for (const name of NAMES) {
      const image = new Image();
      image.onload = () => (art[name] = image);
      image.src = `/avatar/${name}.png`;
    }
    let boxes: { mouth: Box; eyes: Box } = { mouth: [0.38, 0.37, 0.24, 0.13], eyes: [0.31, 0.23, 0.38, 0.13] };
    fetch("/avatar/config.json").then((r) => r.json()).then((c) => (boxes = c)).catch(() => {});
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

    const patch = document.createElement("canvas");
    const p = patch.getContext("2d")!;
    const region = (image: HTMLImageElement, [x, y, w, h]: Box) => {
      patch.width = w * 800; patch.height = h * 800;
      p.drawImage(image, x * image.width, y * image.height, w * image.width, h * image.height, 0, 0, patch.width, patch.height);
      p.globalCompositeOperation = "destination-in";
      p.translate(patch.width / 2, patch.height / 2);
      p.scale(patch.width / 2, patch.height / 2);
      const fade = p.createRadialGradient(0, 0, 0.7, 0, 0, 1);
      fade.addColorStop(0, "#000"); fade.addColorStop(1, "transparent");
      p.fillStyle = fade; p.fillRect(-1, -1, 2, 2);
      g.drawImage(patch, x * 800, y * 800);
    };
    const oval = (x: number, y: number, rx: number, ry: number, color: string) => {
      g.fillStyle = color; g.beginPath(); g.ellipse(x, y, rx, ry, 0, 0, 7); g.fill();
    };

    let frame = 0, last = 0, since = 0, sentence = "", pose = "rest";
    let shown: Mouth = "rest", changed = 0, nextBlink = 2;
    let squash = 0, squashSpeed = 0, nod = 0, nodSpeed = 0;

    const draw = (ms: number) => {
      const t = ms / 1000, dt = Math.min(t - last, 0.03), now = live.current;
      last = t;
      // Each mouth drawing is held at least 70 ms, like hand-drawn animation.
      if (mouth.current !== shown && t - changed > 0.07) {
        if (shown === "rest") nodSpeed += 70;
        shown = mouth.current; changed = t;
      }
      const key = now === "speaking" ? cue.current : now;
      if (key !== sentence) { sentence = key; since = t; }
      const age = t - since;

      let next = "rest";
      if (now === "listening" || now === "thinking") next = now;
      if (now === "speaking") {
        const [one, two] = act(sentence);
        if (!two) next = one;
        else if (age < 0.14) next = one;
        else if (one === "wave1") next = age < 1.6 ? (Math.floor(age * 5) % 2 ? two : one) : "happy";
        else next = age < 2.2 ? two : age < 2.36 ? one : "rest";
      }
      if (next !== pose) { pose = next; squashSpeed += 0.35; }

      squashSpeed += (-190 * squash - 13 * squashSpeed) * dt; squash += squashSpeed * dt;
      nodSpeed += (-160 * nod - 14 * nodSpeed) * dt; nod += nodSpeed * dt;

      let eyes = "";
      const blink = t - nextBlink;
      if (blink > 0.18) nextBlink = t + 1.8 + Math.random() * 3;
      else if (blink > 0) eyes = blink > 0.05 && blink < 0.13 ? "blink" : "half";
      else if (now === "idle" && t % 7 > 3 && t % 7 < 3.7) eyes = "look_left";
      else if (now === "idle" && t % 7 > 5 && t % 7 < 5.5) eyes = "look_right";

      g.clearRect(0, 0, 800, 800);
      g.save();
      if (!calm) {
        const breath = Math.sin(t * 1.7) * 0.005;
        g.translate(400, 800);
        g.rotate(Math.sin(t * 0.8) * 0.008 + (now === "speaking" ? Math.sin(t * 2.4) * 0.008 : 0));
        g.scale(1.03 - squash * 0.6, 1.03 + squash + breath);
        g.translate(-400, -800 + nod);
      }
      if (art.rest) {
        g.drawImage(art[pose] ?? art.rest, 0, 0, 800, 800);
        if (shown !== "rest" && art[shown]) region(art[shown], boxes.mouth);
        if (eyes && art[eyes]) region(art[eyes], boxes.eyes);
      } else {
        oval(400, 800, 260, 200, "#0f766e");
        oval(400, 390, 210, 250, "#2b1d1a");
        oval(400, 420, 165, 205, "#d9a27c");
        for (const x of [335, 465]) oval(x, 380, 19, eyes === "blink" ? 3 : 14, "#17233f");
        oval(400, 505, shown === "o" || shown === "u" ? 24 : 46, OPEN[shown] + 3, "#7c2d32");
      }
      g.restore();
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [mouth, cue]);

  return <canvas ref={canvas} width={800} height={800} role="img" aria-label="Assistant N7" className="block w-full" />;
}
