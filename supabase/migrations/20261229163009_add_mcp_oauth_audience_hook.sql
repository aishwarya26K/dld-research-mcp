-- Supabase Auth mints a resource-bound access token only for approved OAuth
-- clients. Keep this schema out of the Data API's exposed schemas.
create schema if not exists dld_auth;

create table if not exists dld_auth.approved_mcp_clients (
  client_id text primary key,
  resource_url text not null check (resource_url ~ '^https://[^/?#]+/mcp$'),
  enabled boolean not null default true,
  approved_at timestamptz not null default now()
);

revoke all on schema dld_auth from public, anon, authenticated;
revoke all on dld_auth.approved_mcp_clients from public, anon, authenticated;
grant usage on schema dld_auth to supabase_auth_admin;
grant select on dld_auth.approved_mcp_clients to supabase_auth_admin;

create or replace function dld_auth.mcp_access_token_hook(event jsonb)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  oauth_client_id text;
  target_resource text;
begin
  oauth_client_id := event->'claims'->>'client_id';
  if oauth_client_id is null then
    return event;
  end if;

  select resource_url into target_resource
  from dld_auth.approved_mcp_clients
  where client_id = oauth_client_id and enabled;

  if target_resource is null then
    return event;
  end if;

  return jsonb_set(event, '{claims,aud}', to_jsonb(target_resource), true);
end;
$$;

revoke all on function dld_auth.mcp_access_token_hook(jsonb) from public, anon, authenticated;
grant execute on function dld_auth.mcp_access_token_hook(jsonb) to supabase_auth_admin;
