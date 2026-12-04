export function apiErrorMessage(error: unknown, fallback: string): string {
  if (typeof error !== 'object' || !error || !('message' in error)) return fallback;
  const message = error.message;
  if (Array.isArray(message)) return message.join(' ') || fallback;
  return typeof message === 'string' && message !== 'Network Error' ? message : fallback;
}
