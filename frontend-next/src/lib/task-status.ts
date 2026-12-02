export class TaskStatusError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message);
  }
}

export function canRetryTaskStatus(error: unknown): boolean {
  return !(error instanceof TaskStatusError) ||
    error.status === 408 || error.status === 429 || error.status >= 500;
}
