import os

import boto3
import pytest
from moto import mock_aws

# Credenciales ficticias: las pruebas nunca deben tocar la cuenta real.
os.environ.update(
    AWS_ACCESS_KEY_ID="testing",
    AWS_SECRET_ACCESS_KEY="testing",
    AWS_SESSION_TOKEN="testing",
    AWS_DEFAULT_REGION="us-east-2",
)
os.environ.pop("AWS_PROFILE", None)

TABLE_NAME = "test-table"


def create_table(dynamodb=None, name: str = TABLE_NAME):
    """Mismo esquema que `InterviewTable` en template.yaml (mantenerlos sincronizados)."""
    dynamodb = dynamodb or boto3.resource("dynamodb", region_name="us-east-2")
    return dynamodb.create_table(
        TableName=name,
        BillingMode="PAY_PER_REQUEST",
        AttributeDefinitions=[
            {"AttributeName": "PK", "AttributeType": "S"},
            {"AttributeName": "SK", "AttributeType": "S"},
            {"AttributeName": "gsi1pk", "AttributeType": "S"},
            {"AttributeName": "gsi1sk", "AttributeType": "S"},
        ],
        KeySchema=[
            {"AttributeName": "PK", "KeyType": "HASH"},
            {"AttributeName": "SK", "KeyType": "RANGE"},
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "GSI1",
                "KeySchema": [
                    {"AttributeName": "gsi1pk", "KeyType": "HASH"},
                    {"AttributeName": "gsi1sk", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    )


@pytest.fixture
def table():
    with mock_aws():
        yield create_table()
