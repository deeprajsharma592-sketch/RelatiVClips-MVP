import {
  fetchScheduledPosts,
  fetchSocialAccounts,
  fetchSocialAnalytics,
  type AnalyticsResponse,
  type ConnectedAccount,
  type ScheduledPost,
} from "./socials";

export const SOCIAL_AUTO_REFRESH_MS = 60_000;

// One instance per signed-in dashboard. Keep private data in memory only.
function resource<T>(fetcher: () => Promise<T>) {
  let value: T | undefined;
  let updatedAt: number | undefined;
  let pending: Promise<T> | undefined;
  return {
    read: () => value,
    updatedAt: () => updatedAt,
    refresh() {
      if (pending) return pending;
      const request = fetcher().then(result => {
        if (pending === request) {
          value = result;
          updatedAt = Date.now();
        }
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
      updatedAt = Date.now();
    },
  };
}

export function createCalendarCache() {
  const accounts = resource(fetchSocialAccounts);
  const schedule = resource(fetchScheduledPosts);
  const analyticsValues = new Map<string, { data: AnalyticsResponse; updatedAt: number }>();
  const analyticsPending = new Map<string, Promise<AnalyticsResponse>>();

  const analyticsKey = (days: number, platform: string) => `${days}:${platform}`;

  const analytics = {
    read(days: number, platform: string): AnalyticsResponse | undefined {
      return analyticsValues.get(analyticsKey(days, platform))?.data;
    },
    updatedAt(days: number, platform: string): number | undefined {
      return analyticsValues.get(analyticsKey(days, platform))?.updatedAt;
    },
    refresh(days: number, platform: string, force = false): Promise<AnalyticsResponse> {
      const key = analyticsKey(days, platform);
      if (!force) {
        const existing = analyticsPending.get(key);
        if (existing) return existing;
      }
      const request = fetchSocialAnalytics(days, platform, force)
        .then((result) => {
          analyticsValues.set(key, { data: result, updatedAt: Date.now() });
          return result;
        })
        .finally(() => {
          if (analyticsPending.get(key) === request) analyticsPending.delete(key);
        });
      analyticsPending.set(key, request);
      return request;
    },
    clear() {
      analyticsValues.clear();
      analyticsPending.clear();
    },
  };

  return {
    accounts,
    schedule,
    analytics,
    preload() {
      // Preload accounts, schedule, and default 7-day analytics so every Publish tab opens immediately.
      void accounts.refresh().catch(() => {});
      void schedule.refresh().catch(() => {});
      void analytics.refresh(7, "all").catch(() => {});
    },
    updatePosts(update: (posts: ScheduledPost[]) => ScheduledPost[]) {
      const current = schedule.read();
      const posts = update(current?.posts ?? []);
      schedule.replace({ ...current, success: true, posts });
    },
    updateAccounts(update: (accounts: ConnectedAccount[]) => ConnectedAccount[]) {
      const current = accounts.read();
      if (!current) return;
      const next = update(current.accounts);
      accounts.replace({ ...current, accounts: next, total_connected: next.length });
      analytics.clear();
    },
  };
}

export type CalendarCache = ReturnType<typeof createCalendarCache>;
