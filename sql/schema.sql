-- Se ejecuta solo la primera vez que arranca el contenedor (volumen vacío).
create extension if not exists btree_gist;  -- para combinar "=" y "&&" en la misma restricción

create table mesas (
  id      int primary key,
  plazas  int not null check (plazas > 0),
  zona    text not null check (zona in ('interior', 'terraza'))
);

-- Mesas que se pueden juntar. Las define el jefe: no vale juntar dos mesas de puntas opuestas del salón.
-- plazas va aparte porque al juntar dos mesas no siempre se suman (se pierde sitio en la unión).
-- ponytail: que todas las mesas de una combinación sean de la misma zona lo garantizan los datos, no la BD.
create table combinaciones (
  id      serial primary key,
  plazas  int not null check (plazas > 0)
);
create table combinacion_mesas (
  combinacion_id  int not null references combinaciones on delete cascade,
  mesa_id         int not null references mesas,
  primary key (combinacion_id, mesa_id)
);

create table reservas (
  id          serial primary key,
  chat_id     bigint,             -- quien reservó por Telegram
  email       text,               -- quien reservó por la web
  nombre      text not null,
  comensales  int not null check (comensales > 0),
  periodo     tstzrange not null,
  notas       text not null default '',
  event_id    text,
  recordada   boolean not null default false,
  descuento   int not null default 0 check (descuento between 0 and 100),  -- % que aplica el camarero
  feedback_pedido boolean not null default false,  -- ya se le preguntó "¿qué tal la cena?" (una sola vez)
  nota        int check (nota between 1 and 5),
  comentario  text,
  asistio     boolean,            -- lo dice el jefe y manda sobre la caja; null = se deduce de los tickets
  creada      timestamptz not null default now(),
  constraint de_alguien check (chat_id is not null or email is not null)
);
create index on reservas (chat_id);
create index on reservas (lower(email));

-- Tickets que manda la caja (TPV) al cerrar una cuenta. id es el de la caja: si lo reenvía, no se duplica.
-- reserva_id null = vino sin reservar (o no se encontró reserva en esa mesa a esa hora).
create table tickets (
  id          text primary key,
  mesa_id     int not null references mesas,
  cerrado     timestamptz not null,
  total       numeric(10, 2) not null check (total >= 0),
  reserva_id  int references reservas on delete set null,
  recibido    timestamptz not null default now()
);
create index on tickets (reserva_id);

-- Qué mesas ocupa cada reserva: una fila si es una mesa suelta, varias si es una combinación.
-- periodo se repite aquí porque una restricción solo puede mirar columnas de su propia tabla.
create table reserva_mesas (
  reserva_id  int not null references reservas on delete cascade,
  mesa_id     int not null references mesas,
  periodo     tstzrange not null,
  primary key (reserva_id, mesa_id),
  -- La garantía de verdad contra dobles reservas: la misma mesa no puede estar en dos reservas que se solapen.
  constraint mesa_libre exclude using gist (mesa_id with =, periodo with &&)
);

-- Horario. Sin plantilla para un mes se usa citas.dominio.horario.DEFECTO.
-- turnos: [["13:00","16:00"], ["20:00","00:00"]]; [] = cerrado.
create table plantillas (
  mes           date not null check (extract(day from mes) = 1),  -- siempre el día 1 del mes
  dia_semana    int  not null check (dia_semana between 0 and 6), -- 0 = lunes, como date.weekday()
  turnos        jsonb not null,
  duracion_min  int  not null check (duracion_min > 0),
  primary key (mes, dia_semana)
);

-- Cambios puntuales del jefe. null = se queda como en la plantilla.
create table cambios (
  fecha         date primary key,
  turnos        jsonb,                              -- [] = cerrado ese día
  duracion_min  int check (duracion_min > 0),
  motivo        text not null default ''
);

-- Usuarios de Telegram que han hecho /login con el código del jefe.
create table admins (
  user_id  bigint primary key,
  desde    timestamptz not null default now()
);

insert into mesas (id, plazas, zona) values
  (1, 2, 'interior'), (2, 2, 'interior'), (3, 2, 'interior'), (4, 2, 'interior'),
  (5, 4, 'interior'), (6, 4, 'interior'), (7, 4, 'interior'), (8, 4, 'interior'),
  (9, 6, 'interior'), (10, 6, 'interior'),
  (11, 8, 'interior'),
  (12, 2, 'terraza'), (13, 2, 'terraza'),
  (14, 4, 'terraza'), (15, 4, 'terraza');

insert into combinaciones (id, plazas) values (1, 4), (2, 4), (3, 8), (4, 12), (5, 4), (6, 8);
insert into combinacion_mesas values
  (1, 1), (1, 2),     -- interior: dos de 2 -> 4
  (2, 3), (2, 4),     -- interior: dos de 2 -> 4
  (3, 5), (3, 6),     -- interior: dos de 4 -> 8
  (4, 9), (4, 10),    -- interior: dos de 6 -> 12
  (5, 12), (5, 13),   -- terraza: dos de 2 -> 4
  (6, 14), (6, 15);   -- terraza: dos de 4 -> 8
select setval('combinaciones_id_seq', 6);
