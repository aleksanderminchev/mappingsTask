-- Generated from PowerCenter mapping m_FL_JS_STAGING_FULL, target STG_ORDER_ITEMS. Do not edit by hand.
-- Transformations: SQ_RAW_ITEMS (Source Qualifier), EXP_ORDER_ITEMS (Expression)

with

sq_raw_items as (
    select 
        id as id,
        order_id as order_id,
        sku as sku
    from {{ source('raw', 'raw_items') }}
),

exp_order_items as (
    select
        order_id as order_id,
        id as order_item_id,
        sku as product_id
    from sq_raw_items
),

final as (
    select
        cast(exp_order_items.order_item_id as VARCHAR) as order_item_id,
        cast(exp_order_items.order_id as VARCHAR) as order_id,
        cast(exp_order_items.product_id as VARCHAR) as product_id
    from exp_order_items
)

select * from final
