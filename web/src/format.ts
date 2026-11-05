export function formatCost(usd: string): string {
  return `${Number(usd).toFixed(2)} USD`;
}

export function formatDuration(seconds: number): string {
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}
