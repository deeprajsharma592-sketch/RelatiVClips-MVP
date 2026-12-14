import { fetchScheduledPosts, fetchSocialAccounts, type ScheduledPost } from "./socials";

// One instance per signed-in dashboard. Keep private data in memory only.
function resource<T>(fetcher: () => Promise<T>) {
  let value: T | undefined;
  let pending: Promise<T> | undefined;
  return {
    read: () => value,
    refresh() {
      if (pending) return pending;
      const request = fetcher().then(result => {
        if (pending === request) value = result;
        return result;
      }).finally(() => {
        if (pending === request) pending = undefined;
      });
      pending = request;
      return request;
    },
    replace(next: T) {
      // A successful write supersedes reads started before it.
      pending = undefined;
      value = next;
    },
  };
}

export function createCalendarCache() {
  const accounts = resource(fetchSocialAccounts);
  const schedule = resource(fetchScheduledPosts);
  return {
    accounts,
    schedule,
    preload() {
      // The visible calendar reports errors and retries failed preloads.
      void accounts.refresh().catch(() => {});
      void schedule.refresh().catch(() => {});
    },
    updatePosts(update: (posts: ScheduledPost[]) => ScheduledPost[]) {
      const current = schedule.read();
      const posts = update(current?.posts ?? []);
      schedule.replace({ ...current, success: true, posts });
    },
  };
}

export type CalendarCache = ReturnType<typeof createCalendarCache>;
