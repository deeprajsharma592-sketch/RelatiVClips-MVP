BEGIN;
CREATE TABLE IF NOT EXISTS public.playground_exports (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_id uuid NOT NULL DEFAULT auth.uid() REFERENCES auth.users(id) ON DELETE CASCADE,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(),
 spec jsonb NOT NULL CHECK (octet_length(spec::text) <= 48000),
 bytes integer NOT NULL CHECK (bytes BETWEEN 1 AND 268435456),
 submitted boolean NOT NULL DEFAULT false,
 phase text NOT NULL DEFAULT 'waiting',
 detail text NOT NULL DEFAULT 'Contacting relativserver',
 uploads jsonb,
 download text,
 transcript jsonb
);
ALTER TABLE public.playground_exports ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.playground_exports FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT (spec,bytes), UPDATE (submitted) ON public.playground_exports TO authenticated;
DROP POLICY IF EXISTS playground_tester ON public.playground_exports;
CREATE POLICY playground_tester ON public.playground_exports TO authenticated
 USING (owner_id = auth.uid() AND lower(auth.jwt()->>'email') IN ('deeprajsharma592@gmail.com','siddharthc050505@gmail.com'));
CREATE UNIQUE INDEX IF NOT EXISTS playground_one_active ON public.playground_exports(owner_id) WHERE phase NOT IN ('done','failed');
NOTIFY pgrst, 'reload schema';
COMMIT;
