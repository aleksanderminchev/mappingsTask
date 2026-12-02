-- Generated from PowerCenter mapping m_FL_JS_STAGING_FULL, target STG_CUSTOMERS. Do not edit by hand.
-- Transformations: SQ_RAW_CUSTOMERS (Source Qualifier)
-- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_CUSTOMERS.CUSTOMER_ID (varchar2(100)) <- port SQ_RAW_CUSTOMERS.ID (string(100)): the value goes into a column with a different name
-- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_CUSTOMERS.CUSTOMER_NAME (varchar2(200)) <- port SQ_RAW_CUSTOMERS.NAME (string(200)): the value goes into a column with a different name

with

sq_raw_customers as (
    select 
        id as id,
        name as name
    from {{ source('raw', 'raw_customers') }}
),

final as (
    select
        cast(sq_raw_customers.id as VARCHAR) as customer_id,
        cast(sq_raw_customers.name as VARCHAR) as customer_name
    from sq_raw_customers
)

select * from final
