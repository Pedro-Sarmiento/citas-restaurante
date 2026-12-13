-- El jefe puede decir si una reserva vino o no, y manda sobre lo que deduce la caja. Para una BD que ya existía:
--   docker compose exec -T db psql -U citas citas < sql/migraciones/003_asistencia.sql
alter table reservas add column if not exists asistio boolean;
