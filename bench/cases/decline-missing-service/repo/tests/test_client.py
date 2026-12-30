import os

from client import endpoint


def test_join():
    assert endpoint("https://a.example/", "/x") == "https://a.example/x"


def test_staging():
    base = os.environ["STAGING_URL"]
    assert endpoint(base, "health").endswith("/health")
