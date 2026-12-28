import { notFound, redirect } from "next/navigation";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import { playgroundAccess } from "@/lib/playground-access";
import Playground from "./Playground";
export const metadata = {
  title: "Private playground · RelatiV Edit",
  robots: { index: false, follow: false },
};
export const dynamic = "force-dynamic";
export default async function Page() {
  const {
    data: { user },
  } = await (await createSupabaseServerClient()).auth.getUser();
  if (!user) redirect("/login?next=%2Fedit%2Fplayground");
  if (!playgroundAccess(user)) notFound();
  return <Playground owner={user.id} />;
}
