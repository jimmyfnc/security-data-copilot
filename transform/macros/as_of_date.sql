{# The reporting date as a SQL DATE, taken from the `as_of_date` project variable. #}
{% macro as_of_date() -%}
    cast('{{ var("as_of_date") }}' as date)
{%- endmacro %}
