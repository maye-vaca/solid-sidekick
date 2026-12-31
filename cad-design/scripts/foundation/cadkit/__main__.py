"""Small command router; modeling commands keep their existing module APIs."""

import importlib
import sys

from .errors import CadkitError, emit_error


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print("usage: python -m cadkit {brief,status,doctor,fit,execution} [options]\n"
              "  brief   Validate recorded brief/readiness before geometry; optional static advisories\n"
              "  status  Read project revision, recorded gates and qualification freshness\n"
              "  doctor  Check the execution environment without repairing it\n"
              "  fit     Record/list local empirical trials without changing a design\n"
              "  execution  Explicit local observations/read coverage and continuation hints")
        return 0
    command, rest = argv[0], argv[1:]
    if command not in ("brief", "status", "doctor", "fit", "execution"):
        return emit_error(CadkitError(
            "unknown_command", f"Unsupported cadkit command: {command}",
            remediation="Use python -m cadkit --help.", exit_code=2),
            json_output="--json" in rest)
    try:
        module = importlib.import_module(f".{command}", __package__)
        return module.main(rest)
    except CadkitError as error:
        return emit_error(error, json_output="--json" in rest)
    except ImportError as error:
        return emit_error(CadkitError(
            "command_unavailable", f"{command} could not be loaded: {error}",
            remediation="Check the local toolkit installation; do not install or repair without approval."),
            json_output="--json" in rest)


if __name__ == "__main__":
    raise SystemExit(main())
