"use client";

/**
 * Browser dictation for the Edit composer.
 *
 * Uses the Web Speech API that ships with Chrome, Edge and Safari. Audio is
 * transcribed by the browser (Chrome sends it to Google; Safari prefers
 * on-device), so nothing is uploaded to RelatiV and there is no per-minute
 * cost. Firefox has no implementation: callers must show a typed fallback
 * instead of pretending the mic works.
 */

import { useCallback, useEffect, useRef, useState } from "react";

type SpeechStatus = "idle" | "listening" | "unsupported" | "denied" | "error";

interface SpeechResultAlternative {
  transcript: string;
}
interface SpeechResult {
  isFinal: boolean;
  length: number;
  [index: number]: SpeechResultAlternative;
}
interface SpeechResultList {
  length: number;
  [index: number]: SpeechResult;
}
interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: SpeechResultList;
}
interface SpeechRecognitionErrorEventLike {
  error?: string;
}
interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  start: () => void;
  stop: () => void;
  abort: () => void;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
}
type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function speechCtor(): SpeechRecognitionCtor | null {
  if (typeof window === "undefined") return null;
  const scope = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return scope.SpeechRecognition || scope.webkitSpeechRecognition || null;
}

export interface SpeechToText {
  supported: boolean;
  listening: boolean;
  interim: string;
  status: SpeechStatus;
  error: string | null;
  start: () => void;
  stop: () => void;
  toggle: () => void;
}

export function useSpeechToText(
  onFinal: (text: string) => void,
  options: { lang?: string } = {},
): SpeechToText {
  const [supported, setSupported] = useState(false);
  const [listening, setListening] = useState(false);
  const [interim, setInterim] = useState("");
  const [status, setStatus] = useState<SpeechStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const onFinalRef = useRef(onFinal);
  const langRef = useRef(options.lang || "en-IN");

  useEffect(() => {
    onFinalRef.current = onFinal;
    langRef.current = options.lang || "en-IN";
  }, [onFinal, options.lang]);

  useEffect(() => {
    queueMicrotask(() => setSupported(Boolean(speechCtor())));
    return () => {
      const recognition = recognitionRef.current;
      recognitionRef.current = null;
      if (recognition) {
        recognition.onend = null;
        recognition.onresult = null;
        recognition.onerror = null;
        try {
          recognition.abort();
        } catch {
          /* already stopped */
        }
      }
    };
  }, []);

  const stop = useCallback(() => {
    const recognition = recognitionRef.current;
    if (!recognition) return;
    try {
      recognition.stop();
    } catch {
      /* no-op */
    }
  }, []);

  const start = useCallback(() => {
    const Ctor = speechCtor();
    if (!Ctor) {
      setSupported(false);
      setStatus("unsupported");
      setError("This browser can't dictate. Type the direction instead.");
      return;
    }
    if (recognitionRef.current) {
      // Already listening (possibly from a previous press).
      return;
    }
    const recognition = new Ctor();
    recognition.lang = langRef.current;
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;
    recognition.onresult = (event) => {
      let pending = "";
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index];
        const text = result?.[0]?.transcript || "";
        if (result.isFinal) {
          const clean = text.trim();
          if (clean) onFinalRef.current(clean);
        } else {
          pending += text;
        }
      }
      setInterim(pending.trim());
    };
    recognition.onerror = (event) => {
      const code = event?.error || "error";
      if (code === "not-allowed" || code === "service-not-allowed") {
        setStatus("denied");
        setError("Microphone access is blocked. Allow it in your browser settings.");
      } else if (code === "no-speech" || code === "aborted") {
        setStatus("idle");
      } else {
        setStatus("error");
        setError("Dictation stopped. Check the microphone and try again.");
      }
      setInterim("");
      setListening(false);
      recognitionRef.current = null;
    };
    recognition.onend = () => {
      setInterim("");
      setListening(false);
      setStatus((current) => (current === "error" || current === "denied" ? current : "idle"));
      recognitionRef.current = null;
    };
    recognitionRef.current = recognition;
    setError(null);
    setStatus("listening");
    setListening(true);
    try {
      recognition.start();
    } catch {
      recognitionRef.current = null;
      setListening(false);
      setStatus("error");
      setError("The microphone is already in use. Close the other tab and retry.");
    }
  }, []);

  const toggle = useCallback(() => {
    if (recognitionRef.current || listening) stop();
    else start();
  }, [listening, start, stop]);

  return { supported, listening, interim, status, error, start, stop, toggle };
}
