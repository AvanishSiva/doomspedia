
import os

import boto3

TABLE = os.environ.get("LIMITS_TABLE", "doomspedia-limits")


def main() -> None:
    client = boto3.client("dynamodb", endpoint_url=os.environ.get("DYNAMO_ENDPOINT"))
    if TABLE in client.list_tables()["TableNames"]:
        print(f"{TABLE}: already exists")
    else:
        client.create_table(
            TableName=TABLE,
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",  # pay per request, no capacity to plan; free tier covers this easily
        )
        client.get_waiter("table_exists").wait(TableName=TABLE)
        print(f"{TABLE}: created")

    ttl = client.describe_time_to_live(TableName=TABLE)["TimeToLiveDescription"]
    if ttl.get("TimeToLiveStatus") in ("ENABLED", "ENABLING"):
        print(f"{TABLE}: TTL already on ({ttl.get('AttributeName')})")
    else:
        client.update_time_to_live(TableName=TABLE,
                                   TimeToLiveSpecification={"Enabled": True, "AttributeName": "expires_at"})
        print(f"{TABLE}: TTL on expires_at")


if __name__ == "__main__":
    main()
