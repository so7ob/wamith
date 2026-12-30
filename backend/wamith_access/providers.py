"""Only server-provisioned connectors. No browser-supplied destination or discovery URL."""

import base64, hashlib, json, os, ssl, secrets
from pathlib import Path
from urllib.parse import urlencode

import httpx, jwt, ldap3
from ldap3.utils.conv import escape_filter_chars
from ldap3.utils.dn import escape_rdn

APP_HOST = os.getenv("WAMITH_HOST", "127.0.0.1")
APP_PORT = int(os.getenv("WAMITH_PORT", "8543"))
AUTHORITY = os.getenv("WAMITH_AUTHORITY", f"{APP_HOST}:{APP_PORT}")
ORIGIN = "https://" + AUTHORITY
CALLBACK = ORIGIN + "/api/v1/callback"
ISSUER = "https://localhost:8544/realms/wamith"
BASE = ISSUER + "/protocol/openid-connect/"
LDAP_PORT = int(os.getenv("WAMITH_LDAP_PORT", "8636"))
LDAP = f"ldaps://localhost:{LDAP_PORT}"
ISSUERS = {"LDAP": LDAP, "Keycloak": ISSUER}


def root():
    p = Path(os.environ["WAMITH_PRIVATE"])
    if not p.is_absolute() or p.is_symlink() or p.stat().st_mode & 0o077:
        raise RuntimeError("private connector folder required")
    return p


def config():
    return json.loads((root() / "connector.json").read_text())


def client():
    ctx = ssl.create_default_context(cafile=str(root() / "ca.crt"))
    return httpx.Client(verify=ctx, timeout=6, trust_env=False)


def directory(login=None, password=None, broken=False):
    if "base" not in config():
        raise RuntimeError("directory not configured")
    base = config()["base"]
    if login is not None and (not login.strip() or not password):
        raise PermissionError()
    tls = ldap3.Tls(
        validate=ssl.CERT_REQUIRED,
        ca_certs_file=str(root() / "ca.crt"),
        version=ssl.PROTOCOL_TLS_CLIENT,
    )
    server = ldap3.Server(
        "localhost",
        port=LDAP_PORT + 1 if broken else LDAP_PORT,
        use_ssl=True,
        tls=tls,
        get_info=ldap3.NONE,
        connect_timeout=4,
    )
    dn = ("uid=" + escape_rdn(login) if login else "cn=monitor") + "," + base
    con = ldap3.Connection(
        server,
        dn,
        password if login else (root() / "monitor").read_text(),
        auto_referrals=False,
        receive_timeout=5,
    )
    try:
        if not con.bind():
            raise PermissionError()
        term = (
            "(uid=" + escape_filter_chars(login) + ")"
            if login
            else "(objectClass=inetOrgPerson)"
        )
        if not con.search(
            base,
            term,
            attributes=[
                "entryUUID",
                "employeeNumber",
                "employeeType",
                "cn",
                "mail",
                "uid",
            ],
        ):
            raise PermissionError()
        return [
            dict(
                subject=str(e.entryUUID),
                label=str(e.cn),
                email=str(e.mail),
                employee=str(e.employeeNumber),
                enabled=str(e.employeeType) == "active",
                login=str(e.uid),
            )
            for e in con.entries
        ]
    finally:
        con.unbind()


def realm(broken=False):
    if "client" not in config():
        raise RuntimeError("realm not configured")
    with client() as h:
        address = ISSUER.replace(":8544", ":8545") if broken else ISSUER
        profile = (
            h.get(address + "/.well-known/openid-configuration")
            .raise_for_status()
            .json()
        )
        if (
            profile["issuer"] != ISSUER
            or profile["token_endpoint"] != BASE + "token"
            or profile["jwks_uri"] != BASE + "certs"
            or profile["authorization_endpoint"] != BASE + "auth"
        ):
            raise PermissionError()
        service = (
            h.post(
                BASE + "token",
                data=dict(
                    grant_type="client_credentials",
                    client_id="monitor",
                    client_secret=config()["client"],
                ),
            )
            .raise_for_status()
            .json()
        )
        rows = (
            h.get(
                ISSUER.replace("/realms/", "/admin/realms/") + "/users",
                params={"max": 101},
                headers={"Authorization": "Bearer " + service["access_token"]},
            )
            .raise_for_status()
            .json()
        )
        if len(rows) > 100:
            raise ValueError("unexpected lab population")
        return [
            dict(
                subject=u["id"],
                enabled=u["enabled"],
                login=u["username"],
                label=u.get("firstName", ""),
                email=u.get("email", ""),
            )
            for u in rows
        ]


def people(provider, broken=False):
    return directory(broken=broken) if provider == "LDAP" else realm(broken)


def authorization(state, nonce, verifier):
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    return (
        BASE
        + "auth?"
        + urlencode(
            dict(
                response_type="code",
                client_id="wamith",
                scope="openid",
                redirect_uri=CALLBACK,
                prompt="login",
                state=state,
                nonce=nonce,
                code_challenge=challenge,
                code_challenge_method="S256",
            )
        )
    )


def identity(token, jwks, nonce):
    header = jwt.get_unverified_header(token)
    (key,) = [
        k
        for k in jwks["keys"]
        if k["kid"] == header["kid"] and k.get("use") == "sig" and k["alg"] == "RS256"
    ]
    claims = jwt.decode(
        token,
        jwt.PyJWK.from_dict(key),
        algorithms=["RS256"],
        audience="wamith",
        issuer=ISSUER,
        options={"require": ["exp", "sub", "iat", "iss", "aud", "nonce", "azp"]},
    )
    if not secrets.compare_digest(claims["nonce"], nonce) or claims["azp"] != "wamith":
        raise PermissionError()
    return claims["sub"]


def exchange(code, nonce, verifier):
    with client() as h:
        token = (
            h.post(
                BASE + "token",
                data=dict(
                    client_id="wamith",
                    grant_type="authorization_code",
                    code=code,
                    redirect_uri=CALLBACK,
                    code_verifier=verifier,
                ),
            )
            .raise_for_status()
            .json()
        )
        keys = h.get(BASE + "certs").raise_for_status().json()
        return identity(token["id_token"], keys, nonce)
