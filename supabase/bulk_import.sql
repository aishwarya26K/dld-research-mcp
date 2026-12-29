\set ON_ERROR_STOP on

begin;
create temporary table sales_stage (
  source_row_number integer,
  transaction_number text,
  instance_date timestamp,
  procedure_name text,
  offplan_status text,
  freehold_status text,
  usage_name text,
  area_name text,
  property_type text,
  property_subtype text,
  transaction_value_aed numeric(18,2),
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
  project_name text
) on commit drop;

\copy sales_stage from 'sales_staging_2026-06-17_2026-12-17.csv' with (format csv, header true)

do $$
begin
  if (select count(*) from sales_stage) <> 71424 then
    raise exception 'Unexpected staging row count';
  end if;
  if exists (select 1 from sales_stage where instance_date::date not between date '2026-06-17' and date '2026-12-17') then
    raise exception 'Date outside agreed window';
  end if;
end $$;

insert into dld.sales_transactions (
  import_batch_id, source_row_number, transaction_number, instance_date,
  procedure_name, offplan_status, freehold_status, usage_name, area_name,
  property_type, property_subtype, transaction_value_aed, procedure_area_sqm,
  actual_area_sqm, rooms, parking, nearest_metro, nearest_mall,
  nearest_landmark, total_buyers, total_sellers, master_project, project_name
)
select 1, source_row_number, transaction_number, instance_date,
  nullif(procedure_name,''), nullif(offplan_status,''), nullif(freehold_status,''),
  nullif(usage_name,''), area_name, nullif(property_type,''),
  nullif(property_subtype,''), transaction_value_aed, procedure_area_sqm,
  actual_area_sqm, nullif(rooms,''), nullif(parking,''), nullif(nearest_metro,''),
  nullif(nearest_mall,''), nullif(nearest_landmark,''), total_buyers,
  total_sellers, nullif(master_project,''), nullif(project_name,'')
from sales_stage
on conflict (import_batch_id, source_row_number) do update set
  transaction_number=excluded.transaction_number,
  instance_date=excluded.instance_date,
  procedure_name=excluded.procedure_name,
  offplan_status=excluded.offplan_status,
  freehold_status=excluded.freehold_status,
  usage_name=excluded.usage_name,
  area_name=excluded.area_name,
  property_type=excluded.property_type,
  property_subtype=excluded.property_subtype,
  transaction_value_aed=excluded.transaction_value_aed,
  procedure_area_sqm=excluded.procedure_area_sqm,
  actual_area_sqm=excluded.actual_area_sqm,
  rooms=excluded.rooms,
  parking=excluded.parking,
  nearest_metro=excluded.nearest_metro,
  nearest_mall=excluded.nearest_mall,
  nearest_landmark=excluded.nearest_landmark,
  total_buyers=excluded.total_buyers,
  total_sellers=excluded.total_sellers,
  master_project=excluded.master_project,
  project_name=excluded.project_name;

do $$
begin
  if (select count(*) from dld.sales_transactions where import_batch_id=1) <> 71424 then
    raise exception 'Final row count mismatch';
  end if;
end $$;
commit;
