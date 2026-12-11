"""Stable, dependency-free error envelopes for diagnostic workflows."""

import json
import sys


class CadkitError(Exception):
    def __init__(self, code, message, *, details=None, remediation=None, exit_code=1):
        super().__init__(message)
        self.code = code
        self.details = details
        self.remediation = remediation
        self.exit_code = exit_code

    def as_dict(self):
        error = {"code": self.code, "message": str(self)}
        if self.details is not None:
            error["details"] = self.details
        if self.remediation is not None:
            error["remediation"] = self.remediation
        return {"status": "failed", "error": error}


def emit_error(error, *, json_output=True, stream=None):
    stream = sys.stderr if stream is None else stream
    if json_output:
        print(json.dumps(error.as_dict(), allow_nan=False), file=stream)
    else:
        print(f"{error.code}: {error}", file=stream)
        if error.remediation:
            print(error.remediation, file=stream)
    return error.exit_code
