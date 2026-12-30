"""Generate a new disposable directory, realm and private trust material."""

import json, os, uuid, secrets, subprocess
from pathlib import Path


from .providers import CALLBACK


def generate(only=None):
    os.umask(0o077)
    root = Path(os.environ["WAMITH_PRIVATE"]).resolve()
    root.mkdir(mode=0o700)
    os.chdir(root)
    ldap = Path(os.getenv("LDAP_ROOT", "/"))
    if only != "LDAP":
        kc = Path(os.environ["KC_HOME"])

    def save(path, v):
        Path(path).write_text(json.dumps(v, ensure_ascii=False, indent=2))

    def openssl(*args):
        subprocess.run(["openssl", *args], check=True, stderr=subprocess.DEVNULL)

    openssl(
        "req",
        "-x509",
        "-newkey",
        "rsa:3072",
        "-nodes",
        "-keyout",
        "ca.key",
        "-out",
        "ca.crt",
        "-subj",
        "/CN=Wamith laboratory",
        "-days",
        "14",
    )
    Path("extensions").write_text(
        "subjectAltName=DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\nbasicConstraints=CA:FALSE\n"
    )
    for name in (
        ["app"]
        + (["directory"] if only != "Keycloak" else [])
        + (["realm"] if only != "LDAP" else [])
    ):
        openssl(
            "req",
            "-new",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            name + ".key",
            "-out",
            name + ".csr",
            "-subj",
            "/CN=localhost",
        )
        openssl(
            "x509",
            "-req",
            "-in",
            name + ".csr",
            "-CA",
            "ca.crt",
            "-CAkey",
            "ca.key",
            "-CAcreateserial",
            "-out",
            name + ".crt",
            "-days",
            "12",
            "-extfile",
            "extensions",
        )
    directory = "dc=wamith,dc=test"
    admin = f"cn=manager,{directory}"
    new = lambda: secrets.token_urlsafe(25)
    manager = new()
    monitor = new()
    if only != "Keycloak":
        Path("monitor").write_text(monitor)
    client = new()
    if only != "Keycloak":
        Path("mdb").mkdir()
    ldif = f"dn: {directory}\nobjectClass: domain\ndc: wamith\n\n"
    ldif += f"dn: cn=monitor,{directory}\nobjectClass: organizationalRole\nobjectClass: simpleSecurityObject\ncn: monitor\nuserPassword: {monitor}\n\n"
    users = []
    roster = []
    private = {}
    for i, login in enumerate(
        ["operator", "reader", "peer", "special", "paused", "other"]
    ):
        pwd = new()
        private[login] = pwd
        label = [
            "مشرف المختبر",
            "قارئ تجريبي",
            "قارئ تجريبي",
            "محرر تجريبي",
            "حساب موقوف",
            "موظف من فرع آخر",
        ][i]
        subject = str(uuid.uuid4())
        person = "T" + str(510 + i)
        mail = login + "@example.test"
        enabled = login != "paused"
        users.append(
            dict(
                id=subject,
                username=login,
                email=mail,
                emailVerified=True,
                enabled=enabled,
                firstName=label,
                lastName="Lab",
                credentials=[dict(type="password", value=pwd, temporary=False)],
                realmRoles=["default-roles-wamith", "external-supervisor"],
            )
        )
        roster.append(
            dict(
                employee=person,
                login=login,
                sub=subject,
                branch="east" if i < 4 else "west",
                label=label,
            )
        )
        ldif += f"dn: uid={login},{directory}\nobjectClass: inetOrgPerson\ncn: {label}\nsn: Lab\nuid: {login}\nemployeeNumber: {person}\nmail: {mail}\nemployeeType: {'active' if enabled else 'disabled'}\nuserPassword: {pwd}\n\n"
    save("local-credentials.json", private)
    if only == "LDAP":
        for person in roster:
            del person["sub"]
    save("roster.json", roster)
    config = {"initial": only or "LDAP"}
    if only != "LDAP":
        config["client"] = client
    if only != "Keycloak":
        config["base"] = directory
    save("connector.json", config)
    if only != "Keycloak":
        Path("manager").write_text(manager)
        conf = "".join(
            f"include {ldap}/etc/ldap/schema/{s}.schema\n"
            for s in ["core", "cosine", "inetorgperson"]
        )
        conf += f"""pidfile {root}/slapd.pid
argsfile {root}/slapd.args
modulepath {ldap}/usr/lib/ldap
moduleload back_mdb
TLSCACertificateFile {root}/ca.crt
TLSCertificateFile {root}/directory.crt
TLSCertificateKeyFile {root}/directory.key
database mdb
directory {root}/mdb
suffix "{directory}"
rootdn "{admin}"
rootpw {manager}
access to attrs=userPassword by anonymous auth by * none
access to * by dn.exact="cn=monitor,{directory}" read by self read by users search by * none
"""
        Path("slapd.conf").write_text(conf)
        subprocess.run(
            [ldap / "usr/sbin/slapadd", "-f", "slapd.conf"],
            input=ldif,
            text=True,
            check=True,
        )
    if only == "LDAP":
        return
    users.append(
        dict(
            username="service-account-monitor",
            enabled=True,
            serviceAccountClientId="monitor",
            clientRoles={"realm-management": ["view-users"]},
        )
    )
    realm = dict(
        realm="wamith",
        enabled=True,
        registrationAllowed=False,
        roles={"realm": [{"name": "external-supervisor"}]},
        users=users,
        clients=[
            dict(
                clientId="wamith",
                publicClient=True,
                directAccessGrantsEnabled=False,
                standardFlowEnabled=True,
                redirectUris=[CALLBACK],
                attributes={"pkce.code.challenge.method": "S256"},
            ),
            dict(
                clientId="monitor",
                defaultClientScopes=["basic", "roles", "kc-admin-api"],
                publicClient=False,
                secret=client,
                serviceAccountsEnabled=True,
                standardFlowEnabled=False,
                directAccessGrantsEnabled=False,
            ),
        ],
    )
    folder = kc / "data/import"
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "wamith-realm.json"
    if path.exists():
        raise FileExistsError("use a fresh realm")
    save(path, realm)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=["LDAP", "Keycloak"])
    generate(parser.parse_args().only)
