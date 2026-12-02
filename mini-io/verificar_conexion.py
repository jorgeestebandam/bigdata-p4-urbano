import os
import boto3
from botocore.client import Config
from dotenv import load_dotenv

load_dotenv()

def verificar_conexion():
    s3 = boto3.client(
        "s3",
        endpoint_url="http://localhost:9000",
        aws_access_key_id="admin",
        aws_secret_access_key=os.getenv("MINIO_PASSWORD"),
        config=Config(signature_version="s3v4"),
        region_name="us-east-1",
    )

    buckets = s3.list_buckets()["Buckets"]
    print("Buckets disponibles:", [b["Name"] for b in buckets])


if __name__ == "__main__":
    verificar_conexion()