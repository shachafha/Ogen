create table if not exists floors (
  floor_id text primary key,
  name text not null,
  building_name text,
  level_label text,
  index_name text not null default 'ogen-localization',
  meters_per_pixel double precision,
  floorplan_object_path text,
  floorplan_content_type text,
  floorplan_original_filename text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists floor_graphs (
  floor_id text primary key references floors(floor_id) on delete cascade,
  graph jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists floor_rooms (
  floor_id text primary key references floors(floor_id) on delete cascade,
  payload jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists floor_assets (
  id bigserial primary key,
  floor_id text not null references floors(floor_id) on delete cascade,
  kind text not null,
  object_path text not null,
  filename text not null,
  node_id text,
  location integer,
  direction text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (floor_id, kind, object_path)
);

create index if not exists floor_assets_floor_kind_idx
  on floor_assets (floor_id, kind);

create index if not exists floor_assets_capture_idx
  on floor_assets (floor_id, kind, location, direction);

create table if not exists node_descriptions (
  floor_id text not null references floors(floor_id) on delete cascade,
  model_tag text not null,
  filename text not null,
  location integer,
  direction text,
  payload jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (floor_id, model_tag, filename)
);

create index if not exists node_descriptions_floor_model_idx
  on node_descriptions (floor_id, model_tag);

create table if not exists floor_text_assets (
  floor_id text not null references floors(floor_id) on delete cascade,
  kind text not null,
  content text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (floor_id, kind)
);
