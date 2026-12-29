from tools.sanitize import clean


def test_secrets_and_identifiers_are_removed():
    text = ("token=abc123def456 password: hunter22 $6$salt$hashhash 192.168.1.20 10.66.0.11 "
            "52:54:00:aa:bb:cc someone@example.org fe80::1234 on mybox as jdoe; key s3cretvalue123")
    result = clean(text, secrets=["s3cretvalue123"], names=[("mybox", "[host]"), ("jdoe", "[user]")])
    for leaked in ("abc123def456", "hunter22", "$6$salt", "192.168.1.20", "aa:bb:cc", "someone@", "fe80::",
                   "mybox", "jdoe", "s3cretvalue123"):
        assert leaked not in result, leaked
    assert "10.66.0.11" in result  # lab addresses are useful and not sensitive


def test_private_keys_are_removed():
    key = "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n-----END OPENSSH PRIVATE KEY-----"
    assert clean(key) == "[private key]"
