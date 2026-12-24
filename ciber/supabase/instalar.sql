-- Projeto Supabase "central-ciber". Rodar uma vez, antes de publicar a funcao "coletar".
create extension if not exists pg_cron with schema pg_catalog;
create extension if not exists pg_net with schema extensions;

insert into storage.buckets (id, name, public) values ('ciber', 'ciber', true) on conflict (id) do nothing;

-- Senha interna entre o agendador e a funcao: gerada aqui, guardada no Vault e nunca exibida.
select vault.create_secret(replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', ''), 'ciber_token')
where not exists (select 1 from vault.secrets where name = 'ciber_token');

create or replace function public.ciber_autoriza(token text) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from vault.decrypted_secrets s where s.name = 'ciber_token' and s.decrypted_secret = token);
$$;
revoke all on function public.ciber_autoriza(text) from public, anon, authenticated;
grant execute on function public.ciber_autoriza(text) to service_role;

-- Agenda (rodar depois de publicar a funcao, com verify_jwt desligado: ela confere a senha acima).
select cron.schedule('ciber-coletar', '3-59/10 * * * *', $$
  select net.http_post(
    url := 'https://eistnyshvyjoxhcdlegv.supabase.co/functions/v1/coletar',
    headers := jsonb_build_object('Content-Type', 'application/json', 'x-ciber-token',
      (select decrypted_secret from vault.decrypted_secrets where name = 'ciber_token')),
    body := '{}'::jsonb, timeout_milliseconds := 145000)
$$);
select cron.schedule('ciber-limpar-historico', '17 4 * * *',
  $$delete from cron.job_run_details where end_time < now() - interval '7 days'$$);
