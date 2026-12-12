import aws_cdk as cdk
import duckdb
import pytest
from aws_cdk.assertions import Match, Template
from storage_stack import TABLES, StorageStack

ENV = cdk.Environment(account="111111111111", region="us-east-2")
SAMPLES = {
    "complaints": "cfpb_complaints_sample.parquet",
    "fdic_institutions": "fdic_institutions_sample.parquet",
    "hmda_lender_volumes": "hmda_lender_volumes_sample.parquet",
    "state_population": "census_state_population_sample.parquet",
}
RESULTS = {name for name in TABLES if name.startswith("mart_")}
ATHENA_TYPES = {
    "BOOLEAN": "boolean",
    "VARCHAR": "string",
    "BIGINT": "bigint",
    "INTEGER": "int",
    "DOUBLE": "double",
    "DATE": "date",
}


@pytest.fixture(scope="module")
def storage() -> Template:
    return Template.from_stack(StorageStack(cdk.App(), "TestStorage", env=ENV))


def test_bucket_is_private_encrypted_and_kept(storage: Template) -> None:
    storage.has_resource(
        "AWS::S3::Bucket",
        {
            "DeletionPolicy": "Retain",
            "Properties": {
                "PublicAccessBlockConfiguration": {
                    "BlockPublicAcls": True,
                    "BlockPublicPolicy": True,
                    "IgnorePublicAcls": True,
                    "RestrictPublicBuckets": True,
                },
                "BucketEncryption": Match.any_value(),
            },
        },
    )
    storage.has_resource_properties(
        "AWS::S3::BucketPolicy",
        {
            "PolicyDocument": {
                "Statement": [
                    Match.object_like(
                        {
                            "Effect": "Deny",
                            "Condition": {"Bool": {"aws:SecureTransport": "false"}},
                        }
                    )
                ]
            }
        },
    )


def test_only_query_results_expire(storage: Template) -> None:
    bucket = next(iter(storage.find_resources("AWS::S3::Bucket").values()))
    rules = bucket["Properties"]["LifecycleConfiguration"]["Rules"]
    expiring = {r["Prefix"]: r["ExpirationInDays"] for r in rules if "ExpirationInDays" in r}
    assert expiring == {"athena-results/": 7}


def test_workgroup_enforces_the_1_gb_query_cap(storage: Template) -> None:
    storage.has_resource_properties(
        "AWS::Athena::WorkGroup",
        {
            "WorkGroupConfiguration": {
                "BytesScannedCutoffPerQuery": 1_000_000_000,
                "EnforceWorkGroupConfiguration": True,
            }
        },
    )


@pytest.mark.parametrize("table", sorted(set(TABLES) - RESULTS))
def test_table_columns_match_the_parquet_files(table: str, samples) -> None:
    described = duckdb.sql(f"DESCRIBE SELECT * FROM read_parquet('{samples / SAMPLES[table]}')")
    actual = {name.lower(): ATHENA_TYPES[kind] for name, kind, *_ in described.fetchall()}
    if table == "complaints":  # in the full data these two live in the folder names, not the files
        del actual["year"], actual["month"]
    assert TABLES[table] == actual


def test_complaints_month_folders_follow_the_layout_on_disk(storage: Template) -> None:
    tables = storage.find_resources("AWS::Glue::Table").values()
    complaints = next(
        t["Properties"]["TableInput"]
        for t in tables
        if t["Properties"]["TableInput"]["Name"] == "complaints"
    )
    assert [k["Name"] for k in complaints["PartitionKeys"]] == ["year", "month"]
    template = complaints["Parameters"]["storage.location.template"]
    assert "year=${year}/month=${month}/" in str(template)
