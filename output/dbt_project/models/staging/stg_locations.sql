-- Generated from PowerCenter mapping m_FL_JS_STAGING_FULL, target STG_LOCATIONS. Do not edit by hand.
-- Transformations: SQ_RAW_STORES (Source Qualifier), EXP_LOCATIONS (Expression), SRT_LOC_BEFORE (Sorter), RTR_REGION (Router), SRT_APAC (Sorter), SRT_AMER (Sorter), SRT_EMEA (Sorter), EXP_APAC_RENAME_TRANS (Expression), EXP_AMER_RENAME_TRANS (Expression), EXP_EMEA_RENAME_TRANS (Expression), UN_REGIONS (Union), SRT_LOC_AFTER (Sorter)

with

sq_raw_stores as (
    select 
        id as id,
        name as name,
        opened_at as opened_at,
        tax_rate as tax_rate
    from {{ source('raw', 'raw_stores') }}
),

exp_locations as (
    select
        tax_rate as tax_rate,
        id as location_id,
        name as location_name,
        date_trunc('day', opened_at) as opened_date,
        (CASE WHEN (tax_rate >= 0.15) THEN 'EMEA' ELSE (CASE WHEN (tax_rate >= 0.09) THEN 'APAC' ELSE 'AMER' END) END) as region
    from sq_raw_stores
),

srt_loc_before as (
    select 
        location_id as location_id,
        location_name as location_name,
        opened_date as opened_date,
        tax_rate as tax_rate,
        region as region
    from exp_locations
),

rtr_region__g_apac as (
    select
        location_id as location_id1,
        location_name as location_name1,
        opened_date as opened_date1,
        tax_rate as tax_rate1,
        region as region1
    from srt_loc_before
    where (region = 'APAC')
),

rtr_region__g_amer as (
    select
        location_id as location_id3,
        location_name as location_name3,
        opened_date as opened_date3,
        tax_rate as tax_rate3,
        region as region3
    from srt_loc_before
    where (region = 'AMER')
),

rtr_region__g_emea as (
    select
        location_id as location_id4,
        location_name as location_name4,
        opened_date as opened_date4,
        tax_rate as tax_rate4,
        region as region4
    from srt_loc_before
    where (region = 'EMEA')
),

srt_apac as (
    select 
        location_id1 as location_id1,
        location_name1 as location_name1,
        opened_date1 as opened_date1,
        tax_rate1 as tax_rate1,
        region1 as region1
    from rtr_region__g_apac
),

srt_amer as (
    select 
        location_id3 as location_id3,
        location_name3 as location_name3,
        opened_date3 as opened_date3,
        tax_rate3 as tax_rate3,
        region3 as region3
    from rtr_region__g_amer
),

srt_emea as (
    select 
        location_id4 as location_id4,
        location_name4 as location_name4,
        opened_date4 as opened_date4,
        tax_rate4 as tax_rate4,
        region4 as region4
    from rtr_region__g_emea
),

exp_apac_rename_trans as (
    select
        location_id1 as location_id,
        location_name1 as location_name,
        opened_date1 as opened_date,
        tax_rate1 as tax_rate,
        region1 as region
    from srt_apac
),

exp_amer_rename_trans as (
    select
        location_id3 as location_id,
        location_name3 as location_name,
        opened_date3 as opened_date,
        tax_rate3 as tax_rate,
        region3 as region
    from srt_amer
),

exp_emea_rename_trans as (
    select
        location_id4 as location_id,
        location_name4 as location_name,
        opened_date4 as opened_date,
        tax_rate4 as tax_rate,
        region4 as region
    from srt_emea
),

un_regions as (
    select
        location_id as location_id,
        location_name as location_name,
        opened_date as opened_date,
        tax_rate as tax_rate,
        region as region
    from exp_apac_rename_trans
    union all
    select
        location_id as location_id,
        location_name as location_name,
        opened_date as opened_date,
        tax_rate as tax_rate,
        region as region
    from exp_amer_rename_trans
    union all
    select
        location_id as location_id,
        location_name as location_name,
        opened_date as opened_date,
        tax_rate as tax_rate,
        region as region
    from exp_emea_rename_trans
),

srt_loc_after as (
    select 
        location_id as location_id,
        location_name as location_name,
        opened_date as opened_date,
        tax_rate as tax_rate,
        region as region
    from un_regions
),

final as (
    select
        cast(srt_loc_after.location_id as VARCHAR) as location_id,
        cast(srt_loc_after.location_name as VARCHAR) as location_name,
        cast(srt_loc_after.opened_date as TIMESTAMP) as opened_date,
        cast(srt_loc_after.tax_rate as DECIMAL(6,4)) as tax_rate,
        cast(srt_loc_after.region as VARCHAR) as region
    from srt_loc_after
)

select * from final
