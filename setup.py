"""Keep test harnesses, evaluation clients and external connectors out of runtime wheels."""

from setuptools import setup
from setuptools.command.build_py import build_py


class Runtime(build_py):
    def find_package_modules(self, package, package_dir):
        modules = super().find_package_modules(package, package_dir)
        if package == "eval":
            return [m for m in modules if m[1] in {"__init__", "benchmark"}]
        return [
            m
            for m in modules
            if not m[1].startswith("test_")
            and m[1] not in {"browser_v2_check", "conftest", "verify_openwebui"}
        ]


setup(cmdclass={"build_py": Runtime})
