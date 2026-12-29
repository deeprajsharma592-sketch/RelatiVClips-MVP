-- RelatiV Edit Playground — Dec 31 Public Launch RLS Migration
--
-- deploy/playground/reviews.sql remains the private-beta schema locked to the
-- two founder emails. Apply reviews_launch.sql at Dec 31 public launch
-- alongside setting EDIT_PUBLIC_LAUNCH=1 so any authenticated user can
-- manage their own rows in public.riv_reviews.
--
-- Keeps ENABLE ROW LEVEL SECURITY and REVOKE/GRANT permissions unchanged.

BEGIN;

ALTER TABLE public.riv_reviews ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.riv_reviews FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT (id,review), DELETE ON public.riv_reviews TO authenticated;

DROP POLICY IF EXISTS riv_review_owner ON public.riv_reviews;
CREATE POLICY riv_review_owner ON public.riv_reviews TO authenticated
  USING (owner_id = auth.uid() AND (auth.jwt()->>'is_anonymous')::boolean IS FALSE)
  WITH CHECK (owner_id = auth.uid() AND (auth.jwt()->>'is_anonymous')::boolean IS FALSE);

NOTIFY pgrst, 'reload schema';

COMMIT;
