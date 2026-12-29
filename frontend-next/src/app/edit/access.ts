import { playgroundAccess } from "@/lib/playground-access";
import { getSupabasePublicConfig } from "@/lib/supabase/config";
import { createSupabaseServerClient } from "@/lib/supabase/server";

export async function getEditOwner(): Promise<string> {
  if (!getSupabasePublicConfig()) return "";
  try {
    const supabase = await createSupabaseServerClient();
    const { data, error } = await supabase.auth.getUser();
    if (!error && data.user?.id && playgroundAccess(data.user)) {
      return data.user.id;
    }
  } catch {
    return "";
  }
  return "";
}
