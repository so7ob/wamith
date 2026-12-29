import time, secrets
from urllib.parse import parse_qs, urlparse
import jwt, pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from wamith_access import providers as p, core
from wamith_access.core import query
from wamith_data.library import bind


def test_session_boundary(c, users):
    org, a, *_ = users
    query(c, "INSERT INTO installation(org,provider) VALUES(:o,'LDAP')", o=org)
    query(
        c,
        "INSERT INTO membership(org,account,employee,login,email,active) VALUES(:o,:a,'1','A','a@example.test',true)",
        o=org,
        a=a,
    )
    bind(c, a, "LDAP", p.LDAP, "fixed", "trusted")
    with pytest.raises(PermissionError):
        core.session(c, "Keycloak", "fixed", "trace")
    raw = core.session(c, "LDAP", "fixed", "trace")
    assert core.principal(c, raw).id == a
    with pytest.raises(PermissionError):
        core.principal(c, raw, True)
    query(c, "UPDATE web_session SET expires=now()")
    with pytest.raises(PermissionError):
        core.principal(c, raw)
    with pytest.raises(ValueError):
        core.bootstrap(c, "1")


def test_authorization():
    v = secrets.token_urlsafe(45)
    q = parse_qs(urlparse(p.authorization("a", "b", v)).query)
    assert q["redirect_uri"] == [p.CALLBACK]
    assert q["code_challenge_method"] == ["S256"] and q["code_challenge"] != [v]
    assert q["response_type"] == ["code"]


def test_oidc_validation():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwks = {
        "keys": [
            dict(
                jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True),
                kid="test",
                alg="RS256",
                use="sig",
            )
        ]
    }
    data = dict(
        sub="test",
        aud="wamith",
        azp="wamith",
        iss=p.ISSUER,
        nonce="expected",
        exp=int(time.time() + 30),
        iat=int(time.time()),
    )

    def check(signer=key, **overrides):
        encoded = jwt.encode(
            {**data, **overrides}, signer, algorithm="RS256", headers={"kid": "test"}
        )
        return p.identity(encoded, jwks, "expected")

    assert check() == "test"
    for invalid in [
        dict(aud="other"),
        dict(iss="other"),
        dict(exp=0),
        dict(nonce="other"),
        dict(azp="other"),
        dict(signer=rsa.generate_private_key(public_exponent=65537, key_size=2048)),
    ]:
        with pytest.raises((PermissionError, jwt.InvalidTokenError)):
            check(**invalid)
