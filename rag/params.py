import os

NAMES =["ANTHROPIC_API_KEY", "RECRUITER_TOKEN", "QDRANT_URL", "QDRANT_API_KEY", "IP_SALT"]
OPTIONAL = ["META_CAPI_TOKEN"] 

def load_params() -> None:
    prefix = os.environ.get("PARAMS_PREFIX")
    if not prefix:
        return
    import boto3
    response = boto3.client("ssm").get_parameters(Names=[prefix + n for n in NAMES + OPTIONAL], WithDecryption=True)
    missing = [n for n in response["InvalidParameters"] if n.removeprefix(prefix) not in OPTIONAL]
    if missing:
        raise RuntimeError(f"missing SSM parameters: {missing}")
    placeholders = [p["Name"] for p in response["Parameters"] if p["Value"] == "CHANGE_ME" and p["Name"].removeprefix(prefix) not in OPTIONAL]
    if placeholders:
        raise RuntimeError(f"SSM parameters still hold the Terraform placeholder: {placeholders}")
    for p in response["Parameters"]:
        if p["Value"] == "CHANGE_ME":
            continue
        os.environ.setdefault(p["Name"].removeprefix(prefix), p["Value"])
load_params()