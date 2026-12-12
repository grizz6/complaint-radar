-- Maps every product name the CFPB has used since 2011 to the 11 products it uses today.
--
-- The CFPB renamed and regrouped products in April 2017 and August 2023. The rule here: a complaint
-- goes where the CFPB files that kind of complaint now. '*' covers every sub-product that has no
-- row of its own. A product name missing from this list fails the not_null test on
-- stg_complaints.product_category, so a future renaming cannot pass unnoticed.

select
    product,
    sub_product,
    product_category
from (
    values
    -- Names still in use
    ('Checking or savings account', '*', 'Checking or savings account'),
    ('Credit card', '*', 'Credit card'),
    ('Credit reporting or other personal consumer reports', '*', 'Credit reporting'),
    ('Debt collection', '*', 'Debt collection'),
    ('Debt or credit management', '*', 'Debt or credit management'),
    ('Money transfer, virtual currency, or money service', '*', 'Money transfer or virtual currency'),
    ('Mortgage', '*', 'Mortgage'),
    ('Payday loan, title loan, personal loan, or advance loan', '*', 'Payday, title or personal loan'),
    ('Prepaid card', '*', 'Prepaid card'),
    ('Student loan', '*', 'Student loan'),
    ('Vehicle loan or lease', '*', 'Vehicle loan or lease'),

    -- Names retired in April 2017
    ('Bank account or service', '*', 'Checking or savings account'),
    ('Credit reporting', '*', 'Credit reporting'),
    ('Money transfers', '*', 'Money transfer or virtual currency'),
    ('Virtual currency', '*', 'Money transfer or virtual currency'),
    ('Payday loan', '*', 'Payday, title or personal loan'),
    ('Consumer Loan', '*', 'Payday, title or personal loan'),
    ('Consumer Loan', 'Vehicle loan', 'Vehicle loan or lease'),
    ('Consumer Loan', 'Vehicle lease', 'Vehicle loan or lease'),
    ('Other financial service', '*', 'Money transfer or virtual currency'),
    ('Other financial service', 'Debt settlement', 'Debt or credit management'),
    ('Other financial service', 'Credit repair', 'Debt or credit management'),
    ('Other financial service', 'Refund anticipation check', 'Payday, title or personal loan'),
    ('Prepaid card', 'Mobile wallet', 'Money transfer or virtual currency'),

    -- Names retired in August 2023
    ('Credit reporting, credit repair services, or other personal consumer reports', '*', 'Credit reporting'),
    (
        'Credit reporting, credit repair services, or other personal consumer reports',
        'Credit repair services',
        'Debt or credit management'
    ),
    ('Payday loan, title loan, or personal loan', '*', 'Payday, title or personal loan'),
    ('Credit card or prepaid card', '*', 'Credit card'),
    ('Credit card or prepaid card', 'General-purpose prepaid card', 'Prepaid card'),
    ('Credit card or prepaid card', 'Government benefit card', 'Prepaid card'),
    ('Credit card or prepaid card', 'Gift card', 'Prepaid card'),
    ('Credit card or prepaid card', 'Payroll card', 'Prepaid card'),
    ('Credit card or prepaid card', 'Student prepaid card', 'Prepaid card'),

    -- Sub-products that moved to another product in August 2023
    (
        'Money transfer, virtual currency, or money service',
        'Debt settlement',
        'Debt or credit management'
    ),
    (
        'Money transfer, virtual currency, or money service',
        'Refund anticipation check',
        'Payday, title or personal loan'
    ),
    ('Vehicle loan or lease', 'Title loan', 'Payday, title or personal loan')
) as mapping (product, sub_product, product_category)
