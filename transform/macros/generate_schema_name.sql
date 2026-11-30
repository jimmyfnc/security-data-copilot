{#
  By default dbt builds a model with `+schema: marts` into "<target schema>_marts"
  (here: main_marts). Overriding this built-in macro makes it plain "marts".
  This is one of the most common dbt customisations.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
