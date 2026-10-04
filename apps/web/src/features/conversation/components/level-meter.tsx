"use client";

import { useEffect, useRef } from "react";

import { levelToDisplay, type LevelStore } from "@/features/conversation/audio/level-store";
import { cn } from "@/lib/utils";

export type MeterSource = "mic" | "output" | "none";

const BARS = 40;

/**
 * Draws a rolling bar meter from real measured levels only. When there is no live
 * source (not listening, not speaking) it renders a flat, calm baseline — it never
 * animates invented data.
 */
export function LevelMeter({
  source,
  levels,
  outputLevel,
  className,
  label,
}: {
  source: MeterSource;
  levels: LevelStore;
  outputLevel: () => number;
  className?: string;
  label: string;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const context = canvas.getContext("2d");
    if (!context) return;
    let frame = 0;
    let lastSample = 0;
    const reduceMotion = document.documentElement.getAttribute("data-motion") === "reduce" ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const draw = (time: number) => {
      frame = requestAnimationFrame(draw);
      if (reduceMotion && time - lastSample < 200) return;
      // Output level is sampled from the real playback analyser ~20 times per second.
      if (source === "output" && time - lastSample >= 50) levels.push("output", outputLevel());
      lastSample = time;

      const ratio = window.devicePixelRatio || 1;
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);
      }
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.clearRect(0, 0, width, height);

      const style = getComputedStyle(canvas);
      const color = style.getPropertyValue("--meter-color").trim() || style.color;
      const history = source === "none" ? [] : levels.read(source);
      const gap = 3;
      const barWidth = Math.max(2, (width - gap * (BARS - 1)) / BARS);
      const mid = height / 2;
      context.fillStyle = color;
      for (let i = 0; i < BARS; i++) {
        const sample = history[history.length - BARS + i];
        const value = sample === undefined ? 0 : levelToDisplay(sample);
        const barHeight = Math.max(2, value * height * 0.92);
        const x = i * (barWidth + gap);
        context.globalAlpha = sample === undefined ? 0.25 : 0.35 + value * 0.65;
        const radius = Math.min(barWidth / 2, 3);
        context.beginPath();
        context.roundRect(x, mid - barHeight / 2, barWidth, barHeight, radius);
        context.fill();
      }
      context.globalAlpha = 1;
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [source, levels, outputLevel]);

  return (
    <canvas
      ref={canvasRef}
      role="img"
      aria-label={label}
      className={cn("h-16 w-full", className)}
    />
  );
}
