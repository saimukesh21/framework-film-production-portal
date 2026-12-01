import os
from functools import lru_cache

import oci
from oci.auth.signers import InstancePrincipalsSecurityTokenSigner


def get_bucket_settings():
    namespace = os.environ.get("OCI_NAMESPACE", "ax5q5rwmox5k")
    bucket = os.environ.get(
        "OCI_BUCKET_NAME",
        "framework-film-assets-2026"
    )
    return namespace, bucket


@lru_cache(maxsize=1)
def get_client():
    region = os.environ.get("OCI_REGION", "ap-hyderabad-1")

    signer = InstancePrincipalsSecurityTokenSigner()

    config = {"region": region}

    return oci.object_storage.ObjectStorageClient(
        config=config,
        signer=signer
    )


def upload_file(file_path, object_name, content_type=None):
    namespace, bucket = get_bucket_settings()

    with open(file_path, "rb") as file_data:
        return get_client().put_object(
            namespace_name=namespace,
            bucket_name=bucket,
            object_name=object_name,
            put_object_body=file_data,
            content_type=content_type or "application/octet-stream"
        )


def download_file(object_name):
    namespace, bucket = get_bucket_settings()

    response = get_client().get_object(
        namespace_name=namespace,
        bucket_name=bucket,
        object_name=object_name
    )

    return response.data.content


def delete_file(object_name):
    namespace, bucket = get_bucket_settings()

    return get_client().delete_object(
        namespace_name=namespace,
        bucket_name=bucket,
        object_name=object_name
    )
