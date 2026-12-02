-- Generated from PowerCenter mapping m_FL_JS_STAGING_FULL, target STG_PRODUCTS. Do not edit by hand.
-- Transformations: SQ_RAW_PRODUCTS (Source Qualifier), EXP_PRODUCTS (Expression)
-- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_PRODUCTS.PRODUCT_PRICE_CENTS (number(15,0)) <- port EXP_PRODUCTS.PRODUCT_PRICE (double(15,0)): the value goes into a column with a different name; this target also has a column PRODUCT_PRICE, fed by port EXP_PRODUCTS.PRODUCT_PRICE_CENTS (possible swap)
-- REVIEW [cross-wiring] m_FL_JS_STAGING_FULL: column STG_PRODUCTS.PRODUCT_PRICE (number(12,2)) <- port EXP_PRODUCTS.PRODUCT_PRICE_CENTS (double(15,0)): the value goes into a column with a different name; this target also has a column PRODUCT_PRICE_CENTS, fed by port EXP_PRODUCTS.PRODUCT_PRICE (possible swap)

with

sq_raw_products as (
    select 
        sku as sku,
        name as name,
        type as type,
        price as price,
        description as description
    from {{ source('raw', 'raw_products') }}
),

exp_products as (
    select
        sku as product_id,
        name as product_name,
        type as product_type,
        (price / 100) as product_price,
        price as product_price_cents,
        description as product_description,
        (CASE WHEN (upper(ltrim(rtrim(type))) = 'JAFFLE') THEN 1 ELSE 0 END) as is_food_item,
        (CASE WHEN (upper(ltrim(rtrim(type))) = 'BEVERAGE') THEN 1 ELSE 0 END) as is_drink_item
    from sq_raw_products
),

final as (
    select
        cast(exp_products.product_id as VARCHAR) as product_id,
        cast(exp_products.product_name as VARCHAR) as product_name,
        cast(exp_products.product_type as VARCHAR) as product_type,
        cast(exp_products.product_price as DECIMAL(15,0)) as product_price_cents,
        cast(exp_products.product_price_cents as DECIMAL(12,2)) as product_price,
        cast(exp_products.product_description as VARCHAR) as product_description,
        cast(exp_products.is_food_item as DECIMAL(1,0)) as is_food_item,
        cast(exp_products.is_drink_item as DECIMAL(1,0)) as is_drink_item
    from exp_products
)

select * from final
