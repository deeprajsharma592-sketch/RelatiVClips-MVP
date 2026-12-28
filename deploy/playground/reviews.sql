BEGIN;
CREATE TABLE IF NOT EXISTS public.riv_reviews (
 owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
 id uuid NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 review jsonb NOT NULL CHECK (jsonb_typeof(review)='object' AND octet_length(review::text)<=10000),
 PRIMARY KEY (owner_id,id)
);
CREATE INDEX IF NOT EXISTS riv_reviews_recent ON public.riv_reviews(owner_id,created_at DESC);
ALTER TABLE public.riv_reviews ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.riv_reviews FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT (id,review), DELETE ON public.riv_reviews TO authenticated;
DROP POLICY IF EXISTS riv_review_owner ON public.riv_reviews;
CREATE POLICY riv_review_owner ON public.riv_reviews TO authenticated
 USING (owner_id = auth.uid() AND lower(auth.jwt()->>'email') IN ('deeprajsharma592@gmail.com','siddharthc050505@gmail.com'))
 WITH CHECK (owner_id = auth.uid() AND lower(auth.jwt()->>'email') IN ('deeprajsharma592@gmail.com','siddharthc050505@gmail.com'));
NOTIFY pgrst, 'reload schema';
COMMIT;
