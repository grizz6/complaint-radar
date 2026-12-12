-- One row per state, DC and Puerto Rico. Complaints use postal codes and the Census Bureau uses FIPS
-- codes, so this table carries both. A unit test keeps the list equal to reference.STATE_CODES.

with postal_codes as (
    select state_fips, state_code
    from (
    values
    ('02', 'AK'), ('01', 'AL'), ('05', 'AR'), ('04', 'AZ'), ('06', 'CA'),
    ('08', 'CO'), ('09', 'CT'), ('11', 'DC'), ('10', 'DE'), ('12', 'FL'),
    ('13', 'GA'), ('15', 'HI'), ('19', 'IA'), ('16', 'ID'), ('17', 'IL'),
    ('18', 'IN'), ('20', 'KS'), ('21', 'KY'), ('22', 'LA'), ('25', 'MA'),
    ('24', 'MD'), ('23', 'ME'), ('26', 'MI'), ('27', 'MN'), ('29', 'MO'),
    ('28', 'MS'), ('30', 'MT'), ('37', 'NC'), ('38', 'ND'), ('31', 'NE'),
    ('33', 'NH'), ('34', 'NJ'), ('35', 'NM'), ('32', 'NV'), ('36', 'NY'),
    ('39', 'OH'), ('40', 'OK'), ('41', 'OR'), ('42', 'PA'), ('72', 'PR'),
    ('44', 'RI'), ('45', 'SC'), ('46', 'SD'), ('47', 'TN'), ('48', 'TX'),
    ('49', 'UT'), ('51', 'VA'), ('50', 'VT'), ('53', 'WA'), ('55', 'WI'),
    ('54', 'WV'), ('56', 'WY')
    ) as codes (state_fips, state_code)
)

select
    postal_codes.state_code,
    population.state_name,
    population.population,
    population.population_year
from {{ source('raw', 'state_population') }} as population
left join postal_codes
    on population.state_fips = postal_codes.state_fips
