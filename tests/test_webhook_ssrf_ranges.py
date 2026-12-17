import pytest

from app.utils.network_validation import NetworkValidationError, _validate_ip_address


@pytest.mark.parametrize("address", ["127.0.0.1", "169.254.169.254", "100.64.0.1", "::ffff:127.0.0.1"])
def test_internal_addresses_are_rejected(address):
    with pytest.raises(NetworkValidationError):
        _validate_ip_address(address)


def test_public_address_is_accepted():
    _validate_ip_address("93.184.216.34")
