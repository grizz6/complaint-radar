"""S3 bucket, Glue catalog and Athena workgroup for the complaint data."""

from __future__ import annotations

from typing import Any

import aws_cdk as cdk
from aws_cdk import aws_athena as athena
from aws_cdk import aws_glue as glue
from aws_cdk import aws_s3 as s3
from constructs import Construct

BUCKET_PREFIX = "complaint-radar-data"
DATABASE = "complaint_radar"
WORKGROUP = "complaint-radar"
MAX_BYTES_PER_QUERY = 1_000_000_000  # 1 GB, at most half a cent at $5 per TB
FIRST_YEAR, LAST_YEAR = 2011, 2035

# Table name -> column name -> Athena type. Tests compare these with the real Parquet files.
TABLES: dict[str, dict[str, str]] = {
    "complaints": {
        "date_received": "date",
        "product": "string",
        "sub_product": "string",
        "issue": "string",
        "sub_issue": "string",
        "company_public_response": "string",
        "company": "string",
        "state": "string",
        "zip_code": "string",
        "tags": "string",
        "submitted_via": "string",
        "date_sent_to_company": "date",
        "company_response_to_consumer": "string",
        "timely_response": "string",
        "complaint_id": "bigint",
    },
    "fdic_institutions": {
        "namehcr": "string",
        "city": "string",
        "active": "bigint",
        "bkclass": "string",
        "rssdhcr": "string",
        "repdte": "date",
        "stname": "string",
        "asset": "bigint",
        "cert": "bigint",
        "dep": "bigint",
        "name": "string",
        "id": "string",
    },
    "hmda_lender_volumes": {
        "lei": "string",
        "year": "bigint",
        "lar_records": "bigint",
        "applications": "bigint",
        "originations": "bigint",
        "originated_amount": "double",
        "purchased_loans": "bigint",
        "name": "string",
    },
    "state_population": {
        "state_fips": "string",
        "state_name": "string",
        "population": "bigint",
        "population_year": "int",
    },
    # Results, rebuilt by the daily job
    "mart_company_rankings": {
        "company": "string",
        "measure": "string",
        "complaints": "bigint",
        "prior_complaints": "bigint",
        "size_units": "double",
        "complaint_rate": "double",
        "prior_complaint_rate": "double",
        "rate_change_pct": "double",
        "has_spike_month": "boolean",
        "rank_highest_rate": "bigint",
        "not_ranked_reason": "string",
        "period_start": "date",
        "period_end": "date",
    },
    "mart_company_responses": {
        "company": "string",
        "complaints": "bigint",
        "closed_complaints": "bigint",
        "on_time_pct": "double",
        "relief_pct": "double",
    },
    "mart_company_monthly": {
        "company": "string",
        "month_received": "date",
        "product_category": "string",
        "complaints": "bigint",
        "closed_complaints": "bigint",
        "closed_on_time": "bigint",
        "closed_with_relief": "bigint",
        "deposits_usd": "bigint",
    },
    "mart_company_jumps": {
        "company": "string",
        "month_received": "date",
        "complaints": "bigint",
        "expected_complaints": "bigint",
        "is_checked": "boolean",
        "is_jump": "boolean",
        "main_product": "string",
        "companies_jumping": "bigint",
    },
    "mart_state_rates": {
        "state_code": "string",
        "state_name": "string",
        "population": "bigint",
        "product_category": "string",
        "complaints": "bigint",
        "prior_complaints": "bigint",
        "per_100k_residents": "double",
        "change_pct": "double",
    },
}


class StorageStack(cdk.Stack):
    """Private data bucket, SQL table definitions, and a workgroup that caps every query."""

    def __init__(self, scope: Construct, construct_id: str, **kwargs: Any):
        super().__init__(scope, construct_id, **kwargs)
        self.bucket = self._bucket()
        database = glue.CfnDatabase(
            self,
            "Database",
            catalog_id=self.account,
            database_input=glue.CfnDatabase.DatabaseInputProperty(name=DATABASE),
        )
        for name, columns in TABLES.items():
            self._table(name, columns).add_resource_dependency(database)
        self._workgroup()
        cdk.CfnOutput(self, "DataBucketName", value=self.bucket.bucket_name)

    def _bucket(self) -> s3.Bucket:
        """Kept if the stack is deleted, so a mistaken delete cannot destroy the data."""
        return s3.Bucket(
            self,
            "Data",
            bucket_name=f"{BUCKET_PREFIX}-{self.account}-{self.region}",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            removal_policy=cdk.RemovalPolicy.RETAIN,
            lifecycle_rules=[
                s3.LifecycleRule(
                    id="expire-query-results",
                    prefix="athena-results/",
                    expiration=cdk.Duration.days(7),
                ),
                s3.LifecycleRule(
                    id="abort-incomplete-uploads",
                    abort_incomplete_multipart_upload_after=cdk.Duration.days(1),
                ),
            ],
        )

    def _table(self, name: str, columns: dict[str, str]) -> glue.CfnTable:
        location = f"s3://{self.bucket.bucket_name}/processed/{name}/"
        parameters = {"classification": "parquet", "EXTERNAL": "TRUE"}
        partition_keys = []
        if name == "complaints":
            # Partition projection: Athena derives the month folders from this rule, so new months
            # are queryable as soon as their files arrive, with no crawler to run or pay for.
            parameters |= {
                "projection.enabled": "true",
                "projection.year.type": "integer",
                "projection.year.range": f"{FIRST_YEAR},{LAST_YEAR}",
                "projection.month.type": "integer",
                "projection.month.range": "1,12",
                "storage.location.template": location + "year=${year}/month=${month}/",
            }
            partition_keys = [
                glue.CfnTable.ColumnProperty(name=key, type="int") for key in ("year", "month")
            ]
        return glue.CfnTable(
            self,
            "Table" + name.title().replace("_", ""),
            catalog_id=self.account,
            database_name=DATABASE,
            table_input=glue.CfnTable.TableInputProperty(
                name=name,
                table_type="EXTERNAL_TABLE",
                parameters=parameters,
                partition_keys=partition_keys,
                storage_descriptor=glue.CfnTable.StorageDescriptorProperty(
                    columns=[
                        glue.CfnTable.ColumnProperty(name=column, type=kind)
                        for column, kind in columns.items()
                    ],
                    location=location,
                    input_format="org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat",
                    output_format="org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat",
                    serde_info=glue.CfnTable.SerdeInfoProperty(
                        serialization_library=(
                            "org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe"
                        )
                    ),
                ),
            ),
        )

    def _workgroup(self) -> None:
        athena.CfnWorkGroup(
            self,
            "Workgroup",
            name=WORKGROUP,
            recursive_delete_option=True,
            work_group_configuration=athena.CfnWorkGroup.WorkGroupConfigurationProperty(
                bytes_scanned_cutoff_per_query=MAX_BYTES_PER_QUERY,
                enforce_work_group_configuration=True,
                publish_cloud_watch_metrics_enabled=False,
                result_configuration=athena.CfnWorkGroup.ResultConfigurationProperty(
                    output_location=f"s3://{self.bucket.bucket_name}/athena-results/",
                    encryption_configuration=athena.CfnWorkGroup.EncryptionConfigurationProperty(
                        encryption_option="SSE_S3"
                    ),
                ),
            ),
        )
