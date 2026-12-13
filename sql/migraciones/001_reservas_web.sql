-- Para una BD creada antes de la web (schema.sql solo corre con el volumen vacío):
--   docker compose exec -T db psql -U citas citas < sql/migraciones/001_reservas_web.sql
alter table reservas alter column chat_id drop not null;
alter table reservas add column if not exists email text;
alter table reservas add constraint de_alguien check (chat_id is not null or email is not null);
