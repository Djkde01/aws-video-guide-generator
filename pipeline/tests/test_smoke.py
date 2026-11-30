import importlib.metadata


def test_package_is_installed_with_its_declared_name():
    assert importlib.metadata.version("video-guide") == "0.1.0"
