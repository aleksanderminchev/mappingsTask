-- Generated from PowerCenter mapping m_FL_JS_STAGING_FULL, target STG_SUPPLIES. Do not edit by hand.
-- Transformations: SQ_RAW_SUPPLIES (Source Qualifier), SQ_RAW_PRODUCTS1 (Source Qualifier), JNR_SUPPLIES_PRODUCTS (Joiner), EXP_SUPPLIES (Expression)

with

sq_raw_supplies as (
    select 
        id as id,
        name as name,
        cost as cost,
        perishable as perishable,
        sku as sku
    from {{ source('raw', 'raw_supplies') }}
),

sq_raw_products1 as (
    select 
        sku as sku,
        name as name,
        type as type,
        price as price,
        description as description
    from {{ source('raw', 'raw_products') }}
),

jnr_supplies_products as (
    select
        d.id as id,
        d.name as name,
        d.cost as cost,
        d.perishable as perishable,
        d.sku as sku,
        m.sku as sku1
    from sq_raw_supplies as d
    inner join sq_raw_products1 as m
        on (m.sku = d.sku)
),

exp_supplies as (
    select
        id as supply_id,
        name as supply_name,
        cost as supply_cost_cents,
        (cost / 100) as supply_cost,
        (CASE WHEN ((perishable = 'Y') OR (perishable = '1')) THEN 1 ELSE 0 END) as is_perishable,
        sku as product_id
    from jnr_supplies_products
),

final as (
    select
        cast(exp_supplies.supply_id as VARCHAR) as supply_id,
        cast(exp_supplies.supply_name as VARCHAR) as supply_name,
        cast(exp_supplies.supply_cost_cents as DECIMAL(12,2)) as supply_cost_cents,
        cast(exp_supplies.supply_cost as DECIMAL(12,2)) as supply_cost,
        cast(exp_supplies.is_perishable as DECIMAL(1,0)) as is_perishable,
        cast(exp_supplies.product_id as VARCHAR) as product_id
    from exp_supplies
)

select * from final
