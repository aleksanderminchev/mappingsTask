-- Generated from PowerCenter mapping m_FL_JS_MARTS_CORE, target SUPPLIES. Do not edit by hand.
-- Transformations: SQ_STG_SUPPLIES (Source Qualifier)

with

sq_stg_supplies as (
    select 
        supply_id as supply_id,
        supply_name as supply_name,
        supply_cost_cents as supply_cost_cents,
        supply_cost as supply_cost,
        is_perishable as is_perishable,
        product_id as product_id
    from {{ ref('stg_supplies') }}
),

final as (
    select
        cast(sq_stg_supplies.supply_id as VARCHAR) as supply_id,
        cast(sq_stg_supplies.supply_name as VARCHAR) as supply_name,
        cast(sq_stg_supplies.supply_cost_cents as DECIMAL(12,2)) as supply_cost_cents,
        cast(sq_stg_supplies.supply_cost as DECIMAL(12,2)) as supply_cost,
        cast(sq_stg_supplies.is_perishable as DECIMAL(1,0)) as is_perishable,
        cast(sq_stg_supplies.product_id as VARCHAR) as product_id
    from sq_stg_supplies
)

select * from final
