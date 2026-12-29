/** Keep user-selected files on device. Normalize to the same formats as the remote providers. */
export async function importIllustration(file: File, signal: AbortSignal) {
  if (!/^image\/(jpeg|png|webp)$/.test(file.type) || !file.size || file.size > 12 * 1024 * 1024)
    throw Error("Choose a JPG, PNG or WebP up to 12 MB.");
  const image = await createImageBitmap(file).catch(() => null);
  if (!image) throw Error("This image could not be opened. Choose another still.");
  try {
    signal.throwIfAborted();
    const scale = Math.min(1, 2160 / Math.max(image.width, image.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.width * scale));
    canvas.height = Math.max(1, Math.round(image.height * scale));
    const ctx = canvas.getContext("2d");
    if (!ctx) throw Error("Could not prepare the image in this browser.");
    ctx.fillStyle = "#141519";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    const data = canvas.toDataURL("image/jpeg", 0.91);
    if (!data.startsWith("data:image/jpeg;base64,")) throw Error("Could not save this image.");
    return data;
  } finally {
    image.close();
  }
}

const RATE = 44100;
export function monoWav(audio: AudioBuffer) {
  if (audio.sampleRate !== RATE || audio.duration < 1 || audio.duration > 300 || !audio.numberOfChannels)
    throw Error("Choose a recording between 1 second and 5 minutes.");
  const data = new ArrayBuffer(44 + audio.length * 2);
  const header = new DataView(data);
  for (const [offset, tag] of [[0, "RIFF"], [8, "WAVEfmt "], [36, "data"]] as const)
    for (let i = 0; i < tag.length; i++) header.setUint8(offset + i, tag.charCodeAt(i));
  header.setUint32(4, data.byteLength - 8, true);
  header.setUint32(16, 16, true);
  header.setUint16(20, 1, true);
  header.setUint16(22, 1, true);
  header.setUint32(24, RATE, true);
  header.setUint32(28, RATE * 2, true);
  header.setUint16(32, 2, true);
  header.setUint16(34, 16, true);
  header.setUint32(40, data.byteLength - 44, true);
  const channels = Array.from({ length: audio.numberOfChannels }, (_, i) => audio.getChannelData(i));
  for (let i = 0; i < audio.length; i++) {
    let sample = 0;
    for (const channel of channels) sample += channel[i];
    const value = Math.max(-1, Math.min(1, sample / channels.length));
    header.setInt16(44 + i * 2, Math.round(value * 32767), true);
  }
  return data;
}

export async function importVoice(file: File, signal: AbortSignal) {
  if (file.size > 64 * 1024 * 1024) throw Error("Choose a WAV file up to 64 MB.");
  const bytes = await file.arrayBuffer();
  signal.throwIfAborted();
  const tag = (offset: number) => String.fromCharCode(...new Uint8Array(bytes.slice(offset, offset+4)));
  if (tag(0) !== "RIFF" || tag(8) !== "WAVE") throw Error("Choose a WAV recording.");
  const audio = await new OfflineAudioContext(1, 1, RATE).decodeAudioData(bytes).catch(() => null);
  signal.throwIfAborted();
  if (!audio) throw Error("Could not read the recording. Try a PCM WAV file.");
  return {
    file: new File([monoWav(audio)], "voiceover.wav", { type: "audio/wav" }),
    duration: audio.duration,
    provider: "Your recording",
    wordStarts: [],
  };
}
