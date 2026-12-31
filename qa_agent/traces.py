"""Loop-core shim: canonical code in loop_core.traces; vendored fallback default.

Until loop-core is published and added as a dependency, _vendored_traces.py
keeps this repo self-contained/offline. LOOP_USE_CORE=1 (loop-core installed)
switches canonical names to the shared implementation; repo-specific
names/defaults remain vendored.
"""

import os as _os

from ._vendored_traces import (  # noqa: F401
    FINDING_SEVERITY_TO_TRACE,
    PILLAR,
    PILLARS,
    REPO,
    SEVERITIES,
    TRACE_FIELDS,
    emit_trace,
    export_report_traces,
    finding_to_trace,
    make_trace,
    read_traces,
    report_to_traces,
    validate_trace,
)

__all__ = [
    "FINDING_SEVERITY_TO_TRACE",
    "PILLAR",
    "PILLARS",
    "REPO",
    "SEVERITIES",
    "TRACE_FIELDS",
    "emit_trace",
    "export_report_traces",
    "finding_to_trace",
    "make_trace",
    "read_traces",
    "report_to_traces",
    "validate_trace",
    "USING_LOOP_CORE",
]

USING_LOOP_CORE = False
if _os.environ.get("LOOP_USE_CORE") == "1":
    try:
        from loop_core.traces import (  # noqa: F401  # type: ignore[no-redef]
            PILLARS,
            SEVERITIES,
            TRACE_FIELDS,
            emit_trace,
            make_trace,
            read_traces,
            validate_trace,
        )

        USING_LOOP_CORE = True
    except ImportError:
        pass
