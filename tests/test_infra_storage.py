import aws_cdk as cdk
import duckdb
import pytest
from access_stack import AccessStack
from aws_cdk.assertions import Match, Template
from storage_stack import TABLES, StorageStack

ENV = cdk.Environment(account="111111111111", region="us-east-2")
SAMPLES = {
    "complaints": "cfpb_complaints_sample.parquet",
    "fdic_institutions": "fdic_institutions_sample.parquet",
    "hmda_lender_volumes": "hmda_lender_volumes_sample.parquet",
    "state_population": "census_state_population_sample.parquet",
}
ATHENA_TYPES = {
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


def test_lifecycle_archives_raw_and_expires_query_results(storage: Template) -> None:
    bucket = next(iter(storage.find_resources("AWS::S3::Bucket").values()))
    rules = {r["Id"]: r for r in bucket["Properties"]["LifecycleConfiguration"]["Rules"]}
    assert rules["archive-raw"]["Prefix"] == "raw/"
    assert rules["archive-raw"]["Transitions"] == [
        {"StorageClass": "GLACIER_IR", "TransitionInDays": 30}
    ]
    assert rules["expire-query-results"]["Prefix"] == "athena-results/"
    assert rules["expire-query-results"]["ExpirationInDays"] == 7
    assert "processed/" not in {r.get("Prefix") for r in rules.values()}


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


@pytest.mark.parametrize("table", sorted(TABLES))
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


def test_deploy_policy_has_no_iam_and_no_wildcard_resources() -> None:
    template = Template.from_stack(AccessStack(cdk.App(), "TestAccess", env=ENV))
    policy = next(iter(template.find_resources("AWS::IAM::ManagedPolicy").values()))
    for statement in policy["Properties"]["PolicyDocument"]["Statement"]:
        assert statement["Effect"] == "Allow"
        actions, resources = statement["Action"], statement["Resource"]
        for action in [actions] if isinstance(actions, str) else actions:
            assert action.split(":")[0] in {"s3", "glue", "athena", "ssm"}
        for resource in [resources] if isinstance(resources, (str, dict)) else resources:
            assert resource != "*"
