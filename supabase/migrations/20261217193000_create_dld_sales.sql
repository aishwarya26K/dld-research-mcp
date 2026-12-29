create schema if not exists dld;

create table if not exists dld.import_batches (
  id bigint generated always as identity primary key,
  source_file text not null,
  source_sha256 text not null unique,
  source_url text not null,
  window_start date not null,
  window_end date not null,
  row_count integer not null check (row_count >= 0),
  imported_at timestamptz not null default now()
);

create table if not exists dld.sales_transactions (
  id bigint generated always as identity primary key,
  import_batch_id bigint not null references dld.import_batches(id),
  source_row_number integer not null check (source_row_number > 1),
  transaction_number text not null,
  instance_date timestamp not null,
  procedure_name text,
  offplan_status text,
  freehold_status text,
  usage_name text,
  area_name text not null,
  property_type text,
  property_subtype text,
  transaction_value_aed numeric(18,2) not null check (transaction_value_aed > 0),
  procedure_area_sqm numeric(14,2),
  actual_area_sqm numeric(14,2),
  rooms text,
  parking text,
  nearest_metro text,
  nearest_mall text,
  nearest_landmark text,
  total_buyers integer,
  total_sellers integer,
  master_project text,
  project_name text,
  unique (import_batch_id, source_row_number)
);

create index if not exists sales_transactions_date_idx on dld.sales_transactions (instance_date desc);
create index if not exists sales_transactions_area_date_idx on dld.sales_transactions (area_name, instance_date desc);
create index if not exists sales_transactions_project_date_idx on dld.sales_transactions (project_name, instance_date desc);
create index if not exists sales_transactions_type_price_idx on dld.sales_transactions (property_subtype, transaction_value_aed);

revoke all on schema dld from anon, authenticated;
revoke all on all tables in schema dld from anon, authenticated;
