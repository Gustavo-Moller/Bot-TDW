begin;

do $$
declare
  source_guild bigint := 1407363296327237702;
  target_guild bigint := 1487810760624050266;
  rec record;
  insert_columns text;
  select_columns text;
  has_global_id_pk boolean;
begin
  for rec in
    select table_schema, table_name
    from information_schema.columns
    where table_schema = 'public'
      and column_name = 'guild_id'
    group by table_schema, table_name
    order by table_name
  loop
    select exists (
      select 1
      from information_schema.table_constraints tc
      join information_schema.key_column_usage kcu
        on kcu.constraint_name = tc.constraint_name
       and kcu.table_schema = tc.table_schema
       and kcu.table_name = tc.table_name
      where tc.table_schema = rec.table_schema
        and tc.table_name = rec.table_name
        and tc.constraint_type = 'PRIMARY KEY'
        and kcu.column_name = 'id'
    )
    into has_global_id_pk;

    if has_global_id_pk then
      raise notice 'Pulando %.%: PK global em id exige remapeamento manual.', rec.table_schema, rec.table_name;
      continue;
    end if;

    select string_agg(format('%I', c.column_name), ', ' order by c.ordinal_position)
    into insert_columns
    from information_schema.columns c
    where c.table_schema = rec.table_schema
      and c.table_name = rec.table_name;

    select string_agg(
      case
        when c.column_name = 'guild_id' then format('%L as guild_id', target_guild)
        else format('%I', c.column_name)
      end,
      ', '
      order by c.ordinal_position
    )
    into select_columns
    from information_schema.columns c
    where c.table_schema = rec.table_schema
      and c.table_name = rec.table_name;

    execute format(
      'delete from %I.%I where guild_id = %L',
      rec.table_schema,
      rec.table_name,
      target_guild
    );

    execute format(
      'insert into %I.%I (%s) select %s from %I.%I where guild_id = %L',
      rec.table_schema,
      rec.table_name,
      insert_columns,
      select_columns,
      rec.table_schema,
      rec.table_name,
      source_guild
    );

    raise notice 'Clonado %.%', rec.table_schema, rec.table_name;
  end loop;
end $$;

commit;
