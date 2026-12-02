-- Generated from PowerCenter mapping m_FL_JS_MARTS_CORE, target PRODUCTS. Do not edit by hand.
-- Transformations: SQ_STG_PRODUCTS (Source Qualifier)

with

sq_stg_products as (
    select 
        product_id as product_id,
        product_name as product_name,
        product_type as product_type,
        product_price_cents as product_price_cents,
        product_price as product_price,
        product_description as product_description,
        is_food_item as is_food_item,
        is_drink_item as is_drink_item
    from {{ ref('stg_products') }}
),

final as (
    select
        cast(sq_stg_products.product_id as VARCHAR) as product_id,
        cast(sq_stg_products.product_name as VARCHAR) as product_name,
        cast(sq_stg_products.product_type as VARCHAR) as product_type,
        cast(sq_stg_products.product_price_cents as DECIMAL(15,0)) as product_price_cents,
        cast(sq_stg_products.product_price as DECIMAL(12,2)) as product_price,
        cast(sq_stg_products.product_description as VARCHAR) as product_description,
        cast(sq_stg_products.is_food_item as DECIMAL(1,0)) as is_food_item,
        cast(sq_stg_products.is_drink_item as DECIMAL(1,0)) as is_drink_item
    from sq_stg_products
)

select * from final
