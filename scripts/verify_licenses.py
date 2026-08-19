"""Verify pinned dependency versions, license metadata, and bundled notices."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import metadata
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class LicenseRule:
    distribution: str
    version: str
    license_token: str
    notice_file: str


RULES = (
    LicenseRule("paramiko", "4.0.0", "LGPL-2.1", "Paramiko-4.0.0-LGPL-2.1.txt"),
    LicenseRule("networkx", "3.6", "BSD-3-Clause", "NetworkX-3.6-BSD-3-Clause.txt"),
    LicenseRule("cryptography", "50.0.0", "Apache-2.0 OR BSD-3-Clause", "cryptography-50.0.0-Apache-2.0_OR_BSD-3-Clause.txt"),
    LicenseRule("bcrypt", "5.0.0", "Apache-2.0", "bcrypt-5.0.0-Apache-2.0.txt"),
    LicenseRule("PyNaCl", "1.6.2", "Apache-2.0", "PyNaCl-1.6.2-Apache-2.0.txt"),
    LicenseRule("cffi", "2.1.1", "MIT-0", "cffi-2.1.1-MIT-0.txt"),
    LicenseRule("pycparser", "3.0", "BSD-3-Clause", "pycparser-3.0-BSD-3-Clause.txt"),
    LicenseRule("invoke", "3.0.3", "BSD-2-Clause", "Invoke-3.0.3-BSD-2-Clause.txt"),
    LicenseRule("PyInstaller", "6.15.0", "special exception", "PyInstaller-6.15.0-COPYING.txt"),
)


def declared_license(distribution: str) -> str:
    package_metadata = metadata.metadata(distribution)
    return package_metadata.get("License-Expression") or package_metadata.get("License") or ""


def verify_rule(rule: LicenseRule) -> list[str]:
    errors: list[str] = []
    try:
        installed_version = metadata.version(rule.distribution)
        license_name = declared_license(rule.distribution)
    except metadata.PackageNotFoundError:
        return [f"{rule.distribution}: package is not installed"]

    if installed_version != rule.version:
        errors.append(f"{rule.distribution}: expected {rule.version}, found {installed_version}")
    if rule.license_token.casefold() not in license_name.casefold():
        errors.append(f"{rule.distribution}: expected license containing {rule.license_token!r}, found {license_name!r}")

    notice_path = PROJECT_ROOT / "licenses" / rule.notice_file
    if not notice_path.is_file() or notice_path.stat().st_size == 0:
        errors.append(f"{rule.distribution}: missing notice {notice_path.relative_to(PROJECT_ROOT)}")

    if not errors:
        print(f"OK  {rule.distribution} {installed_version} - {license_name}")
    return errors


def main() -> int:
    errors = [error for rule in RULES for error in verify_rule(rule)]
    python_notice = PROJECT_ROOT / "licenses" / "Python-3.12-LICENSE.txt"
    if not python_notice.is_file():
        errors.append("Python: missing licenses/Python-3.12-LICENSE.txt")
    if errors:
        print("\nLicense verification failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"\nVerified {len(RULES)} dependencies and bundled license texts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
