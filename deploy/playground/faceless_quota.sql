-- One daily allowance per tester across story, image and voice requests.
begin;
create table if not exists public.riv_faceless_daily (
  owner_id uuid primary key references auth.users(id) on delete cascade,
  day_utc date not null,
  requests integer not null check (requests > 0)
);
alter table public.riv_faceless_daily enable row level security;
revoke all on public.riv_faceless_daily from public, anon, authenticated;

create or replace function public.claim_riv_faceless_request()
returns boolean language plpgsql security definer set search_path = ''
as $$
declare
  account uuid := auth.uid();
  today date := (statement_timestamp() at time zone 'UTC')::date;
begin
  if account is null then return false; end if;
  insert into public.riv_faceless_daily as d (owner_id, day_utc, requests)
  values (account, today, 1)
  on conflict (owner_id) do update
    set requests = case when d.day_utc < today then 1 else d.requests + 1 end,
        day_utc = today
    where d.day_utc < today or (d.day_utc = today and d.requests < 36);
  return found;
end;
$$;
revoke all on function public.claim_riv_faceless_request() from public, anon;
grant execute on function public.claim_riv_faceless_request() to authenticated;
commit;
