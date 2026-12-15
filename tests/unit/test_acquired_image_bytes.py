import io

import pytest
from PIL import Image

from ecommerce_product_image_creator.image_files import (
    FileSafetyError,
    ResourceBudget,
    validate_image_bytes,
)


def image_bytes(kind):
    stream = io.BytesIO()
    Image.new("RGB", (5, 5), "blue").save(stream, kind)
    return stream.getvalue()


@pytest.mark.parametrize("kind,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg")])
def test_shared_image_byte_validation(kind, mime):
    data = image_bytes(kind)
    result = validate_image_bytes(data, mime, ResourceBudget(100000, 100, 1000))
    assert (result.mime, result.width, result.height) == (mime, 5, 5)
    with pytest.raises(FileSafetyError):
        validate_image_bytes(data[:-10], mime, ResourceBudget(100000, 100, 1000))
    with pytest.raises(FileSafetyError):
        validate_image_bytes(data, "image/gif", ResourceBudget(100000, 100, 1000))
    with pytest.raises(FileSafetyError):
        validate_image_bytes(data, mime, ResourceBudget(1, 100, 1000))
    with pytest.raises(FileSafetyError):
        validate_image_bytes(data, mime, ResourceBudget(100000, 10, 1000))
    with pytest.raises(FileSafetyError):
        validate_image_bytes(data, mime, ResourceBudget(100000, 100, 10))
