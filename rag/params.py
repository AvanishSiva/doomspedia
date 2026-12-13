import os

NAMES =["ANTHROPIC_API_KEY", "RECRUITER_TOKEN", "QDRANT_URL", "QDRANT_API_KEY", "IP_SALT"]

def load_params() -> None:
    prefix = os.environ.get("PARAMS_PREFIX")
    if not prefix:
        return
    import boto3
    response = boto3.client("ssm").get_parameters(Names=[prefix + n for n in NAMES], WithDecryption=True)
    if response["InvalidParameters"]:
        raise RuntimeError(f"missing SSM parameters: {response['InvalidParameters']}")
    placeholders = [p["Name"] for p in response["Parameters"] if p["Value"] == "CHANGE_ME"]
    if placeholders:
        raise RuntimeError(f"SSM parameters still hold the Terraform placeholder: {placeholders}")
    for p in response["Parameters"]:
        os.environ.setdefault(p["Name"].removeprefix(prefix), p["Value"])

load_params()