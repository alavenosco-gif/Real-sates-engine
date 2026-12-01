-- Apply to the dedicated Supabase project for Real-sates-engine.
-- Keep service_role credentials server-side only. Enable backups and retention policy.
create extension if not exists pgcrypto;
create table if not exists public.estate_leads (
 id uuid primary key default gen_random_uuid(), created_at timestamptz not null default now(),
 name text not null, email text not null, phone text not null, property_code text,
 message text not null, consent boolean not null check(consent), idempotency_key text unique,
 client_fingerprint text not null
);
create table if not exists public.estate_lead_outbox (
 id bigint generated always as identity primary key,
 lead_id uuid not null references public.estate_leads(id) on delete cascade,
 created_at timestamptz not null default now(),
 status text not null default 'pending' check(status in ('pending','processing','sent','failed')),
 attempts integer not null default 0, locked_at timestamptz, sent_at timestamptz,
 last_error_code text, unique(lead_id)
);
create table if not exists public.estate_rate_limits (
 client_fingerprint text not null, bucket_start timestamptz not null, hits integer not null default 0,
 primary key(client_fingerprint,bucket_start)
);
alter table public.estate_leads enable row level security;
alter table public.estate_lead_outbox enable row level security;
alter table public.estate_rate_limits enable row level security;
revoke all on public.estate_leads,public.estate_lead_outbox,public.estate_rate_limits from anon,authenticated;
grant select,insert,update on public.estate_leads,public.estate_lead_outbox,public.estate_rate_limits to service_role;

create or replace function public.submit_estate_lead(
 p_name text,p_email text,p_phone text,p_property_code text,p_message text,
 p_consent boolean,p_idempotency_key text,p_client_fingerprint text
) returns jsonb language plpgsql security definer set search_path=public as $$
declare v_bucket timestamptz:=date_trunc('minute',now()); v_hits integer; v_id uuid;
begin
 if p_consent is distinct from true then raise exception 'consent_required'; end if;
 if p_idempotency_key is not null then
  select id into v_id from estate_leads where idempotency_key=p_idempotency_key;
  if v_id is not null then return jsonb_build_object('lead_id',v_id,'duplicate',true); end if;
 end if;
 insert into estate_rate_limits(client_fingerprint,bucket_start,hits)
 values(p_client_fingerprint,v_bucket,1)
 on conflict(client_fingerprint,bucket_start)
 do update set hits=estate_rate_limits.hits+1 returning hits into v_hits;
 if v_hits>5 then return jsonb_build_object('rate_limited',true); end if;
 insert into estate_leads(name,email,phone,property_code,message,consent,idempotency_key,client_fingerprint)
 values(left(p_name,120),lower(left(p_email,254)),left(p_phone,30),nullif(left(p_property_code,64),''),
        left(p_message,3000),true,p_idempotency_key,p_client_fingerprint) returning id into v_id;
 insert into estate_lead_outbox(lead_id) values(v_id);
 return jsonb_build_object('lead_id',v_id,'duplicate',false);
end; $$;
revoke all on function public.submit_estate_lead(text,text,text,text,text,boolean,text,text) from public,anon,authenticated;
grant execute on function public.submit_estate_lead(text,text,text,text,text,boolean,text,text) to service_role;

create or replace function public.claim_estate_outbox(p_limit integer default 20)
returns setof public.estate_lead_outbox language plpgsql security definer set search_path=public as $$
begin
 return query with picked as (
  select id from estate_lead_outbox
  where status='pending' or (status='processing' and locked_at<now()-interval '5 minutes')
  order by id for update skip locked limit greatest(1,least(p_limit,100))
 ) update estate_lead_outbox o set status='processing',locked_at=now(),attempts=attempts+1
 from picked where o.id=picked.id returning o.*;
end; $$;
revoke all on function public.claim_estate_outbox(integer) from public,anon,authenticated;
grant execute on function public.claim_estate_outbox(integer) to service_role;
