"use client";
import { useEffect, useState } from "react";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import Studio from "./Studio";

export default function Direct({
  owner,
  tester,
}: {
  owner: string;
  tester: boolean;
}) {
  const [active, setActive] = useState<string | null>(null);
  useEffect(() => {
    const { data } = getSupabaseBrowserClient().auth.onAuthStateChange(
      (_, session) => setActive(session?.user.id ?? ""),
    );
    return () => data.subscription.unsubscribe();
  }, []);
  if (active === null) return <main role="status">Opening RelatiV Edit…</main>;
  if (active !== owner)
    return (
      <main>
        <button onClick={() => location.assign("/edit")}>
          Reopen Edit with your current account
        </button>
      </main>
    );
  return (
    <Studio
      key={owner}
      owner={owner}
      tester={tester}
      exit={() => location.assign(tester ? "/edit" : "/dashboard")}
    />
  );
}
