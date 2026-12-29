// Short filtered breaths and impacts. Build the samples only when the listener turns sound on.
// Centre frequency, sweep end, length, attack (seconds).
const voices = {
  slash: [3800, 800, .19, .05], miss: [1300, 450, .18, .06], bolt: [2600, 650, .22, .025],
  hit: [460, 90, .14, .003], blast: [240, 55, .32, .008], fall: [330, 75, .42, .06],
  guard: [4900, 1800, .19, .003], beam: [600, 3300, .29, .06], cast: [300, 1500, .34, .11], heal: [900, 2600, .46, .16],
  soot: [1400, 210, .26, .015], rime: [6500, 3200, .22, .005], etch: [3700, 1600, .38, .06],
  blight: [500, 120, .4, .08], dust: [260, 60, .28, .01]
};
let audio, noise;
const last = new Map();
export function toggleSound() {
  if (audio) {
    audio.close();
    audio = noise = null;
    return false;
  }
  audio = new AudioContext();
  addEventListener("pointerdown", () => audio?.resume(), {once: true});   // a sound remembered from last time waits for the first press
  noise = audio.createBuffer(1, audio.sampleRate / 2, audio.sampleRate);
  const data = noise.getChannelData(0);
  for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
  last.clear();
  return true;
}

export function voice({kind, mark}) {
  return voices[mark?.kind] ? mark.kind : kind;
}

export function sound(look) {
  if (!audio || document.hidden) return;
  const now = audio.currentTime, cue = voice(look);
  if (now - last.get(cue) < .045) return; // One sound for a whole area.
  last.set(cue, now);
  const [start, end, length, attack] = voices[cue], t = now + (look.wait || 0) / 1000;
  const source = audio.createBufferSource(), filter = audio.createBiquadFilter(), volume = audio.createGain();
  source.buffer = noise;
  filter.type = "bandpass";
  filter.frequency.setValueAtTime(start, t);
  filter.frequency.exponentialRampToValueAtTime(end, t + length);
  volume.gain.setValueAtTime(0, t);
  volume.gain.linearRampToValueAtTime(.14, t + attack);
  volume.gain.exponentialRampToValueAtTime(.0001, t + length);
  source.connect(filter).connect(volume).connect(audio.destination);
  source.start(t);
  source.stop(t + length);
}
