-- Separate from clip jobs, taste, reviews and all AI context.
BEGIN;
CREATE TABLE IF NOT EXISTS public.clip_product_feedback (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(),
  message text NOT NULL CHECK (char_length(btrim(message)) BETWEEN 1 AND 1000)
);
ALTER TABLE public.clip_product_feedback ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.clip_product_feedback FROM PUBLIC, anon, authenticated;
GRANT INSERT (message) ON public.clip_product_feedback TO authenticated;
DROP POLICY IF EXISTS submit_product_feedback ON public.clip_product_feedback;
CREATE POLICY submit_product_feedback ON public.clip_product_feedback FOR INSERT TO authenticated
  WITH CHECK (owner_id = auth.uid() AND coalesce(auth.jwt()->>'is_anonymous','false') <> 'true');
NOTIFY pgrst, 'reload schema';
COMMIT;
