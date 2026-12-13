import type { Metadata } from "next";
import { redirect } from "next/navigation";
import BrandLogo from "@/components/BrandLogo";
import ClipStudioClient from "@/components/clip-studio/ClipStudioClient";
import styles from "@/components/clip-studio/clip-studio.module.css";
import { authPageHref } from "@/lib/auth-destination";
import { getSupabasePublicConfig } from "@/lib/supabase/config";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export const metadata: Metadata = {
  title: "Clip Studio — RelatiV",
  description: "Review rendered cuts, read the source transcript and ship the clips that work.",
  robots: { index: false, follow: false },
};

interface StudioPageProps {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}

function readSelectionValue(value: string | string[] | undefined): string | null {
  const first = Array.isArray(value) ? value[0] : value;
  if (typeof first !== "string") return null;
  const trimmed = first.trim();
  if (!trimmed || trimmed.length > 200 || /[\u0000-\u001f\u007f]/.test(trimmed)) return null;
  return trimmed;
}

function studioHref(taskId: string | null, clipId: string | null): string {
  const params = new URLSearchParams();
  if (taskId) params.set("taskId", taskId);
  if (clipId) params.set("clipId", clipId);
  const query = params.toString();
  return query ? `/studio?${query}` : "/studio";
}

function signInHref(taskId: string | null, clipId: string | null): string {
  return `${authPageHref("/login", studioHref(taskId, clipId))}&auth_error=session`;
}

export default async function StudioPage({ searchParams }: StudioPageProps) {
  const params = await searchParams;
  const taskId = readSelectionValue(params.taskId);
  const clipId = readSelectionValue(params.clipId);
  const retryHref = studioHref(taskId, clipId);
  const loginHref = signInHref(taskId, clipId);

  if (!getSupabasePublicConfig()) {
    redirect(loginHref);
  }

  let verified = false;
  let serviceError = false;

  try {
    const supabase = await createSupabaseServerClient();
    const { data, error } = await supabase.auth.getUser();
    verified = Boolean(data.user);
    if (!verified && error && (!error.status || error.status >= 500)) {
      serviceError = true;
    }
  } catch {
    serviceError = true;
  }

  if (serviceError) {
    return (
      <section className={styles.studio} aria-labelledby="studio-unavailable-title">
        <header className={styles.projectHeader}>
          <div className={styles.brandGroup}>
            <BrandLogo iconWidth={30} />
            <span className={styles.headerDivider} aria-hidden="true" />
            <span className={styles.studioTitle}>Clip Studio</span>
          </div>
        </header>
        <div className={styles.statusPane}>
          <div className={styles.statusCard} role="alert">
            <h1 id="studio-unavailable-title">We couldn&apos;t verify your session</h1>
            <p>
              The account service didn&apos;t answer. Your clips are still safe. Retry the
              check, or sign in again if this keeps happening.
            </p>
            <div className={styles.gateActions}>
              <a href={retryHref} className={styles.primaryButton}>
                Try again
              </a>
              <a href={loginHref} className={styles.secondaryButton}>
                Sign in
              </a>
            </div>
          </div>
        </div>
      </section>
    );
  }

  if (!verified) {
    redirect(loginHref);
  }

  return <ClipStudioClient initialTaskId={taskId} initialClipId={clipId} />;
}
