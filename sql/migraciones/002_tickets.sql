-- Etapa 6: tickets de la caja, feedback, no-shows y descuento. Para una BD que ya existía:
--   docker compose exec -T db psql -U citas citas < sql/migraciones/002_tickets.sql
alter table reservas add column if not exists descuento int not null default 0 check (descuento between 0 and 100);
alter table reservas add column if not exists feedback_pedido boolean not null default false;
alter table reservas add column if not exists nota int check (nota between 1 and 5);
alter table reservas add column if not exists comentario text;
create index if not exists reservas_lower_email_idx on reservas (lower(email));

create table if not exists tickets (
  id          text primary key,
  mesa_id     int not null references mesas,
  cerrado     timestamptz not null,
  total       numeric(10, 2) not null check (total >= 0),
  reserva_id  int references reservas on delete set null,
  recibido    timestamptz not null default now()
);
create index if not exists tickets_reserva_id_idx on tickets (reserva_id);
