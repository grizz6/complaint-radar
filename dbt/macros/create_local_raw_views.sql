{# Creates the `raw` schema that the sources point at. DBT_DATA=samples uses the small committed
   samples (as CI does); the default is the full local data. #}
{% macro create_local_raw_views() %}
  {% if execute and target.type == 'duckdb' %}
    {% if env_var('DBT_DATA', 'full') == 'samples' %}
      {% set root = '../data/samples' %}
      {% set files = {
        'complaints': root ~ '/cfpb_complaints_sample.parquet',
        'fdic_institutions': root ~ '/fdic_institutions_sample.parquet',
        'hmda_lender_volumes': root ~ '/hmda_lender_volumes_sample.parquet',
        'state_population': root ~ '/census_state_population_sample.parquet',
        'fdic_financials': root ~ '/fdic_financials_sample.parquet',
        'company_members': root ~ '/company_members.parquet',
      } %}
    {% else %}
      {% set root = '../data/processed' %}
      {% set files = {
        'complaints': root ~ '/cfpb_complaints/**/*.parquet',
        'fdic_institutions': root ~ '/fdic/institutions.parquet',
        'hmda_lender_volumes': root ~ '/hmda/lender_volumes.parquet',
        'state_population': root ~ '/census/state_population.parquet',
        'fdic_financials': root ~ '/fdic/financials.parquet',
        'company_members': root ~ '/company_members/company_members.parquet',
      } %}
    {% endif %}
    {% do run_query('create schema if not exists raw') %}
    {% for name, path in files.items() %}
      {% do run_query(
        "create or replace view raw." ~ name ~ " as select * from read_parquet('" ~ path
        ~ "', hive_partitioning = " ~ ('true' if '**' in path else 'false') ~ ")"
      ) %}
    {% endfor %}
  {% endif %}
{% endmacro %}
